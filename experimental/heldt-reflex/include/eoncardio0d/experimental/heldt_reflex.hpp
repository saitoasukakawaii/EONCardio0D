#pragma once
#include <algorithm>
#include <array>
#include <cmath>
#include <deque>
#include <numeric>
#include <stdexcept>

namespace eon::cardio::experimental {

// Independently transcribed CVSim-21 C backend reflex law.
// MIT-LCP CVSim pin: 8ae91dd5e2626c3a08075fc719db1045a596757c.
// This is the controller only, NOT the full Heldt 2002 circulation.
// Input pressures are endpoint samples before the reflex volume remap.
// The state is instance-local and committed only after a valid update.
class HeldtReflex {
public:
    using Parameters=std::array<double,153>;
    using Four=std::array<double,4>;
    struct Input {
        double time_s,dt_s,arterial,atrial,thoracic,carotid_offset;
        Four venous;
        std::array<double,2> extravascular;
        bool arterial_on,cardiopulmonary_on;
    };
    struct Effect {
        double hr,arterial_signal;
        std::array<double,2> compliance;
        Four resistance,unstressed,pressure;
    };
private:
    static constexpr double bin=.0625,pi=3.14159265358979323846;
    static constexpr std::size_t history=960;
    using Kernel=std::array<double,history>;
    struct Memory {
        std::deque<double> ab=std::deque<double>(history,0.),cp=std::deque<double>(history,0.);
        std::array<double,4> ab_bins{},cp_bins{};
        std::array<double,6> previous{},next{};
        Four unstressed{};
        double t=0,elapsed=0,ab_integral=0,cp_integral=0,signal=0;
    };
    Parameters p_;
    std::array<Kernel,6> kernels_;
    Memory m_;
    static bool finite(double x){return std::isfinite(x);}
    template<std::size_t N>static bool finite(const std::array<double,N>& a){
        return std::all_of(a.begin(),a.end(),[](double x){return std::isfinite(x);});
    }
    static Kernel triangle(double onset,double peak,double end){
        // Original discretization: advance the triangle by three bins to
        // compensate the pressure averaging and response interpolation.
        const auto index=[](double t){
            const double x=std::nearbyint((t-3*bin)/bin);
            if(!finite(x)||x<0||x>=static_cast<double>(history))throw std::invalid_argument("Invalid reflex delay");
            return static_cast<std::size_t>(x);
        };
        const auto a=index(onset),b=index(peak),c=index(end);
        if(!(a<b&&b<c))throw std::invalid_argument("Collapsed reflex impulse support");
        Kernel result{};
        for(std::size_t i=a;i<=c;++i){
            result[i]=i<=b?static_cast<double>(i-a)/static_cast<double>(b-a):
                static_cast<double>(c-i)/static_cast<double>(c-b);
        }
        const double norm=std::accumulate(result.begin(),result.end(),0.);
        for(auto& x:result)x/=norm;
        return result;
    }
    static double filter(const Kernel& k,const std::deque<double>& h){
        return std::inner_product(k.begin(),k.end(),h.begin(),0.);
    }
    static void push(std::deque<double>& h,double x){h.pop_back();h.push_front(x);}
    static void push(std::array<double,4>& a,double x){
        for(std::size_t i=a.size()-1;i>0;--i){a[i]=a[i-1];}
        a[0]=x;
    }
    void update_bin(Memory& m,const Input& in)const{
        const double pa=in.arterial+in.carotid_offset,pr=in.atrial-in.thoracic;
        const double next=m.elapsed+in.dt_s;
        if(next<bin){
            m.elapsed=next;m.ab_integral+=in.dt_s*pa;m.cp_integral+=in.dt_s*pr;return;
        }
        const double rest=bin-m.elapsed;
        push(m.ab_bins,(m.ab_integral+pa*rest)/bin);
        push(m.cp_bins,(m.cp_integral+pr*rest)/bin);
        const double ma=std::accumulate(m.ab_bins.begin(),m.ab_bins.end(),0.)/4;
        const double mc=std::accumulate(m.cp_bins.begin(),m.cp_bins.end(),0.)/4;
        m.signal=p_[1]*std::atan((ma-p_[0])/p_[1]);
        push(m.ab,m.signal);push(m.cp,p_[16]*std::atan((mc-p_[15])/p_[16]));
        // Preserve the documented upstream startup condition. Histories are
        // filled before response convolutions become active at t >= 0.25.
        if(in.time_s>=.25){
            m.previous=m.next;
            for(std::size_t i=0;i<6;++i)m.next[i]=filter(kernels_[i],i<4?m.ab:m.cp);
        }
        m.elapsed=next-bin;
        m.ab_integral=pa*m.elapsed;m.cp_integral=pr*m.elapsed;
    }
    Effect effect(Memory& m,const Input& in)const{
        std::array<double,6> a{};
        for(std::size_t i=0;i<6;++i)if(i<4?in.arterial_on:in.cardiopulmonary_on)
            a[i]=m.previous[i]+(m.next[i]-m.previous[i])*m.elapsed/bin;
        // a: parasympathetic, beta, arterial alpha, venous alpha,
        // cardiopulmonary arterial alpha, cardiopulmonary venous alpha.
        const double period=60/p_[90]+p_[2]*a[1]+p_[3]*a[0];
        if(!(finite(period)&&period>0))throw std::runtime_error("Invalid reflex heart period");
        Effect e{};e.hr=60/period;e.arterial_signal=m.signal;
        e.compliance={std::max(.01,p_[46]+p_[12]*a[1]),std::max(.3,p_[52]+p_[13]*a[1])};
        for(std::size_t i=0;i<4;++i){
            e.resistance[i]=p_[53+2*i]+p_[4+i]*a[2]+p_[17+i]*a[4];
            e.unstressed[i]=p_[77+i]+p_[8+i]*a[3]+p_[21+i]*a[5];
            // Fixed physical venous volume, update only its pressure and V0.
            const double delta=m.unstressed[i]-e.unstressed[i];
            const double c=p_[36+i];
            if(i<2)e.pressure[i]=in.venous[i]+delta/c;
            else{
                const double vmax=p_[71+i-2],ext=in.extravascular[i-2];
                const double v=2*vmax/pi*std::atan(pi*c*(in.venous[i]-ext)/(2*vmax))+delta;
                if(!(std::abs(v)<vmax))throw std::runtime_error("Nonlinear venous volume outside arctangent domain");
                e.pressure[i]=ext+2*vmax/(pi*c)*std::tan(pi*v/(2*vmax));
            }
            if(!(e.resistance[i]>0))throw std::runtime_error("Nonpositive effector resistance");
        }
        if(!finite(e.hr)||!finite(e.compliance)||!finite(e.resistance)||!finite(e.unstressed)||!finite(e.pressure))
            throw std::runtime_error("Nonfinite effector");
        m.unstressed=e.unstressed;
        return e;
    }
public:
    explicit HeldtReflex(Parameters p):p_(p){
        if(!finite(p_))throw std::invalid_argument("Nonfinite CVSim parameters");
        for(auto i:{1,16,36,37,38,39,71,72,90})
            if(!(p_[static_cast<std::size_t>(i)]>0))throw std::invalid_argument("Nonpositive reflex scale");
        const std::array<std::size_t,6> offsets{25,28,115,112,150,147};
        for(std::size_t i=0;i<6;++i){
            const auto j=offsets[i];kernels_[i]=triangle(p_[j],p_[j+1],p_[j+2]);
        }
        for(std::size_t i=0;i<4;++i)m_.unstressed[i]=p_[77+i];
    }
    double time()const noexcept{return m_.t;}
    Effect advance(const Input& in){
        if(!(finite(in.time_s)&&finite(in.dt_s)&&in.dt_s>0&&in.dt_s<=bin&&
            std::abs((in.time_s-m_.t)-in.dt_s)<=1e-10&&in.time_s>m_.t&&
            finite(in.arterial)&&finite(in.atrial)&&finite(in.thoracic)&&finite(in.carotid_offset)&&
            finite(in.venous)&&finite(in.extravascular)))
            throw std::invalid_argument("Invalid reflex endpoint sample");
        auto next=m_;
        update_bin(next,in);
        auto out=effect(next,in);
        next.t=in.time_s;m_=std::move(next);return out;
    }
};
} // namespace eon::cardio::experimental
