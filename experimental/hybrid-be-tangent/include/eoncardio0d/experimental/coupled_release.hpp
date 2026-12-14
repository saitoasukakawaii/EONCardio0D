#pragma once
#include <eoncardio0d/experimental/coupled_impact.hpp>

namespace eon::cardio::experimental {

// Restricted native lower-contact release tangent. At a zero-area lower
// stop the leaflet flow row is locally regular even though the pressure
// difference crosses zero. Upper release and nonzero-area release are
// excluded because the square-root orifice graph is not smooth at dp=0.
inline HybridBETangent::CoupledRelease HybridBETangent::coupled_release(
        const HybridNetwork& net,const HybridNetwork::State& previous,double end,
        const std::vector<BEParameter>& parameters,double root_tol,const NewtonOptions& options){
    const auto n=net.names_.size(),m=parameters.size(),cols=n+m;
    validate_topology(net,m);
    if(net.leaves_.size()!=1||previous.modes.size()!=1||
       previous.modes.front()!=HybridNetwork::Mode::lower||
       !std::isfinite(end)||end<=previous.value.time_s||
       !std::isfinite(root_tol)||root_tol<=0||root_tol>1e-9)
        throw std::invalid_argument("Invalid coupled lower-release scope or controls");
    const auto& leaf=net.leaves_.front();
    if(leaf.e.min_angle!=0.||HybridNetwork::leaf_area(leaf,leaf.e.min_angle)!=0.)
        throw std::invalid_argument("Coupled release tangent requires a zero-area lower stop");
    for(const auto& node:net.cfg_.nodes)
        if(node.activation==Activation::cosine)
            throw std::invalid_argument("Coupled release tangent requires autonomous residual");
    for(const auto& p:parameters)
        if(p.kind==BEParameterKind::leaflet_upper_stop)
            throw std::invalid_argument("Moving-stop sensitivity is not supported for release");
    const auto& x0=previous.value.x;
    const double bound=leaf.e.min_angle;
    if(std::abs(x0[leaf.theta]-bound)>1e-9||std::abs(x0[leaf.w])>1e-9||
       HybridNetwork::acceleration(leaf,x0)>=-1e-7)
        throw SolveFailure("Previous state is not sustained lower contact");
    const auto before_sys=net.system(previous.modes,false,&previous.value);
    implicit_detail::state_dimensions(before_sys,previous.value);
    auto accepted=net.advance(previous,end,root_tol,0,options);
    if(accepted.substeps!=2||accepted.events.size()!=1||
       accepted.events.front().branch!=leaf.e.name||
       accepted.events.front().kind!="lower_release"||
       accepted.state.modes.size()!=1||accepted.state.modes.front()!=HybridNetwork::Mode::free)
        throw SolveFailure("Expected exactly one isolated lower release and two native substeps");
    const auto& event=accepted.events.front();
    const double h=event.t-previous.value.time_s,k=end-event.t;
    if(!(h>10*root_tol&&k>10*root_tol&&event.lo<=event.t&&event.t<=event.hi&&
         event.hi-event.lo<=1.01*root_tol&&event.hi>event.lo))
        throw SolveFailure("Unresolved native lower-release bracket");
    const auto pre=HybridNetwork::rate_step(before_sys,event.t,previous.value,options);
    const double defect=HybridNetwork::acceleration(leaf,pre.x);
    if(std::abs(pre.x[leaf.theta]-bound)>1e-10||std::abs(pre.x[leaf.w])>1e-10||
       !std::isfinite(defect)||defect< -1e-7||std::abs(defect)>1e-6||
       std::abs(pre.x[leaf.q])>1e-9)
        throw SolveFailure("Native lower-release guard or zero-area state unresolved");
    const std::vector<HybridNetwork::Mode> free_mode{HybridNetwork::Mode::free};
    const auto reset=consistent_initial(net.system(free_mode,true),event.t,pre.x,pre.xdot,options);
    const auto after_sys=net.system(free_mode,false,&reset);
    const auto post=HybridNetwork::rate_step(after_sys,end,reset,options);
    const auto regular_storage=[&](const ImplicitState& v){
        for(const auto& node:net.cfg_.nodes)
            if(node.activation!=Activation::pressure&&node.activation!=Activation::junction&&
               !(v.x[net.dof("V_"+node.name)]>0))
                throw SolveFailure("Nonpositive coupled lower-release storage");
        if(std::abs(HybridNetwork::leaf_area(leaf,v.x[leaf.theta])-1.)<=1e-7)
            throw SolveFailure("Lower release lies on unsupported orifice graph kink");
    };
    regular_storage(pre);regular_storage(reset);regular_storage(post);
    if(std::abs(reset.x[leaf.theta]-bound)>1e-10||std::abs(reset.x[leaf.w])>1e-10)
        throw SolveFailure("Native lower-release consistency remap changed contact history");
    HybridNetwork::State post_state{post,free_mode};
    interior(net,post_state);
    for(std::size_t i=0;i<n;++i)
        if(std::abs(post.x[i]-accepted.state.value.x[i])>1e-9*(1+std::abs(post.x[i])))
            throw SolveFailure("Native lower-release replay endpoint mismatch");
    for(std::size_t b=0;b<net.cfg_.branches.size();++b){
        const auto q=net.dof("Q_"+canonical_branch(net.cfg_.branches[b].name));
        const double I=h*pre.x[q]+k*post.x[q];
        if(std::abs(I-accepted.net_ml[b])>1e-9*(1+std::abs(I)))
            throw SolveFailure("Native lower-release replay transport mismatch");
    }
    struct Local {Matrix x;Vector duration;};
    const auto local=[&](const ResidualSystem& sys,const ImplicitState& value,double dt,
            const Matrix& history,bool contact){
        const auto fx=sys.jacobian(value.time_s,value.x,value.xdot,0.);
        const auto mass=rate_mass(net,sys);
        Matrix J=fx,fp(n,Vector(m));
        for(std::size_t j=0;j<m;++j){
            parameter_column(net,parameters[j],value,fp,j);
            if(contact&&parameters[j].kind==BEParameterKind::leaflet_kp)
                fp[leaf.w][j]=0.;
        }
        for(std::size_t i=0;i<n;++i){
            for(std::size_t j=0;j<n;++j)if(sys.differential[j])J[i][j]*=dt;
            J[i][i]+=mass[i];
            for(double& v:J[i])v/=sys.residual_scale[i];
        }
        Local out{Matrix(n,Vector(cols)),Vector(n)};
        for(std::size_t c=0;c<=cols;++c){
            Vector u(n),rhs(n);
            for(std::size_t j=0;j<n;++j)if(sys.differential[j])
                u[j]=c==cols?value.xdot[j]:history[j][c];
            for(std::size_t i=0;i<n;++i){
                double f=(c>=n&&c<cols)?fp[i][c-n]:0.;
                for(std::size_t j=0;j<n;++j)f+=fx[i][j]*u[j];
                rhs[i]=-f/sys.residual_scale[i];
            }
            const auto z=implicit_detail::linear_solve(J,std::move(rhs));
            for(std::size_t i=0;i<n;++i){
                const double v=sys.differential[i]?u[i]+dt*z[i]:z[i];
                if(!std::isfinite(v))throw SolveFailure("Nonfinite local lower-release tangent");
                if(c==cols)out.duration[i]=v;else out.x[i][c]=v;
            }
        }
        return out;
    };
    Matrix seed(n,Vector(cols));
    for(std::size_t i=0;i<n;++i)if(before_sys.differential[i])seed[i][i]=1.;
    auto a=local(before_sys,pre,h,seed,true);
    // On the zero-area lower stop with Kb=Kv=0, g=Kp*(Pa-Pb).
    // Its state gradient is evaluated on the held-contact side.
    Vector gx(n,0.);
    const double theta=pre.x[leaf.theta],dp=pre.x[leaf.a]-pre.x[leaf.b];
    gx[leaf.a]=leaf.e.kp*std::cos(theta);
    gx[leaf.b]=-leaf.e.kp*std::cos(theta);
    gx[leaf.theta]=-leaf.e.kp*dp*std::sin(theta);
    gx[leaf.w]=-leaf.e.kf;
    double g_tau=0.;
    for(std::size_t i=0;i<n;++i)g_tau+=gx[i]*a.duration[i];
    if(!std::isfinite(g_tau)||g_tau<=1e-7)
        throw SolveFailure("Grazing or ill-conditioned lower-release duration guard");
    Vector time(cols);
    for(std::size_t c=0;c<cols;++c){
        double g=0.;
        for(std::size_t i=0;i<n;++i)g+=gx[i]*a.x[i][c];
        if(c>=n&&parameters[c-n].kind==BEParameterKind::leaflet_kp&&
           parameters[c-n].name==leaf.e.name)
            g+=dp*std::cos(theta);
        time[c]=-g/g_tau;
        for(std::size_t i=0;i<n;++i)a.x[i][c]+=a.duration[i]*time[c];
    }
    // Release has no state reset: theta, omega and all other differential
    // histories pass continuously into the free-mode remainder step.
    auto b=local(after_sys,post,k,a.x,false);
    for(std::size_t i=0;i<n;++i)for(std::size_t c=0;c<cols;++c)
        b.x[i][c]-=b.duration[i]*time[c]; // dk=-d tau
    const auto split=[&](const Vector& v){
        if(!implicit_detail::finite(v))throw SolveFailure("Nonfinite composed lower-release tangent");
        return std::make_pair(Vector(v.begin(),v.begin()+static_cast<std::ptrdiff_t>(n)),
                              Vector(v.begin()+static_cast<std::ptrdiff_t>(n),v.end()));
    };
    CoupledRelease out;
    out.coordinates=net.names_;out.differential=before_sys.differential;
    out.guard_duration_rate=g_tau;out.root_defect=defect;
    auto t=split(time);out.time_state=std::move(t.first);out.time_parameter=std::move(t.second);
    for(const auto& row:b.x){
        auto v=split(row);out.state.push_back(std::move(v.first));out.parameter.push_back(std::move(v.second));
    }
    for(const auto& branch:net.cfg_.branches){
        const auto q=net.dof("Q_"+canonical_branch(branch.name));Vector I(cols);
        for(std::size_t c=0;c<cols;++c)
            I[c]=h*a.x[q][c]+k*b.x[q][c]+(pre.x[q]-post.x[q])*time[c];
        auto v=split(I);out.net_state.push_back(std::move(v.first));out.net_parameter.push_back(std::move(v.second));
    }
    out.accepted=std::move(accepted);
    return out;
}
}
