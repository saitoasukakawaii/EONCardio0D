#pragma once
// Opt-in fixed-clock piecewise affine closed storage/resistance network.
// Units: s, mL, mmHg, mL/s, mmHg*s/mL. No pressure-driven valve events.
#include <algorithm>
#include <cmath>
#include <cstddef>
#include <functional>
#include <limits>
#include <numeric>
#include <set>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>
namespace eon::cardio::phase {
using Vector=std::vector<double>;
using Matrix=std::vector<Vector>;
constexpr std::size_t all_phases=std::numeric_limits<std::size_t>::max();
enum class Scheme { backward_euler, trapezoidal };
struct Storage { double compliance,reference_volume; };
struct Resistor { std::string name; std::size_t from,to; double resistance; bool forward_only=false; };
struct Phase { std::string name; double duration_s; std::vector<Storage> storage; std::vector<bool> open; };
struct Config { std::vector<std::string> nodes; std::vector<Resistor> branches; std::vector<Phase> phases; };
struct State { Vector v,p,q; };
struct Grid { std::vector<unsigned> steps; Scheme scheme=Scheme::trapezoidal; };
struct Cycle { State end; Vector net_ml; double max_inventory_error_ml=0.,max_step_balance_ml=0.; };
using Observer=std::function<void(std::size_t,double,const State&)>;
struct Periodic { State initial; Cycle cycle; Matrix affine_map,reduced_monodromy; double closure_ml=0.; };
enum class ParameterKind { relative_resistance,relative_compliance,reference_volume_ml };
struct Parameter { ParameterKind kind; std::size_t index; std::size_t phase_index=all_phases; };
struct PeriodicTangent { Vector initial_volume,end_volume; Matrix affine_derivative; double max_residual_ml=0.; };

namespace detail {
inline bool ok(double x){return std::isfinite(x);}
inline bool ok(const Vector& v){return std::all_of(v.begin(),v.end(),[](double x){return ok(x);});}
inline Matrix zeros(std::size_t n,std::size_t m){return Matrix(n,Vector(m));}
inline Matrix eye(std::size_t n){auto a=zeros(n,n);for(std::size_t i=0;i<n;++i)a[i][i]=1.;return a;}
inline Matrix mul(const Matrix& a,const Matrix& b){
    auto c=zeros(a.size(),b.front().size());
    for(std::size_t i=0;i<a.size();++i)for(std::size_t j=0;j<b.size();++j)
        for(std::size_t k=0;k<b.front().size();++k)c[i][k]+=a[i][j]*b[j][k];
    return c;
}
inline Matrix add(Matrix a,const Matrix& b,double factor=1.){
    for(std::size_t i=0;i<a.size();++i)for(std::size_t j=0;j<a[i].size();++j)a[i][j]+=factor*b[i][j];
    return a;
}
inline Matrix scale(Matrix a,double f){for(auto& row:a)for(double& x:row)x*=f;return a;}
inline Vector apply(const Matrix& a,const Vector& x){
    Vector y(a.size());
    for(std::size_t i=0;i<a.size();++i)for(std::size_t j=0;j<x.size();++j)y[i]+=a[i][j]*x[j];
    if(!ok(y))throw std::runtime_error("Nonfinite phase map");
    return y;
}
inline double maxabs(const Vector& a){double v=0.;for(double x:a)v=std::max(v,std::abs(x));return v;}
inline double sum(const Vector& v){return std::accumulate(v.begin(),v.end(),0.);}
inline Matrix solve(Matrix a,Matrix rhs){
    const auto original=a,source=rhs;const auto n=a.size(),m=rhs.front().size();
    Vector scales(n);
    for(std::size_t i=0;i<n;++i){
        scales[i]=maxabs(a[i]);
        if(!(scales[i]>0.)||!ok(a[i])||!ok(rhs[i]))throw std::runtime_error("Singular/nonfinite phase system");
    }
    for(std::size_t k=0;k<n;++k){
        std::size_t pivot=k;
        for(std::size_t i=k+1;i<n;++i)
            if(std::abs(a[i][k])/scales[i]>std::abs(a[pivot][k])/scales[pivot])pivot=i;
        if(std::abs(a[pivot][k])<=1e-13*scales[pivot])throw std::runtime_error("Singular phase solve");
        std::swap(a[k],a[pivot]);std::swap(rhs[k],rhs[pivot]);std::swap(scales[k],scales[pivot]);
        for(std::size_t i=k+1;i<n;++i){
            const double q=a[i][k]/a[k][k];a[i][k]=0.;
            for(std::size_t j=k+1;j<n;++j)a[i][j]-=q*a[k][j];
            for(std::size_t j=0;j<m;++j)rhs[i][j]-=q*rhs[k][j];
        }
    }
    auto x=zeros(n,m);
    for(std::size_t i=n;i-->0;){
        for(std::size_t j=0;j<m;++j){
            double q=rhs[i][j];for(std::size_t k=i+1;k<n;++k)q-=a[i][k]*x[k][j];
            x[i][j]=q/a[i][i];
        }
        if(!ok(x[i]))throw std::runtime_error("Nonfinite phase linear solution");
    }
    const auto residual=add(mul(original,x),source,-1.);
    for(std::size_t i=0;i<n;++i)for(std::size_t j=0;j<m;++j){
        double magnitude=1.+std::abs(source[i][j]);
        for(std::size_t k=0;k<n;++k)magnitude+=std::abs(original[i][k]*x[k][j]);
        if(!ok(magnitude)||!ok(residual[i][j])||std::abs(residual[i][j])>2e-11*magnitude)
            throw std::runtime_error("Phase linear residual exceeded tolerance");
    }
    return x;
}
struct Map {Matrix value,derivative;};
inline Map compose(const Map& a,const Map& b){
    return {mul(a.value,b.value),add(mul(a.derivative,b.value),mul(a.value,b.derivative))};
}
inline Map power(Map a,unsigned n){
    Map result{eye(a.value.size()),zeros(a.value.size(),a.value.size())};
    while(n){if(n%2)result=compose(a,result);n/=2;if(n)a=compose(a,a);}
    return result;
}
inline double theta(Scheme s){
    if(s==Scheme::backward_euler)return 1.;
    if(s==Scheme::trapezoidal)return .5;
    throw std::invalid_argument("Unsupported phase scheme");
}
} // namespace detail

class Network {
public:
    explicit Network(Config cfg):cfg_(std::move(cfg)){
        using detail::ok;
        const auto n=cfg_.nodes.size(),m=cfg_.branches.size(),p=cfg_.phases.size();
        if(n<2||n>32||m==0||m>256||p==0||p>32)throw std::invalid_argument("Invalid phase dimensions");
        std::set<std::string> names;
        for(const auto& name:cfg_.nodes)
            if(name.empty()||!names.insert(name).second)throw std::invalid_argument("Invalid phase node name");
        names.clear();
        for(const auto& e:cfg_.branches)
            if(e.name.empty()||!names.insert(e.name).second||e.from>=n||e.to>=n||e.from==e.to||
               !ok(e.resistance)||e.resistance<=0.||!ok(1./e.resistance))
                throw std::invalid_argument("Invalid phase resistance");
        names.clear();
        for(const auto& s:cfg_.phases){
            if(s.name.empty()||!names.insert(s.name).second||!ok(s.duration_s)||s.duration_s<=0.||
               s.storage.size()!=n||s.open.size()!=m)throw std::invalid_argument("Invalid phase definition");
            for(const auto& v:s.storage)
                if(!ok(v.compliance)||v.compliance<=0.||!ok(1./v.compliance)||!ok(v.reference_volume))
                    throw std::invalid_argument("Invalid phase storage");
            period_+=s.duration_s;
        }
        if(!ok(period_)||period_<=0.)throw std::invalid_argument("Invalid phase period");
    }
    const Config& config() const noexcept{return cfg_;}
    double period_s() const noexcept{return period_;}

    // Scheduled switch: recompute algebraic observables, retain physical volume.
    State observe(std::size_t k,const Vector& v) const {
        using detail::ok;
        if(k>=cfg_.phases.size()||v.size()!=cfg_.nodes.size()||!ok(v)||
           std::any_of(v.begin(),v.end(),[](double x){return x<0.;}))
            throw std::invalid_argument("Invalid phase storage state");
        const auto& s=cfg_.phases[k];
        State out{v,Vector(v.size()),Vector(cfg_.branches.size())};
        for(std::size_t i=0;i<v.size();++i)
            out.p[i]=(v[i]-s.storage[i].reference_volume)/s.storage[i].compliance;
        for(std::size_t j=0;j<out.q.size();++j){
            const auto& e=cfg_.branches[j];
            if(s.open[j]){
                out.q[j]=(out.p[e.from]-out.p[e.to])/e.resistance;
                if(e.forward_only&&out.q[j]<-1e-8)
                    throw std::runtime_error("Reverse flow through scheduled forward-only valve: "+e.name);
            }
        }
        if(!ok(out.p)||!ok(out.q))throw std::runtime_error("Nonfinite phase observable");
        return out;
    }

    // Both one-sided limits at every internal switch are observed at the
    // same time. Branch transport uses the same theta quadrature as the update.
    Cycle cycle(const Vector& initial,const Grid& grid,const Observer& observer={}) const {
        using namespace detail;
        validate_grid(grid);
        const double th=theta(grid.scheme),inventory=sum(initial);
        if(!ok(inventory))throw std::invalid_argument("Nonfinite inventory");
        Vector v=initial;Cycle result;result.net_ml=Vector(cfg_.branches.size());
        double time=0.;
        for(std::size_t k=0;k<cfg_.phases.size();++k){
            const auto& s=cfg_.phases[k];const auto count=grid.steps[k];
            const double h=s.duration_s/static_cast<double>(count);
            const auto map=step_map(k,h,th,nullptr).value;
            auto y=observe(k,v);
            if(observer)observer(k,time,y);
            for(unsigned j=1;j<=count;++j){
                auto aug=y.v;aug.push_back(1.);
                auto next=detail::apply(map,aug);next.pop_back();
                auto z=observe(k,next);Vector delta(v.size());
                for(std::size_t e=0;e<cfg_.branches.size();++e){
                    const double dv=h*((1.-th)*y.q[e]+th*z.q[e]);
                    const auto& b=cfg_.branches[e];
                    delta[b.from]-=dv;delta[b.to]+=dv;result.net_ml[e]+=dv;
                }
                for(std::size_t i=0;i<v.size();++i){
                    const double defect=std::abs(z.v[i]-y.v[i]-delta[i]);
                    result.max_step_balance_ml=std::max(result.max_step_balance_ml,defect);
                    if(!ok(defect)||defect>2e-10*(1.+std::abs(z.v[i])+std::abs(y.v[i])))
                        throw std::runtime_error("Phase local transport ledger mismatch");
                }
                result.max_inventory_error_ml=std::max(result.max_inventory_error_ml,std::abs(sum(z.v)-inventory));
                if(!ok(result.net_ml)||result.max_inventory_error_ml>2e-8*(1.+std::abs(inventory)))
                    throw std::runtime_error("Phase inventory or transport mismatch");
                if(observer)observer(k,j==count?time+s.duration_s:time+static_cast<double>(j)*h,z);
                y=std::move(z);
            }
            v=y.v;result.end=std::move(y);time+=s.duration_s;
        }
        return result;
    }
    Periodic periodic(double inventory_ml,const Grid& grid,const Observer& observer={}) const {
        using namespace detail;
        if(!ok(inventory_ml)||inventory_ml<=0.)throw std::invalid_argument("Invalid fixed inventory");
        const auto a=period_map(grid,nullptr).value;const auto n=cfg_.nodes.size();
        auto x=fixed_volume(a,inventory_ml);Periodic out;out.initial=observe(0,x);
        if(std::abs(sum(x)-inventory_ml)>2e-10*(1.+inventory_ml))throw std::runtime_error("Invalid inventory");
        out.cycle=cycle(x,grid,observer);
        for(std::size_t i=0;i<n;++i)out.closure_ml=std::max(out.closure_ml,std::abs(out.cycle.end.v[i]-x[i]));
        if(out.closure_ml>2e-8*(1.+inventory_ml))throw std::runtime_error("Phase periodic closure failed");
        out.affine_map=a;out.reduced_monodromy=zeros(n-1,n-1);
        for(std::size_t i=0;i<n-1;++i)for(std::size_t j=0;j<n-1;++j)
            out.reduced_monodromy[i][j]=a[i][j]-a[i][n-1];
        return out;
    }

    // Fixed-time event volume tangent is I; no event-time/saltation term.
    // Relative parameters x->x(1+eps); reference volume additive mL.
    // Caller separately qualifies the entire base trajectory via periodic().
    PeriodicTangent periodic_tangent(double inventory_ml,const Grid& grid,const Parameter& param) const {
        using namespace detail;
        validate_parameter(param);
        if(!ok(inventory_ml)||inventory_ml<=0.)throw std::invalid_argument("Invalid fixed inventory");
        const auto a=period_map(grid,&param);const auto n=cfg_.nodes.size();
        auto x=fixed_volume(a.value,inventory_ml);observe(0,x);
        auto aug=x;aug.push_back(1.);
        auto end=detail::apply(a.value,aug);
        for(std::size_t i=0;i<n;++i)
            if(std::abs(end[i]-aug[i])>2e-8*(1.+inventory_ml))
                throw std::runtime_error("Phase tangent base fixed point did not close");
        auto f=detail::apply(a.derivative,aug);
        auto b=zeros(n,1);
        for(std::size_t i=0;i<n;++i)b[i][0]=f[i];
        b.back()[0]=0.;
        const auto derivative=solve(fixed_matrix(a.value),b);
        Vector dx(n+1);for(std::size_t i=0;i<n;++i)dx[i]=derivative[i][0];
        auto dy=detail::apply(a.value,dx);
        for(std::size_t i=0;i<dy.size();++i)dy[i]+=f[i];
        dx.pop_back();dy.pop_back();
        if(!ok(dx)||!ok(dy))throw std::runtime_error("Nonfinite phase tangent");
        PeriodicTangent out{dx,dy,a.derivative,std::max(std::abs(sum(dx)),std::abs(sum(dy)))};
        for(std::size_t i=0;i<n;++i)out.max_residual_ml=std::max(out.max_residual_ml,std::abs(dy[i]-dx[i]));
        if(!ok(out.max_residual_ml)||out.max_residual_ml>2e-8*(1.+maxabs(dx)))
            throw std::runtime_error("Phase periodic tangent did not close");
        return out;
    }
private:
    Config cfg_;double period_=0.;
    void validate_grid(const Grid& g) const {
        detail::theta(g.scheme);
        if(g.steps.size()!=cfg_.phases.size())throw std::invalid_argument("Invalid phase grid");
        std::size_t total=0;for(auto n:g.steps){if(n==0||n>100000)throw std::invalid_argument("Invalid step count");total+=n;}
        if(total>200000)throw std::invalid_argument("Phase grid exceeds work budget");
    }
    void validate_parameter(const Parameter& p) const {
        if(p.kind==ParameterKind::relative_resistance){
            if(p.index>=cfg_.branches.size()||p.phase_index!=all_phases)throw std::invalid_argument("Resistance derivative must be global");
        }else if(p.kind==ParameterKind::relative_compliance||p.kind==ParameterKind::reference_volume_ml){
            if(p.index>=cfg_.nodes.size()||(p.phase_index!=all_phases&&p.phase_index>=cfg_.phases.size()))
                throw std::invalid_argument("Invalid phase storage parameter");
        }else throw std::invalid_argument("Unsupported phase parameter");
    }
    Matrix fixed_matrix(const Matrix& a) const {
        const auto n=cfg_.nodes.size();auto K=detail::eye(n);
        for(std::size_t i=0;i<n;++i)for(std::size_t j=0;j<n;++j)K[i][j]-=a[i][j];
        std::fill(K.back().begin(),K.back().end(),1.);return K;
    }
    Vector fixed_volume(const Matrix& a,double inventory) const {
        using namespace detail;
        const auto n=cfg_.nodes.size();auto b=zeros(n,1);
        for(std::size_t i=0;i<n;++i)b[i][0]=a[i][n];
        b.back()[0]=inventory;
        const auto sol=solve(fixed_matrix(a),b);Vector x(n);
        for(std::size_t i=0;i<n;++i)x[i]=sol[i][0];
        return x;
    }
    detail::Map generator(std::size_t k,const Parameter* p) const {
        using namespace detail;
        const auto n=cfg_.nodes.size();const auto& s=cfg_.phases[k];
        auto A=zeros(n+1,n+1),D=zeros(n+1,n+1);
        for(std::size_t j=0;j<cfg_.branches.size();++j){
            if(!s.open[j])continue;
            const auto& e=cfg_.branches[j];const double g=1./e.resistance;
            Vector row(n+1),drow(n+1);
            for(const auto i:{e.from,e.to}){
                const double sign=i==e.from?1.:-1.;
                const auto& c=s.storage[i];const double coefficient=sign/c.compliance;
                row[i]=coefficient;row[n]-=coefficient*c.reference_volume;
                if(p&&p->index==i&&(p->phase_index==all_phases||p->phase_index==k)){
                    if(p->kind==ParameterKind::relative_compliance){
                        drow[i]=-coefficient;drow[n]+=coefficient*c.reference_volume;
                    }else if(p->kind==ParameterKind::reference_volume_ml)drow[n]-=coefficient;
                }
            }
            const double dg=p&&p->kind==ParameterKind::relative_resistance&&p->index==j?-g:0.;
            for(std::size_t i=0;i<=n;++i){
                const double q=g*row[i],dq=dg*row[i]+g*drow[i];
                A[e.from][i]-=q;A[e.to][i]+=q;D[e.from][i]-=dq;D[e.to][i]+=dq;
            }
        }
        return {A,D};
    }
    detail::Map step_map(std::size_t k,double h,double th,const Parameter* p) const {
        using namespace detail;
        if(!ok(h)||h<=0.)throw std::invalid_argument("Invalid phase step");
        const auto a=generator(k,p);const auto I=eye(a.value.size());const auto L=add(I,a.value,-th*h);
        auto F=solve(L,add(I,a.value,(1.-th)*h));auto dF=zeros(F.size(),F.size());
        if(p)dF=solve(L,scale(mul(a.derivative,add(scale(I,1.-th),F,th)),h));
        return {std::move(F),std::move(dF)};
    }
    detail::Map period_map(const Grid& grid,const Parameter* p) const {
        using namespace detail;
        validate_grid(grid);const auto n=cfg_.nodes.size()+1;Map a{eye(n),zeros(n,n)};
        for(std::size_t k=0;k<cfg_.phases.size();++k){
            const auto count=grid.steps[k];const double h=cfg_.phases[k].duration_s/static_cast<double>(count);
            a=compose(power(step_map(k,h,theta(grid.scheme),p),count),a);
        }
        return a;
    }
};
} // namespace eon::cardio::phase
