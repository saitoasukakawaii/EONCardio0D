#pragma once
#include <eoncardio0d/experimental/event_clock.hpp>
#include <eoncardio0d/experimental/implicit.hpp>

namespace eon::cardio::experimental::cvsim21 {

// Small volume-coordinate graph. Keep the historical source comparison
// untouched. This explicitly restates its topology for the new solver;
// independent Python reference checks every channel and incidence row.
class EventGraph {
public:
    struct Edge {std::size_t a,b,r;int g,sgn,control,kind;};
    static constexpr std::array<Edge,24> edges{{
        {20,0,69,0,-1,-1,1},{0,1,105,1,-1,-1,0},
        {1,2,106,2,-1,-1,0},{2,3,53,-1,0,0,0},
        {3,4,54,3,1,-1,2},{4,15,63,4,1,-1,0},
        {0,5,107,5,1,-1,0},{5,6,108,6,1,-1,0},
        {6,7,109,7,1,-1,0},{7,8,55,-1,0,1,0},
        {8,13,56,8,-1,-1,0},{6,9,110,9,1,-1,0},
        {9,10,57,-1,0,2,0},{10,13,58,10,-1,-1,0},
        {6,11,111,11,1,-1,0},{11,12,59,-1,0,3,0},
        {12,13,60,12,-1,-1,1},{13,14,61,13,-1,-1,0},
        {14,15,62,14,-1,-1,0},{15,16,64,-1,0,-1,1},
        {16,17,65,-1,0,-1,1},{17,18,66,-1,0,-1,0},
        {18,19,67,-1,0,-1,0},{19,20,68,-1,0,-1,1}
    }};
    static constexpr std::array<std::size_t,21> ci{
        97,98,100,36,42,99,101,102,37,103,38,104,39,40,41,43,45,47,48,49,51};
    static constexpr std::array<std::size_t,21> zi{
        136,137,139,77,83,138,140,141,78,142,79,143,80,81,82,84,85,86,87,88,89};
    static constexpr std::array<int,21> thorax{1,1,0,0,1,1,0,0,0,0,0,0,0,0,1,1,1,1,1,1,1};
    static constexpr std::array<double,21> loss_fraction{
        0,0,0,0,0,0,0,0,0,0,7./63,0,40./63,16./63,0,0,0,0,0,0,0};
    struct Sample {
        V21 p{},rate{},dpdv{};
        Q24 q{};
        std::array<int,24> active{};
        Stress forcing{};
    };
private:
    Parameters p_;
    TiltSchedule tilt_;
    static int nl(std::size_t i){return i==10?71:i==12?72:i==13?73:-1;}
    double zero(std::size_t i,const Effects& e)const{
        if(i==3)return e.v0[0];
        if(i==8)return e.v0[1];
        if(i==10)return e.v0[2];
        if(i==12)return e.v0[3];
        return p_[zi[i]];
    }
    double compliance(std::size_t i,const std::array<double,4>& c)const{
        if(i==15)return c[0];
        if(i==16)return c[1];
        if(i==19)return c[2];
        if(i==20)return c[3];
        return p_[ci[i]];
    }
public:
    EventGraph(Parameters p,TiltSchedule s):p_(p),tilt_(s){
        if(!finite(p_)||!(s.start>=0&&s.ramp>0&&s.hold>=0&&s.angle_deg>=0&&s.angle_deg<=90))
            throw std::invalid_argument("Invalid graph inputs");
        for(auto i:ci)if(!(p_[i]>0))throw std::invalid_argument("Invalid compliance");
        for(auto i:{71,72,73})if(!(p_[static_cast<std::size_t>(i)]>0))throw std::invalid_argument("Invalid nonlinear scale");
        for(const auto& b:edges)if(!(p_[b.r]>0))throw std::invalid_argument("Invalid resistance");
    }
    const Parameters& params()const{return p_;}
    Stress forcing(double t)const{return stress(p_,tilt_,t);}
    double next_tilt_boundary(double t)const{
        double next=std::numeric_limits<double>::infinity();
        if(tilt_.enabled)for(double x:{tilt_.start,tilt_.start+tilt_.ramp,tilt_.start+tilt_.ramp+tilt_.hold,
                                      tilt_.start+2*tilt_.ramp+tilt_.hold})
            if(x>t+2e-12)next=std::min(next,x);
        return next;
    }
    V21 from_pressure(const V21& x,const std::array<double,4>& c,const Effects& e,double t)const{
        const auto s=forcing(t);V21 v{};
        for(std::size_t i=0;i<21;++i){
            const double cap=compliance(i,c),dp=x[i]-(thorax[i]?s.thoracic:0.);
            const int k=nl(i);double z=cap*dp;
            if(k>=0){const double vm=p_[static_cast<std::size_t>(k)];z=2*vm/pi*std::atan(pi*cap*dp/(2*vm));}
            v[i]=zero(i,e)+z;
        }
        return v;
    }
    Sample evaluate(const V21& v,const std::array<double,4>& c,const Effects& e,double t,
                    Matrix* tangent=nullptr)const{
        Sample f;f.forcing=forcing(t);
        for(std::size_t i=0;i<21;++i){
            const double cap=compliance(i,c),z=v[i]-zero(i,e);
            if(!(v[i]>0&&std::isfinite(v[i])&&cap>0))throw SolveFailure("Nonpositive storage/compliance");
            const int k=nl(i);double dp=z/cap,deriv=1/cap;
            if(k>=0){
                const double vm=p_[static_cast<std::size_t>(k)];
                if(!(std::abs(z)<vm))throw SolveFailure("Nonlinear venous domain");
                const double w=std::tan(pi*z/(2*vm));
                dp=2*vm/(pi*cap)*w;deriv=(1+w*w)/cap;
            }
            f.p[i]=dp+(thorax[i]?f.forcing.thoracic:0.);f.dpdv[i]=deriv;
        }
        if(tangent)tangent->assign(21,Vector(21));
        for(std::size_t j=0;j<24;++j){
            const auto& b=edges[j];const double r=b.control>=0?e.resistance[static_cast<std::size_t>(b.control)]:p_[b.r];
            if(!(r>0&&std::isfinite(r)))throw SolveFailure("Nonpositive flow resistance");
            const double g=b.g>=0?b.sgn*f.forcing.grav[static_cast<std::size_t>(b.g)]:0.;
            const bool waterfall=b.kind==2&&f.p[b.b]<=f.forcing.thoracic;
            const double drive=f.p[b.a]-(waterfall?f.forcing.thoracic:f.p[b.b])+g;
            const bool open=b.kind==0||drive>0;
            f.active[j]=open?(waterfall?2:1):0;
            if(!open)continue;
            f.q[j]=drive/r;f.rate[b.a]-=f.q[j];f.rate[b.b]+=f.q[j];
            if(tangent){
                const double da=f.dpdv[b.a]/r,db=waterfall?0.: -f.dpdv[b.b]/r;
                (*tangent)[b.a][b.a]-=da;(*tangent)[b.a][b.b]-=db;
                (*tangent)[b.b][b.a]+=da;(*tangent)[b.b][b.b]+=db;
            }
        }
        // rate is internal flow incidence only. Analytic external loss
        // increment is included separately in every time-discrete residual.
        if(!finite(f.p)||!finite(f.q)||!finite(f.rate)||!finite(f.dpdv))
            throw SolveFailure("Nonfinite event graph");
        return f;
    }
};
} // namespace eon::cardio::experimental::cvsim21
