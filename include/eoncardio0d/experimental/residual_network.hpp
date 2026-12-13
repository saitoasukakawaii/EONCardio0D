#pragma once
#include <eoncardio0d/experimental/implicit.hpp>
#include <map>
#include <string>
#include <utility>

namespace eon::cardio::experimental {

// Pure 0D network residuals; time functions must be deterministic and side-
// effect free. Values use mmHg, mL and seconds. Separate from legacy Config.
using TimeFunction=std::function<double(double)>;
inline TimeFunction constant(double value) {return [value](double){return value;};}
enum class NodeKind { storage, junction, pressure };
struct ResidualNode {
    std::string name;
    NodeKind kind=NodeKind::storage;
    double initial_volume=0, unstressed_volume=0, beta=0;
    double viscosity=0, pressure_viscosity=0;
    TimeFunction elastance=constant(1);
    TimeFunction external_pressure=constant(0);
    // Positive supply is an external injection; negative means withdrawal.
    TimeFunction supply=constant(0);
};
struct ResidualBranch {
    std::string name,from,to;
    double r=1,l=0,k=0,initial_flow=0;
    bool diode=false; // static one-way law only
    // Prescribed time-varying pressure gain; R and K determine the flow
    // dependence of a simple pump head curve. Not a device-specific fit.
    TimeFunction head=constant(0);
};

class ResidualNetwork {
public:
    ResidualNetwork(std::vector<ResidualNode> nodes,std::vector<ResidualBranch> branches,
                    double pressure_scale=100,double flow_scale=100)
        : nodes_(std::move(nodes)),branches_(std::move(branches)),
          pressure_scale_(pressure_scale),flow_scale_(flow_scale) {
        if(nodes_.empty()||!(std::isfinite(pressure_scale_)&&pressure_scale_>0&&
                            std::isfinite(flow_scale_)&&flow_scale_>0))
            throw std::invalid_argument("Invalid network scales or empty topology");
        std::map<std::string,std::size_t> node_index;
        for(std::size_t i=0;i<nodes_.size();++i) {
            const auto& n=nodes_[i];
            if(n.name.empty()||!node_index.emplace(n.name,i).second||
               !n.elastance||!n.external_pressure||!n.supply||
               !implicit_detail::finite({n.initial_volume,n.unstressed_volume,n.beta,
                                         n.viscosity,n.pressure_viscosity})||
               n.initial_volume<0||n.unstressed_volume<0||n.beta<0||
               n.viscosity<0||n.pressure_viscosity<0)
                throw std::invalid_argument("Invalid residual node: "+n.name);
            if(n.kind!=NodeKind::storage&&(n.initial_volume!=0||n.unstressed_volume!=0||
                  n.beta!=0||n.viscosity!=0||n.pressure_viscosity!=0))
                throw std::invalid_argument("Nonstorage node has storage parameters");
            p_.push_back(add("P_"+n.name,false,n.kind==NodeKind::junction?flow_scale_:pressure_scale_));
            v_.push_back(n.kind==NodeKind::storage?add("V_"+n.name,true,flow_scale_):missing);
        }
        for(const auto& b:branches_) {
            const auto a=node_index.find(b.from),z=node_index.find(b.to);
            if(b.name.empty()||a==node_index.end()||z==node_index.end()||a->second==z->second||
               !b.head||!implicit_detail::finite({b.r,b.l,b.k,b.initial_flow})||
               b.r<0||b.l<0||b.k<0||(b.l==0&&b.r<=0)||
               (b.l==0&&b.initial_flow!=0)||(b.diode&&b.l>0))
                throw std::invalid_argument("Invalid branch or unsupported inertial diode: "+b.name);
            from_.push_back(a->second);to_.push_back(z->second);
            q_.push_back(add("Q_"+b.name,b.l>0,pressure_scale_));
        }
        ledger_=add("external_net_ml",true,flow_scale_);
    }
    const std::vector<std::string>& names() const noexcept {return names_;}
    std::size_t dof(const std::string& name) const {
        const auto it=std::find(names_.begin(),names_.end(),name);
        if(it==names_.end()) throw std::invalid_argument("Unknown DOF: "+name);
        return static_cast<std::size_t>(it-names_.begin());
    }
    ResidualSystem system() const {
        return {differential_,scale_,
            [model=*this](double t,const Vector& x,const Vector& d){return model.residual(t,x,d);},
            [model=*this](double t,const Vector& x,const Vector& d,double a){return model.jacobian(t,x,d,a);}};
    }
    ImplicitState initial(double time=0,const NewtonOptions& options={}) const {
        Vector x(names_.size(),0),d(names_.size(),0);
        for(std::size_t i=0;i<nodes_.size();++i) {
            const auto& n=nodes_[i];
            x[p_[i]]=value(n.external_pressure,time);
            if(v_[i]!=missing) {
                x[v_[i]]=n.initial_volume;
                x[p_[i]]+=elastic(n,time,n.initial_volume).first;
            }
        }
        for(std::size_t j=0;j<branches_.size();++j) x[q_[j]]=branches_[j].initial_flow;
        return consistent_initial(system(),time,std::move(x),std::move(d),options);
    }
    double inventory(const ImplicitState& s) const {
        double sum=0;
        for(auto i:v_) if(i!=missing) sum+=s.x.at(i);
        return sum;
    }
    double external_volume(const ImplicitState& s) const {return s.x.at(ledger_);}
private:
    static constexpr std::size_t missing=std::numeric_limits<std::size_t>::max();
    std::vector<ResidualNode> nodes_;
    std::vector<ResidualBranch> branches_;
    std::vector<std::size_t> p_,v_,q_,from_,to_;
    std::vector<bool> differential_;
    std::vector<std::string> names_;
    Vector scale_;
    double pressure_scale_,flow_scale_;
    std::size_t ledger_=0;
    std::size_t add(const std::string& name,bool differential,double scale) {
        if(std::find(names_.begin(),names_.end(),name)!=names_.end())
            throw std::invalid_argument("Duplicate DOF: "+name);
        names_.push_back(name);differential_.push_back(differential);scale_.push_back(scale);
        return names_.size()-1;
    }
    static double value(const TimeFunction& f,double t) {
        const double z=f(t);
        if(!std::isfinite(z)) throw SolveFailure("Nonfinite input");
        return z;
    }
    // Transmural pressure and tangent at fixed time.
    static std::pair<double,double> elastic(const ResidualNode& n,double t,double volume) {
        const double e=value(n.elastance,t);
        if(!(e>0)||volume<0) throw SolveFailure("Invalid storage state");
        const double dv=volume-n.unstressed_volume;
        if(n.beta==0) return {e*dv,e};
        const double z=n.beta*e*dv;
        if(!(z<1)) throw SolveFailure("Exponential storage overfilled");
        return {-std::log1p(-z)/n.beta,e/(1-z)};
    }
    bool is_pressure(std::size_t i) const {return nodes_[i].kind==NodeKind::pressure;}
    double crossing(std::size_t j) const {
        return static_cast<double>(is_pressure(from_[j]))-static_cast<double>(is_pressure(to_[j]));
    }
    Vector residual(double t,const Vector& x,const Vector& d) const {
        if(x.size()!=names_.size()||d.size()!=names_.size()) throw std::invalid_argument("Network state size");
        Vector f(names_.size(),0),in(nodes_.size(),0);
        double external=0;
        for(std::size_t i=0;i<nodes_.size();++i) {
            in[i]=value(nodes_[i].supply,t);
            if(is_pressure(i)) {
                if(in[i]!=0) throw std::invalid_argument("Pressure reservoir cannot also have supply");
            } else external+=in[i];
        }
        for(std::size_t j=0;j<branches_.size();++j) {
            const auto& b=branches_[j]; const auto a=from_[j],z=to_[j]; const auto k=q_[j];
            const double flow=x[k];
            in[a]-=flow;in[z]+=flow;external+=crossing(j)*flow;
            const double drive=x[p_[a]]-x[p_[z]]+value(b.head,t);
            f[k]=b.l*d[k]+(b.r+b.k*std::abs(flow))*flow-(b.diode?std::max(0.,drive):drive);
        }
        for(std::size_t i=0;i<nodes_.size();++i) {
            const auto& n=nodes_[i];const auto p=p_[i];const auto v=v_[i];
            if(n.kind==NodeKind::pressure) f[p]=x[p]-value(n.external_pressure,t);
            else if(n.kind==NodeKind::junction) f[p]=-in[i];
            else {
                f[p]=x[p]-value(n.external_pressure,t)-elastic(n,t,x[v]).first
                    -(n.viscosity+n.pressure_viscosity*x[p])*d[v];
                f[v]=d[v]-in[i];
            }
        }
        f[ledger_]=d[ledger_]-external;
        return f;
    }
    Matrix jacobian(double t,const Vector& x,const Vector& d,double alpha) const {
        const auto count=names_.size();Matrix j(count,Vector(count,0));
        for(std::size_t i=0;i<nodes_.size();++i) {
            const auto& n=nodes_[i];const auto p=p_[i],v=v_[i];
            if(n.kind==NodeKind::pressure) j[p][p]=1;
            else if(n.kind==NodeKind::storage) {
                j[p][p]=1-n.pressure_viscosity*d[v];
                j[p][v]=-elastic(n,t,x[v]).second
                        -(n.viscosity+n.pressure_viscosity*x[p])*alpha;
                j[v][v]=alpha;
            }
        }
        for(std::size_t k=0;k<branches_.size();++k) {
            const auto& b=branches_[k];const auto a=from_[k],z=to_[k],q=q_[k];
            j[q][q]=b.l*alpha+b.r+2*b.k*std::abs(x[q]);
            const double drive=x[p_[a]]-x[p_[z]]+value(b.head,t);
            if(!b.diode||drive>0) {j[q][p_[a]]=-1;j[q][p_[z]]=1;}
            if(!is_pressure(a)) j[v_[a]!=missing?v_[a]:p_[a]][q]+=1;
            if(!is_pressure(z)) j[v_[z]!=missing?v_[z]:p_[z]][q]-=1;
            j[ledger_][q]=-crossing(k);
        }
        j[ledger_][ledger_]=alpha;
        return j;
    }
};
} // namespace eon::cardio::experimental
