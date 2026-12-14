#pragma once
#include <eoncardio0d/experimental/hybrid_be_tangent.hpp>

namespace eon::cardio::experimental {

// Native discrete one-impact derivative. Autonomous supported topology,
// exactly one free leaflet, one isolated upper/lower impact, no retry or
// release. Other coupled storage, resistive/inertial flow and junction
// coordinates are retained in the native residual. Named moving bounds are opt-in.
inline HybridBETangent::CoupledImpact HybridBETangent::coupled_impact(
        const HybridNetwork& net,const HybridNetwork::State& previous,double end,
        const std::vector<BEParameter>& parameters,double root_tol,const NewtonOptions& options){
    const auto n=net.names_.size(),m=parameters.size(),cols=n+m;
    validate_topology(net,m);
    if(net.leaves_.size()!=1||previous.modes.size()!=1||
       !std::isfinite(end)||end<=previous.value.time_s||
       !std::isfinite(root_tol)||root_tol<=0||root_tol>1e-9)
        throw std::invalid_argument("Invalid coupled impact scope or controls");
    for(const auto& node:net.cfg_.nodes)
        if(node.activation==Activation::cosine)
            throw std::invalid_argument("Coupled impact tangent requires autonomous residual");
    const auto before_sys=net.system(previous.modes,false,&previous.value);
    implicit_detail::state_dimensions(before_sys,previous.value);
    interior(net,previous);
    const auto& leaf=net.leaves_.front();
    for(const auto& p:parameters){
        const bool upper_parameter=p.kind==BEParameterKind::leaflet_upper_stop;
        const bool lower_parameter=p.kind==BEParameterKind::leaflet_lower_stop;
        if((upper_parameter||lower_parameter)&&p.name!=leaf.e.name)
            throw std::invalid_argument("Stop tangent parameter must name the active leaflet");
        if(lower_parameter&&!(leaf.e.min_angle>1e-8))
            throw std::invalid_argument("Moving lower stop requires strictly positive interior bound");
    }
    auto accepted=net.advance(previous,end,root_tol,0,options);
    if(accepted.substeps!=2||accepted.events.size()!=1||accepted.events.front().branch!=leaf.e.name)
        throw SolveFailure("Expected exactly two native substeps and one isolated impact");
    const auto& event=accepted.events.front();
    const bool upper=event.kind=="upper_impact";
    if(!upper&&event.kind!="lower_impact")throw SolveFailure("Release is not an impact");
    for(const auto& p:parameters)
        if(upper&&p.kind==BEParameterKind::leaflet_lower_stop)
            throw std::invalid_argument("Moving lower stop requires a lower impact");
    const auto mode=upper?HybridNetwork::Mode::upper:HybridNetwork::Mode::lower;
    const double bound=upper?leaf.e.stop:leaf.e.min_angle;
    const double h=event.t-previous.value.time_s,k=end-event.t;
    if(!(h>10*root_tol&&k>10*root_tol&&event.lo<=event.t&&event.t<=event.hi&&
         event.hi-event.lo<=1.01*root_tol&&event.hi>event.lo&&
         accepted.state.modes.size()==1&&accepted.state.modes.front()==mode))
        throw SolveFailure("Unresolved native impact bracket or mode");
    // Replay the two actual native accepted substeps from immutable history.
    auto pre=HybridNetwork::rate_step(before_sys,event.t,previous.value,options);
    const double defect=pre.x[leaf.theta]-bound;
    if(std::abs(defect)>1e-7||std::abs(pre.x[leaf.w]-event.before)>1e-7||
       (upper?pre.x[leaf.w]<=1e-7:pre.x[leaf.w]>=-1e-7))
        throw SolveFailure("Unresolved or grazing native impact");
    auto reset_guess=pre;reset_guess.x[leaf.theta]=bound;reset_guess.x[leaf.w]=0.;
    const std::vector<HybridNetwork::Mode> contact{mode};
    const auto reset=consistent_initial(net.system(contact,true),event.t,
        reset_guess.x,reset_guess.xdot,options);
    const auto after_sys=net.system(contact,false,&reset);
    const auto post=HybridNetwork::rate_step(after_sys,end,reset,options);
    const auto regular=[&](const ImplicitState& v){
        for(const auto& node:net.cfg_.nodes)
            if(node.activation!=Activation::pressure&&node.activation!=Activation::junction&&
               !(v.x[net.dof("V_"+node.name)]>0))throw SolveFailure("Nonpositive impact storage");
        if(std::abs(v.x[leaf.a]-v.x[leaf.b])<=1e-6||
           std::abs(HybridNetwork::leaf_area(leaf,v.x[leaf.theta])-1.)<=1e-7)
            throw SolveFailure("Impact lies on unsupported constitutive kink");
    };
    regular(pre);regular(reset);regular(post);
    for(const auto* v:{&reset,&post}){
        const double a=HybridNetwork::acceleration(leaf,v->x);
        if(upper?a<=1e-7:a>=-1e-7)throw SolveFailure("Contact is not strictly sustained");
    }
    for(std::size_t i=0;i<n;++i)
        if(std::abs(post.x[i]-accepted.state.value.x[i])>1e-9*(1+std::abs(post.x[i])))
            throw SolveFailure("Native impact replay endpoint mismatch");
    for(std::size_t b=0;b<net.cfg_.branches.size();++b){
        const auto q=net.dof("Q_"+canonical_branch(net.cfg_.branches[b].name));
        const double I=h*pre.x[q]+k*post.x[q];
        if(std::abs(I-accepted.net_ml[b])>1e-9*(1+std::abs(I)))
            throw SolveFailure("Native impact replay transport mismatch");
    }
    // Derivative of the rate-coordinate residual at an accepted endpoint:
    // x_d = old_d + h*z_d; x_a=z_a. For duration sensitivity dh,
    // J dz = -Fx*(u + xdot*dh) - Fp. Autonomous F has no F_t term.
    // Return fixed-duration endpoint columns and a separate duration column.
    struct Local {Matrix x;Vector duration;};
    const auto local=[&](const ResidualSystem& sys,const ImplicitState& value,double dt,
            const Matrix& history,bool seated){
        auto v=value;
        // Bisection returns the crossed side of the bracket. At an impact
        // use the derivative on the admissible FREE side of the exact stop,
        // not the derivative of the exterior clamp or bisection rounding.
        // The seated angle is exactly the same moving bound. Select its
        // admissible-side derivative rather than a rounding-dependent clamp.
        v.x[leaf.theta]=bound;
        const auto fx=sys.jacobian(v.time_s,v.x,v.xdot,0.);
        const auto mass=rate_mass(net,sys);
        Matrix J=fx,fp(n,Vector(m));
        for(std::size_t j=0;j<m;++j){
            // At fixed angle, the free-side residual has no explicit bound
            // partial. Its geometry derivative is carried by theta through
            // the guard and contact history. Do not expose this zero partial
            // to unsupported release or event-free APIs.
            if(parameters[j].kind!=BEParameterKind::leaflet_lower_stop)
                parameter_column(net,parameters[j],v,fp,j);
            if(seated&&parameters[j].kind==BEParameterKind::leaflet_kp)fp[leaf.w][j]=0.;
        }
        for(std::size_t i=0;i<n;++i){
            for(std::size_t j=0;j<n;++j)if(sys.differential[j])J[i][j]*=dt;
            J[i][i]+=mass[i];
            for(double& x:J[i])x/=sys.residual_scale[i];
        }
        Local out{Matrix(n,Vector(cols)),Vector(n)};
        for(std::size_t c=0;c<=cols;++c){
            Vector u(n),rhs(n);
            for(std::size_t j=0;j<n;++j)if(sys.differential[j])
                u[j]=c==cols?v.xdot[j]:history[j][c];
            for(std::size_t i=0;i<n;++i){
                double f=(c>=n&&c<cols)?fp[i][c-n]:0.;
                for(std::size_t j=0;j<n;++j)f+=fx[i][j]*u[j];
                rhs[i]=-f/sys.residual_scale[i];
            }
            const auto z=implicit_detail::linear_solve(J,std::move(rhs));
            for(std::size_t i=0;i<n;++i){
                const double x=sys.differential[i]?u[i]+dt*z[i]:z[i];
                if(!std::isfinite(x))throw SolveFailure("Nonfinite local impact tangent");
                if(c==cols)out.duration[i]=x;else out.x[i][c]=x;
            }
        }
        return out;
    };
    Matrix seed(n,Vector(cols));
    for(std::size_t i=0;i<n;++i)if(before_sys.differential[i])seed[i][i]=1.;
    auto a=local(before_sys,pre,h,seed,false);
    const double g=a.duration[leaf.theta];
    if(!std::isfinite(g)||(upper?g<=1e-7:g>=-1e-7))
        throw SolveFailure("Grazing or ill-conditioned discrete duration guard");
    const auto moving_active_stop=[&](std::size_t c){
        if(c<n)return false;
        const auto& p=parameters[c-n];
        return p.name==leaf.e.name&&
            p.kind==(upper?BEParameterKind::leaflet_upper_stop:BEParameterKind::leaflet_lower_stop);
    };
    Vector time(cols);
    for(std::size_t c=0;c<cols;++c){
        // Guard is theta-bound for either impact. The stop parameter enters
        // the guard directly with derivative -1.
        time[c]=-(a.x[leaf.theta][c]-(moving_active_stop(c)?1.:0.))/g;
        for(std::size_t i=0;i<n;++i)a.x[i][c]+=a.duration[i]*time[c];
    }
    // Impact reset fixes theta to the active bound and omega to zero.
    // A moving active stop therefore contributes d(theta_reset)/d(stop)=1.
    Matrix remap=a.x;
    std::fill(remap[leaf.theta].begin(),remap[leaf.theta].end(),0.);
    std::fill(remap[leaf.w].begin(),remap[leaf.w].end(),0.);
    for(std::size_t c=0;c<cols;++c)if(moving_active_stop(c))remap[leaf.theta][c]=1.;
    auto b=local(after_sys,post,k,remap,true);
    for(std::size_t i=0;i<n;++i)for(std::size_t c=0;c<cols;++c)
        b.x[i][c]-=b.duration[i]*time[c]; // dk=-d tau
    const auto split=[&](const Vector& v){
        if(!implicit_detail::finite(v))throw SolveFailure("Nonfinite composed impact tangent");
        return std::make_pair(Vector(v.begin(),v.begin()+static_cast<std::ptrdiff_t>(n)),
                              Vector(v.begin()+static_cast<std::ptrdiff_t>(n),v.end()));
    };
    CoupledImpact out;
    out.coordinates=net.names_;out.differential=before_sys.differential;
    out.guard_duration_rate=g;out.root_defect=defect;
    auto t=split(time);out.time_state=std::move(t.first);out.time_parameter=std::move(t.second);
    for(const auto& row:b.x){
        auto x=split(row);out.state.push_back(std::move(x.first));out.parameter.push_back(std::move(x.second));
    }
    for(const auto& br:net.cfg_.branches){
        const auto q=net.dof("Q_"+canonical_branch(br.name));Vector I(cols);
        for(std::size_t c=0;c<cols;++c)
            I[c]=h*a.x[q][c]+k*b.x[q][c]+(pre.x[q]-post.x[q])*time[c];
        auto x=split(I);out.net_state.push_back(std::move(x.first));out.net_parameter.push_back(std::move(x.second));
    }
    out.accepted=std::move(accepted);
    return out;
}
}
