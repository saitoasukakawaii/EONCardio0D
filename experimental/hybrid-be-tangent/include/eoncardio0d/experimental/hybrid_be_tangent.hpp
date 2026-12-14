#pragma once
#include <eoncardio0d/experimental/hybrid_network.hpp>

namespace eon::cardio::experimental {

enum class BEParameterKind { resistance, prescribed_pressure, leaflet_kp, leaflet_upper_stop, leaflet_lower_stop };
struct BEParameter {
    BEParameterKind kind;
    std::string name; // exact expanded Config node/branch name
};
struct HybridBETangentResult {
    HybridNetwork::Advance accepted;
    std::vector<std::string> coordinates;
    std::vector<bool> differential;
    // Full endpoint coordinates; algebraic history columns are zero.
    // Parameters are partials at fixed previous differential history.
    Matrix state,parameter,rate_state,rate_parameter;
    Matrix net_state,net_parameter;
};

class HybridBETangent {
public:
    // One actual accepted native BE step, fixed endpoints, free interior
    // leaflets, no discrete events, no retries. Unsupported constitutive
    // laws must fail closed. Does not differentiate the Newton iterations
    // or pretend that a fixed-phase derivative crosses an event.
    static HybridBETangentResult linearize(const HybridNetwork& net,
            const HybridNetwork::State& previous,double end,
            const std::vector<BEParameter>& parameters={},
            const NewtonOptions& options={}){
        const auto n=net.names_.size(),m=parameters.size();
        validate_topology(net,m);
        if(!std::isfinite(end)||end<=previous.value.time_s)
            throw std::invalid_argument("Invalid BE tangent end time");
        if(previous.modes.size()!=net.leaves_.size())
            throw std::invalid_argument("Invalid tangent mode dimension");
        const auto sys=net.system(previous.modes,false,&previous.value);
        implicit_detail::state_dimensions(sys,previous.value);
        interior(net,previous);
        auto accepted=net.advance(previous,end,1e-10,0,options);
        if(accepted.substeps!=1||!accepted.events.empty()||
           accepted.state.modes!=previous.modes||accepted.state.value.order!=1)
            throw SolveFailure("BE tangent requires one event-free accepted step");
        interior(net,accepted.state);
        const auto& v=accepted.state.value;
        const double h=end-previous.value.time_s;
        // For this supported subset F_rate is diagonal and known exactly.
        // Rate-coordinate unknown z: x=x_old+h*z, xdot=z (differential);
        // x=z, xdot=0 (algebraic).
        const auto mass=rate_mass(net,sys);
        const auto fx=sys.jacobian(end,v.x,v.xdot,0.);
        Matrix j=fx;
        for(std::size_t i=0;i<n;++i){
            for(std::size_t k=0;k<n;++k)if(sys.differential[k])j[i][k]*=h;
            j[i][i]+=mass[i];
            for(double& x:j[i])x/=sys.residual_scale[i];
        }
        Matrix fp(n,Vector(m));
        for(std::size_t k=0;k<m;++k)parameter_column(net,parameters[k],v,fp,k);
        HybridBETangentResult out;
        out.coordinates=net.names_;out.differential=sys.differential;
        out.state.assign(n,Vector(n));out.rate_state=out.state;
        out.parameter.assign(n,Vector(m));out.rate_parameter=out.parameter;
        // Differentiate the *same* residual solved by native rate_step.
        // For a history direction u: J dz=-Fx u. For a parameter:
        // J dz=-Fp. Reconstruct dx=u+h*dz in differential coordinates.
        for(std::size_t k=0;k<n;++k)if(sys.differential[k]){
            Vector rhs(n);
            for(std::size_t i=0;i<n;++i)rhs[i]=-fx[i][k]/sys.residual_scale[i];
            const auto z=implicit_detail::linear_solve(j,std::move(rhs));
            for(std::size_t i=0;i<n;++i){
                out.state[i][k]=sys.differential[i]?((i==k?1.:0.)+h*z[i]):z[i];
                if(sys.differential[i])out.rate_state[i][k]=z[i];
            }
        }
        for(std::size_t k=0;k<m;++k){
            Vector rhs(n);
            for(std::size_t i=0;i<n;++i)rhs[i]=-fp[i][k]/sys.residual_scale[i];
            const auto z=implicit_detail::linear_solve(j,std::move(rhs));
            for(std::size_t i=0;i<n;++i){
                out.parameter[i][k]=sys.differential[i]?h*z[i]:z[i];
                if(sys.differential[i])out.rate_parameter[i][k]=z[i];
            }
        }
        // Exactly the accepted native BE signed-flow quadrature h*Q.
        for(const auto& b:net.cfg_.branches){
            const auto q=net.dof("Q_"+canonical_branch(b.name));
            auto a=out.state[q],p=out.parameter[q];
            for(double& x:a)x*=h;
            for(double& x:p)x*=h;
            out.net_state.push_back(std::move(a));out.net_parameter.push_back(std::move(p));
        }
        for(const auto* mat:{&out.state,&out.parameter,&out.rate_state,&out.rate_parameter,
                             &out.net_state,&out.net_parameter})
            for(const auto& row:*mat)if(!implicit_detail::finite(row))
                throw SolveFailure("Nonfinite native BE tangent");
        out.accepted=std::move(accepted);
        return out;
    }
    struct Consistency {
        HybridNetwork::State accepted;
        std::vector<std::string> coordinates;
        std::vector<bool> differential;
        Matrix state,parameter,rate_state,rate_parameter;
    };
    // Native mixed consistent initialization at a fixed time. Differential
    // history is held fixed; algebraic coordinates and differential rates
    // are solved together. Interior leaflets are supported via remap; the
    // default lower-stop initialization is deliberately not differentiated.
    static Consistency consistent(const HybridNetwork& net,const HybridNetwork::State& history,
            const std::vector<BEParameter>& parameters={},const NewtonOptions& options={}){
        const auto n=net.names_.size(),m=parameters.size();
        validate_topology(net,m);
        if(history.modes.size()!=net.leaves_.size())
            throw std::invalid_argument("Invalid consistency mode dimension");
        const auto sys=net.system(history.modes,true);
        implicit_detail::state_dimensions(sys,history.value);
        interior(net,history);
        auto value=consistent_initial(sys,history.value.time_s,history.value.x,history.value.xdot,options);
        HybridNetwork::State accepted{std::move(value),history.modes};
        interior(net,accepted);
        const auto& v=accepted.value;
        const auto mass=rate_mass(net,sys);
        const auto fx=sys.jacobian(v.time_s,v.x,v.xdot,0.);
        Matrix j=fx;
        for(std::size_t i=0;i<n;++i){
            for(std::size_t k=0;k<n;++k)if(sys.differential[k])
                j[i][k]=(i==k?mass[k]:0.);
            for(double& x:j[i])x/=sys.residual_scale[i];
        }
        Matrix fp(n,Vector(m));
        for(std::size_t k=0;k<m;++k)parameter_column(net,parameters[k],v,fp,k);
        Consistency out;
        out.coordinates=net.names_;out.differential=sys.differential;
        out.state.assign(n,Vector(n));out.rate_state=out.state;
        out.parameter.assign(n,Vector(m));out.rate_parameter=out.parameter;
        for(std::size_t k=0;k<n;++k)if(sys.differential[k]){
            Vector rhs(n);
            for(std::size_t i=0;i<n;++i)rhs[i]=-fx[i][k]/sys.residual_scale[i];
            const auto z=implicit_detail::linear_solve(j,std::move(rhs));
            for(std::size_t i=0;i<n;++i){
                if(sys.differential[i]){
                    out.state[i][k]=(i==k?1.:0.);
                    out.rate_state[i][k]=z[i];
                }else out.state[i][k]=z[i];
            }
        }
        for(std::size_t k=0;k<m;++k){
            Vector rhs(n);
            for(std::size_t i=0;i<n;++i)rhs[i]=-fp[i][k]/sys.residual_scale[i];
            const auto z=implicit_detail::linear_solve(j,std::move(rhs));
            for(std::size_t i=0;i<n;++i){
                if(sys.differential[i])out.rate_parameter[i][k]=z[i];
                else out.parameter[i][k]=z[i];
            }
        }
        out.accepted=std::move(accepted);
        return out;
    }
    struct CoupledImpact {
        HybridNetwork::Advance accepted;
        std::vector<std::string> coordinates;
        std::vector<bool> differential;
        Vector time_state,time_parameter;
        Matrix state,parameter,net_state,net_parameter;
        double guard_duration_rate=0.,root_defect=0.;
    };
    static CoupledImpact coupled_impact(const HybridNetwork& net,
        const HybridNetwork::State& previous,double end,
        const std::vector<BEParameter>& parameters={},double root_tol=1e-11,
        const NewtonOptions& options={});
    struct CoupledRelease {
        HybridNetwork::Advance accepted;
        std::vector<std::string> coordinates;
        std::vector<bool> differential;
        Vector time_state,time_parameter;
        Matrix state,parameter,net_state,net_parameter;
        double guard_duration_rate=0.,root_defect=0.;
    };
    static CoupledRelease coupled_release(const HybridNetwork& net,
        const HybridNetwork::State& previous,double end,
        const std::vector<BEParameter>& parameters={},double root_tol=1e-11,
        const NewtonOptions& options={});
private:
    static void validate_topology(const HybridNetwork& net,std::size_t m){
        if(net.names_.size()>128||m>128||
           !net.cfg_.hearts.empty()||!net.cfg_.diaphragms.empty()||!net.cfg_.coronary.empty())
            throw std::invalid_argument("Unsupported BE tangent topology or controls");
        for(const auto& v:net.cfg_.nodes)
            if((v.activation!=Activation::passive&&v.activation!=Activation::cosine&&
                v.activation!=Activation::pressure&&v.activation!=Activation::junction)||
                v.beta!=0||v.s!=0||v.slope!=0)
                throw std::invalid_argument("BE tangent requires affine independent storage");
        for(const auto& b:net.cfg_.branches)
            if(b.valve||b.dynamic_valve||b.bed||
               (b.cq>0&&(b.kp<=0||b.kb!=0||b.kv!=0)))
                throw std::invalid_argument("Unsupported switched or nonsmooth BE tangent law");
    }
    static Vector rate_mass(const HybridNetwork& net,const ResidualSystem& sys){
        const auto n=net.names_.size();
        Vector mass(n,0.);
        for(const auto& node:net.cfg_.nodes)
            if(node.activation!=Activation::pressure&&node.activation!=Activation::junction)
                mass[net.dof("V_"+node.name)]=1.;
        for(const auto& b:net.cfg_.branches)
            if(b.l>0)mass[net.dof("Q_"+canonical_branch(b.name))]=b.l;
        mass[net.dof("external_net_ml")]=1.;
        for(const auto& l:net.leaves_){mass[l.theta]=1.;mass[l.w]=1.;}
        for(std::size_t k=0;k<n;++k)
            if(sys.differential[k]!=(mass[k]>0))
                throw SolveFailure("Unrecognized differential rate row");
        return mass;
    }
    static void interior(const HybridNetwork& net,const HybridNetwork::State& state){
        const auto& x=state.value.x;
        for(std::size_t i=0;i<net.leaves_.size();++i){
            const auto& l=net.leaves_[i];
            const double th=x[l.theta],dp=x[l.a]-x[l.b];
            if(state.modes[i]!=HybridNetwork::Mode::free||
               !(th>l.e.min_angle+1e-8&&th<l.e.stop-1e-8)||std::abs(dp)<=1e-6||
               std::abs(HybridNetwork::leaf_area(l,th)-1.)<=1e-7)
                throw SolveFailure("BE tangent outside smooth interior leaflet chart");
        }
        for(const auto& node:net.cfg_.nodes)
            if(node.activation!=Activation::pressure&&node.activation!=Activation::junction&&
               !(x[net.dof("V_"+node.name)]>0))
                throw SolveFailure("BE tangent requires positive storage");
    }
    static void parameter_column(const HybridNetwork& net,const BEParameter& p,
            const ImplicitState& v,Matrix& fp,std::size_t k){
        if(p.kind==BEParameterKind::prescribed_pressure){
            for(const auto& node:net.cfg_.nodes)if(node.name==p.name&&node.activation==Activation::pressure){
                fp[net.dof("P_"+node.name)][k]=-1.;return;
            }
        }else if(p.kind==BEParameterKind::resistance){
            for(const auto& b:net.cfg_.branches)if(b.name==p.name&&b.cq==0&&b.r>0){
                const auto q=net.dof("Q_"+canonical_branch(b.name));
                fp[q][k]=v.x[q];return;
            }
        }else if(p.kind==BEParameterKind::leaflet_kp){
            for(const auto& l:net.leaves_)if(l.e.name==p.name){
                fp[l.w][k]=-(v.x[l.a]-v.x[l.b])*std::cos(v.x[l.theta]);return;
            }
        }else if(p.kind==BEParameterKind::leaflet_upper_stop){
            // The moving bound is differentiated by the discrete guard and
            // reset map in coupled_impact. At fixed state the free-side
            // residual has no direct stop partial; its geometry derivative
            // is carried by the reset angle history column.
            for(const auto& l:net.leaves_)if(l.e.name==p.name)return;
        }
        throw std::invalid_argument("Unknown or unsupported BE tangent parameter: "+p.name);
    }
};
}
