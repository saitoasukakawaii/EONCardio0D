#include "bootstrap_blocks.hpp"
#include "local_spread.hpp"
#include <eoncardio0d/experimental/phase_inverse.hpp>
#include <eoncardio0d/experimental/phase_inverse_diagnostics.hpp>
#include <cstdint>
#ifdef EON_PHASE_CLI_EONOPT
#include <eoncardio0d/experimental/phase_eonopt.hpp>
#include <eoncardio0d/experimental/phase_eonopt_trust.hpp>
#include <eoncardio0d/experimental/phase_matrix_free_trust.hpp>
#endif
#include <yaml-cpp/yaml.h>
#include <json/json.h>
#include <array>
#include <charconv>
#include <fstream>
#include <iostream>
#include <locale>
#include <random>
#include <sstream>
#include <set>
#include <string>

namespace {
using namespace eon::cardio::phase;
using Node=YAML::Node;

[[noreturn]] void fail(const std::string& where,const std::string& why){
    throw std::invalid_argument(where+": "+why);
}
void fields(const Node& n,std::initializer_list<const char*> allowed,const std::string& where){
    if(!n.IsMap())fail(where,"expected mapping");
    std::set<std::string> seen;
    for(const auto& item:n){
        if(!item.first.IsScalar())fail(where,"expected scalar key");
        const auto key=item.first.Scalar();
        if(std::find(allowed.begin(),allowed.end(),key)==allowed.end())fail(where,"unknown key "+key);
        if(!seen.insert(key).second)fail(where,"duplicate key "+key);
    }
}
void sequence(const Node& n,std::size_t minimum,std::size_t maximum,const std::string& where){
    if(!n.IsSequence()||n.size()<minimum||n.size()>maximum)fail(where,"invalid sequence length");
}
std::string name(const Node& n,const std::string& where){
    if(!n.IsScalar())fail(where,"expected name");
    const auto s=n.Scalar();
    if(s.empty()||s.size()>128||s.find('\0')!=std::string::npos)fail(where,"invalid name");
    return s;
}
void numeric_scalar(const Node& n,const std::string& where){
    if(!n.IsScalar()||n.Tag()=="!"||n.Tag()=="tag:yaml.org,2002:str")
        fail(where,"expected unquoted scalar");
}
double number(const Node& n,const std::string& where){
    numeric_scalar(n,where);
    const double x=n.as<double>();
    if(!std::isfinite(x))fail(where,"expected finite number");
    return x;
}
unsigned count(const Node& n,const std::string& where){
    numeric_scalar(n,where);
    const auto s=n.Scalar();
    unsigned x=0;
    const auto p=std::from_chars(s.data(),s.data()+s.size(),x);
    if(p.ec!=std::errc{}||p.ptr!=s.data()+s.size())fail(where,"expected unsigned decimal integer");
    return x;
}
bool boolean(const Node& n,const std::string& where){
    numeric_scalar(n,where);
    const auto s=n.Scalar();
    if(s=="true")return true;
    if(s=="false")return false;
    fail(where,"expected true or false");
}
std::size_t lookup(const std::vector<std::string>& names,const std::string& key,const std::string& where){
    const auto pos=std::find(names.begin(),names.end(),key);
    if(pos==names.end())fail(where,"unknown name "+key);
    return static_cast<std::size_t>(pos-names.begin());
}
void unique_names(const std::vector<std::string>& names,const std::string& where){
    if(std::set<std::string>(names.begin(),names.end()).size()!=names.size())fail(where,"duplicate names");
}
struct Observation {
    std::string id;
    ObjectiveTerm term;
    bool training;
};
struct Job {
    Config model;
    Grid grid;
    double inventory=0.;
    std::vector<InverseVariable> variables;
    std::vector<Observation> observations;
    Objective data{"training",{}};
    std::string backend="native_adjoint";
    InverseOptions options;
#ifdef EON_PHASE_CLI_EONOPT
    EonOptInverseOptions pattern_options;
    eonopt::TrustOptions trust_options;
#endif
};

Job decode(const Node& root){
    fields(root,{"schema_version","inventory_ml","scheme","nodes","branches","phases",
                 "variables","observations","options","backend"},"job");
    if(count(root["schema_version"],"schema_version")!=1)fail("job","unsupported schema version");
    Job job;
    if(root["backend"].IsDefined())job.backend=name(root["backend"],"backend");
    if(job.backend!="native_adjoint"&&job.backend!="eonopt_pattern"&&job.backend!="eonopt_trust"&&
       job.backend!="eonopt_matrix_free_trust")
        fail("backend","unsupported optimizer");
#ifndef EON_PHASE_CLI_EONOPT
    if(job.backend!="native_adjoint")fail("backend","EONOpt backend unavailable in this build");
#endif
    job.inventory=number(root["inventory_ml"],"inventory_ml");
    const auto scheme=name(root["scheme"],"scheme");
    if(scheme=="backward_euler")job.grid.scheme=Scheme::backward_euler;
    else if(scheme=="trapezoidal")job.grid.scheme=Scheme::trapezoidal;
    else fail("scheme","unsupported integration scheme");

    const auto nodes=root["nodes"];
    sequence(nodes,2,32,"nodes");
    for(const auto& item:nodes)job.model.nodes.push_back(name(item,"node"));
    unique_names(job.model.nodes,"nodes");
    const auto branches=root["branches"];
    sequence(branches,1,256,"branches");
    std::vector<std::string> branch_names,phase_names;
    for(const auto& entry:branches){
        fields(entry,{"name","from","to","resistance","forward_only"},"branch");
        const auto id=name(entry["name"],"branch.name");
        branch_names.push_back(id);
        job.model.branches.push_back({id,
            lookup(job.model.nodes,name(entry["from"],"branch.from"),"branch.from"),
            lookup(job.model.nodes,name(entry["to"],"branch.to"),"branch.to"),
            number(entry["resistance"],"branch.resistance"),
            boolean(entry["forward_only"],"branch.forward_only")});
    }
    unique_names(branch_names,"branches");
    const auto phases=root["phases"];
    sequence(phases,1,32,"phases");
    for(const auto& entry:phases){
        fields(entry,{"name","duration_s","steps","storage","open_branches"},"phase");
        Phase ph;
        ph.name=name(entry["name"],"phase.name");
        if(ph.name=="*")fail("phase.name","reserved global marker");
        phase_names.push_back(ph.name);
        ph.duration_s=number(entry["duration_s"],"phase.duration_s");
        const auto steps=count(entry["steps"],"phase.steps");
        if(steps==0||steps>20000)fail("phase.steps","outside supported adjoint range");
        job.grid.steps.push_back(steps);
        const auto storage=entry["storage"];
        sequence(storage,job.model.nodes.size(),job.model.nodes.size(),"phase.storage");
        ph.storage.resize(job.model.nodes.size());
        std::vector<bool> seen(job.model.nodes.size(),false);
        for(const auto& item:storage){
            fields(item,{"node","compliance","reference_volume"},"storage");
            const auto i=lookup(job.model.nodes,name(item["node"],"storage.node"),"storage.node");
            if(seen[i])fail("storage","duplicate node");
            seen[i]=true;
            ph.storage[i]={number(item["compliance"],"storage.compliance"),
                           number(item["reference_volume"],"storage.reference_volume")};
        }
        const auto opened=entry["open_branches"];
        sequence(opened,0,branch_names.size(),"phase.open_branches");
        ph.open.assign(branch_names.size(),false);
        for(const auto& item:opened){
            const auto i=lookup(branch_names,name(item,"open branch"),"phase.open_branches");
            if(ph.open[i])fail("phase.open_branches","duplicate branch");
            ph.open[i]=true;
        }
        job.model.phases.push_back(std::move(ph));
    }
    unique_names(phase_names,"phases");

    const auto variables=root["variables"];
    sequence(variables,1,64,"variables");
    for(const auto& entry:variables){
        fields(entry,{"kind","name","phase","scale","lower","upper","initial","prior","penalty"},"variable");
        const auto kind=name(entry["kind"],"variable.kind");
        const auto id=name(entry["name"],"variable.name");
        const auto ph=name(entry["phase"],"variable.phase");
        Parameter p;
        if(kind=="resistance"){
            p.kind=ParameterKind::relative_resistance;
            p.index=lookup(branch_names,id,"variable.name");
            if(ph!="*")fail("variable.phase","resistance requires global phase *");
        }else{
            if(kind=="compliance")p.kind=ParameterKind::relative_compliance;
            else if(kind=="reference_volume")p.kind=ParameterKind::reference_volume_ml;
            else fail("variable.kind","unsupported parameter");
            p.index=lookup(job.model.nodes,id,"variable.name");
        }
        p.phase_index=ph=="*"?all_phases:lookup(phase_names,ph,"variable.phase");
        job.variables.push_back({p,number(entry["scale"],"variable.scale"),
            number(entry["lower"],"variable.lower"),number(entry["upper"],"variable.upper"),
            number(entry["initial"],"variable.initial"),number(entry["prior"],"variable.prior"),
            number(entry["penalty"],"variable.penalty")});
    }
    const auto observations=root["observations"];
    const std::size_t observation_limit=job.backend=="eonopt_matrix_free_trust"?4096u:256u;
    sequence(observations,1,observation_limit,"observations");
    std::set<std::string> ids;
    for(const auto& entry:observations){
        fields(entry,{"id","phase","step","kind","name","target","weight","role"},"observation");
        const auto id=name(entry["id"],"observation.id");
        if(!ids.insert(id).second)fail("observation.id","duplicate id");
        const auto ph=lookup(phase_names,name(entry["phase"],"observation.phase"),"observation.phase");
        const auto step=count(entry["step"],"observation.step");
        if(step>job.grid.steps[ph])fail("observation.step","outside phase grid");
        const auto kind=name(entry["kind"],"observation.kind");
        ObservableKind k;
        if(kind=="volume")k=ObservableKind::volume;
        else if(kind=="pressure")k=ObservableKind::pressure;
        else if(kind=="flow")k=ObservableKind::flow;
        else if(kind=="transport")k=ObservableKind::transport;
        else fail("observation.kind","unsupported observable");
        const bool storage=k==ObservableKind::volume||k==ObservableKind::pressure;
        const auto index=lookup(storage?job.model.nodes:branch_names,name(entry["name"],"observation.name"),
                                "observation.name");
        const double weight=number(entry["weight"],"observation.weight");
        if(weight<0.)fail("observation.weight","must be nonnegative");
        const auto role=name(entry["role"],"observation.role");
        if(role!="training"&&role!="holdout")fail("observation.role","expected training or holdout");
        const ObjectiveTerm term{ph,step,k,index,number(entry["target"],"observation.target"),weight};
        job.observations.push_back({id,term,role=="training"});
        if(role=="training")job.data.terms.push_back(term);
    }
    const auto opt=root["options"];
    if(opt.IsDefined()){
        if(job.backend=="native_adjoint"){
            fields(opt,{"gradient_tolerance","max_iterations","max_evaluations","max_backtracks"},"options");
            if(opt["gradient_tolerance"])job.options.gradient_tolerance=number(opt["gradient_tolerance"],"gradient_tolerance");
            if(opt["max_iterations"])job.options.max_iterations=count(opt["max_iterations"],"max_iterations");
            if(opt["max_evaluations"])job.options.max_evaluations=count(opt["max_evaluations"],"max_evaluations");
            if(opt["max_backtracks"])job.options.max_backtracks=count(opt["max_backtracks"],"max_backtracks");
        }
#ifdef EON_PHASE_CLI_EONOPT
        else if(job.backend=="eonopt_pattern"){
            fields(opt,{"gradient_tolerance","max_evaluations","initial_step","step_tolerance"},"options");
            auto& o=job.pattern_options;
            if(opt["gradient_tolerance"])o.stationarity_tolerance=number(opt["gradient_tolerance"],"gradient_tolerance");
            if(opt["max_evaluations"])o.search.max_evaluations=count(opt["max_evaluations"],"max_evaluations");
            if(opt["initial_step"])o.search.initial_step=number(opt["initial_step"],"initial_step");
            if(opt["step_tolerance"])o.search.step_tolerance=number(opt["step_tolerance"],"step_tolerance");
        }else if(job.backend=="eonopt_trust"||job.backend=="eonopt_matrix_free_trust"){
            fields(opt,{"gradient_tolerance","max_iterations","max_evaluations","max_actions",
                        "max_cg_iterations","cg_relative_tolerance","initial_radius",
                        "min_radius","max_radius","accept_ratio"},"options");
            auto& o=job.trust_options;
            if(opt["gradient_tolerance"])o.gradient_tolerance=number(opt["gradient_tolerance"],"gradient_tolerance");
            if(opt["max_iterations"])o.max_iterations=count(opt["max_iterations"],"max_iterations");
            if(opt["max_evaluations"])o.max_evaluations=count(opt["max_evaluations"],"max_evaluations");
            if(opt["max_actions"])o.max_actions=count(opt["max_actions"],"max_actions");
            if(opt["max_cg_iterations"])o.max_cg_iterations=count(opt["max_cg_iterations"],"max_cg_iterations");
            if(opt["cg_relative_tolerance"])o.cg_relative_tolerance=number(opt["cg_relative_tolerance"],"cg_relative_tolerance");
            if(opt["initial_radius"])o.initial_radius=number(opt["initial_radius"],"initial_radius");
            if(opt["min_radius"])o.min_radius=number(opt["min_radius"],"min_radius");
            if(opt["max_radius"])o.max_radius=number(opt["max_radius"],"max_radius");
            if(opt["accept_ratio"])o.accept_ratio=number(opt["accept_ratio"],"accept_ratio");
        }
#endif
    }
    return job;
}

std::string read_job(const char* path){
    std::ifstream file(path,std::ios::binary);
    if(!file)throw std::runtime_error("Cannot open job file");
    std::string data;
    std::array<char,4096> buffer{};
    constexpr std::size_t limit=1024*1024;
    while(file){
        file.read(buffer.data(),static_cast<std::streamsize>(buffer.size()));
        const auto n=static_cast<std::size_t>(file.gcount());
        if(data.size()+n>limit)fail("job","file exceeds 1 MiB");
        data.append(buffer.data(),n);
    }
    if(file.bad()||!file.eof())throw std::runtime_error("Cannot read job file");
    if(data.find('\0')!=std::string::npos)fail("job","NUL byte");
    return data;
}
Json::Value vector_json(const Vector& v){
    Json::Value result(Json::arrayValue);
    for(double x:v){
        if(!std::isfinite(x))throw std::runtime_error("Nonfinite result");
        result.append(x);
    }
    return result;
}
const char* status_name(InverseStatus status){
    switch(status){
        case InverseStatus::converged:return "converged";
        case InverseStatus::iteration_limit:return "iteration_limit";
        case InverseStatus::evaluation_limit:return "evaluation_limit";
        case InverseStatus::line_search_failed:return "line_search_failed";
    }
    throw std::logic_error("Unknown inverse result status");
}

// Preserve backend-specific termination semantics. Unknown diagnostics are
// JSON null, never fabricated as zero counters or empty objective histories.
struct UnifiedFit {
    std::string status;
    bool converged=false,stationary=false;
    Vector coordinates;
    InverseEvaluation evaluation;
    double projected_gradient_inf=0.,gradient_tolerance=0.;
    std::size_t evaluations=0;
    Json::Value iterations,history,invalid_trials,last_invalid_trial;
    Json::Value optimizer{Json::objectValue};
    // Optional retained training predictions for comparison with reporting.
    Vector cached_training_predictions;
};
Json::Value integer_json(std::size_t n){return Json::Value(static_cast<Json::UInt64>(n));}
#ifdef EON_PHASE_CLI_EONOPT
const char* pattern_stop(eonopt::StopReason stop){
    switch(stop){
        case eonopt::StopReason::converged:return "mesh_converged";
        case eonopt::StopReason::evaluation_limit:return "evaluation_limit";
        case eonopt::StopReason::iteration_limit:return "iteration_limit";
        case eonopt::StopReason::roundoff_limited:return "roundoff_limited";
        case eonopt::StopReason::failed:return "failed";
    }
    throw std::logic_error("Unknown EONOpt pattern stop");
}
const char* trust_stop(eonopt::TrustStop stop){
    switch(stop){
        case eonopt::TrustStop::stationary:return "stationary";
        case eonopt::TrustStop::evaluation_limit:return "evaluation_limit";
        case eonopt::TrustStop::action_limit:return "action_limit";
        case eonopt::TrustStop::iteration_limit:return "iteration_limit";
        case eonopt::TrustStop::radius_limit:return "radius_limit";
    }
    throw std::logic_error("Unknown EONOpt trust stop");
}
#endif
Json::Value rank_json(const RankReport& rank){
    Json::Value out(Json::objectValue);
    out["rank"]=integer_json(rank.rank);out["nullity"]=integer_json(rank.nullity);
    out["singular_values"]=vector_json(rank.singular_values);out["cutoff"]=rank.cutoff;
    if(std::isfinite(rank.full_column_condition))
        out["full_column_condition"]=rank.full_column_condition;
    else out["full_column_condition"]=Json::Value();
    out["sweeps"]=rank.sweeps;
    return out;
}
UnifiedFit fit_job(const Job& job){
    UnifiedFit out;
    const Network base(job.model);
    if(job.backend=="native_adjoint"){
        const PhaseInverseProblem problem(base,job.inventory,job.grid,job.variables,job.data);
        auto fit=fit_phase_inverse(problem,job.options);
        out.status=status_name(fit.status);out.converged=fit.status==InverseStatus::converged;
        out.gradient_tolerance=job.options.gradient_tolerance;
        out.projected_gradient_inf=fit.projected_gradient_inf;
        out.stationary=out.projected_gradient_inf<=out.gradient_tolerance;
        out.evaluations=fit.evaluations;out.iterations=fit.iterations;
        out.history=vector_json(fit.objective_history);out.invalid_trials=fit.invalid_trials;
        out.last_invalid_trial=fit.last_invalid_trial;
        out.optimizer["stop"]=out.status;
        out.coordinates=std::move(fit.coordinates);out.evaluation=std::move(fit.evaluation);
        return out;
    }
#ifdef EON_PHASE_CLI_EONOPT
    if(job.backend=="eonopt_pattern"){
        const PhaseInverseProblem problem(base,job.inventory,job.grid,job.variables,job.data);
        auto fit=fit_phase_eonopt(problem,job.pattern_options);
        out.converged=fit.accepted();out.stationary=fit.stationary;
        out.gradient_tolerance=job.pattern_options.stationarity_tolerance;
        out.projected_gradient_inf=fit.projected_gradient_inf;
        out.status=out.converged?"converged":fit.search.stop==eonopt::StopReason::converged?
                   "mesh_nonstationary":pattern_stop(fit.search.stop);
        out.evaluations=fit.search.evaluations;
        out.optimizer["stop"]=pattern_stop(fit.search.stop);
        out.optimizer["detail"]=fit.search.detail;
        out.optimizer["mesh_converged"]=fit.search.stop==eonopt::StopReason::converged;
        out.coordinates=std::move(fit.search.parameters);out.evaluation=std::move(fit.evaluation);
        return out;
    }
    if(job.backend=="eonopt_trust"){
        const PhaseGaussNewtonProblem problem(base,job.inventory,job.grid,job.variables,job.data);
        auto fit=fit_phase_eonopt_trust(problem,job.trust_options);
        out.converged=fit.accepted();out.stationary=fit.stationary;
        out.gradient_tolerance=job.trust_options.gradient_tolerance;
        out.projected_gradient_inf=fit.independent_projected_gradient;
        out.status=out.converged?"converged":fit.trust.stop==eonopt::TrustStop::stationary?
                   "stationarity_mismatch":trust_stop(fit.trust.stop);
        out.evaluations=fit.native_evaluations;out.iterations=integer_json(fit.trust.iterations);
        out.optimizer["stop"]=trust_stop(fit.trust.stop);
        out.optimizer["curvature_actions"]=integer_json(fit.curvature_actions);
        out.optimizer["accepted_steps"]=integer_json(fit.trust.accepted);
        out.optimizer["rejected_steps"]=integer_json(fit.trust.rejected);
        out.optimizer["negative_curvature"]=integer_json(fit.trust.negative_curvature);
        out.optimizer["radius"]=fit.trust.radius;
        out.optimizer["backend_projected_gradient"]=fit.trust.projected_gradient;
        out.optimizer["training_data_rank"]=rank_json(fit.evaluation.data_rank);
        out.coordinates=std::move(fit.trust.x);out.evaluation=std::move(fit.evaluation.inverse);
        return out;
    }
    if(job.backend=="eonopt_matrix_free_trust"){
        const PhaseMatrixFreeInverseProblem problem(base,job.inventory,job.grid,job.variables,job.data);
        auto fit=fit_phase_matrix_free_trust(problem,job.trust_options);
        out.converged=fit.accepted();out.stationary=fit.stationary;
        out.gradient_tolerance=job.trust_options.gradient_tolerance;
        out.projected_gradient_inf=fit.independent_projected_gradient;
        out.status=out.converged?"converged":fit.trust.stop==eonopt::TrustStop::stationary?
                   "stationarity_mismatch":trust_stop(fit.trust.stop);
        out.evaluations=fit.native_evaluations;out.iterations=integer_json(fit.trust.iterations);
        out.optimizer["stop"]=trust_stop(fit.trust.stop);
        out.optimizer["curvature_actions"]=integer_json(fit.trust.actions);
        out.optimizer["accepted_steps"]=integer_json(fit.trust.accepted);
        out.optimizer["rejected_steps"]=integer_json(fit.trust.rejected);
        out.optimizer["negative_curvature"]=integer_json(fit.trust.negative_curvature);
        out.optimizer["radius"]=fit.trust.radius;
        out.optimizer["backend_projected_gradient"]=fit.trust.projected_gradient;
        // Do not materialize J merely to provide a rank diagnostic.
        out.optimizer["training_data_rank"]=Json::Value();
        out.optimizer["primal_trajectories"]=integer_json(fit.primal_trajectories);
        out.optimizer["directional_actions"]=integer_json(fit.directional_actions);
        out.optimizer["transpose_actions"]=integer_json(fit.transpose_actions);
        // A separate reporting orbit is not counted by the optimizer.
        out.optimizer["reporting_primal_trajectories"]=1;
        out.cached_training_predictions=std::move(fit.predictions);
        if(out.cached_training_predictions.size()!=job.data.terms.size())
            throw std::runtime_error("Matrix-free training prediction layout mismatch");
        out.coordinates=std::move(fit.trust.x);out.evaluation=std::move(fit.evaluation);
        return out;
    }
#endif
    fail("backend","EONOpt backend unavailable in this build");
}
Json::Value capabilities(){
    Json::Value out(Json::objectValue),backends(Json::objectValue);
    out["schema_version"]=1;
    backends["native_adjoint"]=true;
#ifdef EON_PHASE_CLI_EONOPT
    backends["eonopt_pattern"]=true;backends["eonopt_trust"]=true;
    backends["eonopt_matrix_free_trust"]=true;
#else
    backends["eonopt_pattern"]=false;backends["eonopt_trust"]=false;
    backends["eonopt_matrix_free_trust"]=false;
#endif
    out["backends"]=backends;
    return out;
}
void print_json(const Json::Value& value){
    Json::StreamWriterBuilder writer;writer["indentation"]="  ";writer["precision"]=17;
    std::cout<<Json::writeString(writer,value)<<'\n';
    if(!std::cout)throw std::runtime_error("Cannot write result");
}

// A separate primal pass reports all observations, including holdouts.
// Accumulate signed transport with the native time scheme, retaining
// distinct samples on either side of a zero-time scheduled switch.
Json::Value predictions(const Job& job,const InverseEvaluation& evaluation,
                        const Vector& cached_training_predictions){
    const auto& c=evaluation.config;
    Vector values(job.observations.size()),integral(c.branches.size()),previous;
    std::vector<bool> seen(values.size(),false);
    std::size_t phase=all_phases;
    unsigned step=0;
    const double theta=job.grid.scheme==Scheme::backward_euler?1.:.5;
    const auto orbit=Network(c).periodic(job.inventory,job.grid,[&](std::size_t k,double,const State& state){
        if(k!=phase){phase=k;step=0;}
        else{
            ++step;
            const double h=c.phases[k].duration_s/static_cast<double>(job.grid.steps[k]);
            for(std::size_t j=0;j<integral.size();++j)
                integral[j]+=h*((1.-theta)*previous[j]+theta*state.q[j]);
        }
        previous=state.q;
        for(std::size_t i=0;i<job.observations.size();++i){
            const auto& t=job.observations[i].term;
            if(t.phase!=k||t.step!=step)continue;
            switch(t.kind){
                case ObservableKind::volume:values[i]=state.v.at(t.index);break;
                case ObservableKind::pressure:values[i]=state.p.at(t.index);break;
                case ObservableKind::flow:values[i]=state.q.at(t.index);break;
                case ObservableKind::transport:values[i]=integral.at(t.index);break;
            }
            seen[i]=true;
        }
    });
    for(std::size_t j=0;j<integral.size();++j)
        if(!std::isfinite(integral[j])||std::abs(integral[j]-orbit.cycle.net_ml[j])>2e-10*(1.+std::abs(integral[j])))
            throw std::runtime_error("Prediction transport ledger mismatch");
    Json::Value rows(Json::arrayValue);
    double training_loss=0.;
    std::size_t training_index=0;
    for(std::size_t i=0;i<values.size();++i){
        const auto& o=job.observations[i];
        const double residual=values[i]-o.term.target;
        if(!seen[i]||!std::isfinite(values[i])||!std::isfinite(residual))
            throw std::runtime_error("Missing or nonfinite observation prediction");
        Json::Value row(Json::objectValue);
        row["id"]=o.id;row["role"]=o.training?"training":"holdout";
        row["predicted"]=values[i];row["target"]=o.term.target;
        row["residual"]=residual;row["weight"]=o.term.weight;
        if(o.training){
            if(!cached_training_predictions.empty()){
                const double cached=cached_training_predictions.at(training_index);
                if(!std::isfinite(cached)||std::abs(values[i]-cached)>2e-10*(1.+std::abs(cached)))
                    throw std::runtime_error("Cached training prediction and reporting orbit disagree");
            }
            ++training_index;
            training_loss+=.5*(o.term.weight*residual)*residual;
        }
        rows.append(row);
    }
    if(!std::isfinite(training_loss)||
       std::abs(training_loss-evaluation.data_loss)>2e-9*(1.+std::abs(evaluation.data_loss)))
        throw std::runtime_error("Prediction training loss disagrees with optimizer");
    return rows;
}
Json::Value fitted_model(const Job& job,const Config& c){
    Json::Value out(Json::objectValue),nodes(Json::arrayValue),branches(Json::arrayValue),phases(Json::arrayValue);
    for(const auto& id:c.nodes)nodes.append(id);
    for(const auto& branch:c.branches){
        Json::Value row(Json::objectValue);
        row["name"]=branch.name;row["from"]=c.nodes.at(branch.from);row["to"]=c.nodes.at(branch.to);
        row["resistance"]=branch.resistance;row["forward_only"]=branch.forward_only;branches.append(row);
    }
    for(std::size_t k=0;k<c.phases.size();++k){
        const auto& ph=c.phases[k];
        Json::Value row(Json::objectValue),storage(Json::arrayValue),opened(Json::arrayValue);
        row["name"]=ph.name;row["duration_s"]=ph.duration_s;row["steps"]=job.grid.steps.at(k);
        for(std::size_t j=0;j<c.nodes.size();++j){
            Json::Value item(Json::objectValue);
            item["node"]=c.nodes[j];item["compliance"]=ph.storage[j].compliance;
            item["reference_volume"]=ph.storage[j].reference_volume;storage.append(item);
        }
        for(std::size_t j=0;j<c.branches.size();++j)if(ph.open[j])opened.append(c.branches[j].name);
        row["storage"]=storage;row["open_branches"]=opened;phases.append(row);
    }
    out["nodes"]=nodes;out["branches"]=branches;out["phases"]=phases;
    out["inventory_ml"]=job.inventory;
    out["scheme"]=job.grid.scheme==Scheme::backward_euler?"backward_euler":"trapezoidal";
    return out;
}
// Explicit diagnostic mode. The evaluation point is the job's initial
// coordinate vector, not a newly optimized fit. Priors and holdouts are
// excluded from the data Jacobian; no dense work is hidden in matrix-free fit.
Json::Value sensitivity_report(const Job& job, Matrix* weighted=nullptr){
    const std::size_t m=job.data.terms.size(),n=job.variables.size();
    if(m==0||m>64)fail("sensitivity","requires 1-64 training observations");
    std::uint64_t samples=0;
    for(const auto steps:job.grid.steps)samples+=static_cast<std::uint64_t>(steps)+1;
    const auto width=job.model.nodes.size()+job.model.branches.size();
    if(samples>20000||samples*2*width>2000000||
       samples*n*m*width>50000000)
        fail("sensitivity","aggregate adjoint work budget exceeded");
    const PhaseInverseProblem problem(Network(job.model),job.inventory,job.grid,job.variables,job.data);
    const auto z=problem.initial();
    const Network at_point(problem.config_at(z));
    std::vector<SensitivityCoordinate> coords;
    std::vector<SensitivityObservation> terms;
    Json::Value variables(Json::arrayValue),rows(Json::arrayValue),matrix(Json::arrayValue);
    for(std::size_t i=0;i<n;++i){
        const auto& v=job.variables[i];
        coords.push_back({v.parameter,v.scale});
        const auto& p=v.parameter;
        const bool resistance=p.kind==ParameterKind::relative_resistance;
        Json::Value item(Json::objectValue);
        item["kind"]=resistance?"resistance":p.kind==ParameterKind::relative_compliance?"compliance":"reference_volume";
        item["name"]=resistance?job.model.branches.at(p.index).name:job.model.nodes.at(p.index);
        item["phase"]=p.phase_index==all_phases?"*":job.model.phases.at(p.phase_index).name;
        item["scale"]=v.scale;item["z"]=z[i];item["lower"]=v.lower;item["upper"]=v.upper;
        item["penalty"]=v.penalty;variables.append(item);
    }
    for(const auto& o:job.observations)if(o.training){
        const auto& t=o.term;
        terms.push_back({t.phase,t.step,t.kind,t.index,t.weight});
    }
    const auto result=inverse_diagnostics_detail::data_rank(at_point,job.inventory,job.grid,coords,terms,RankOptions{});
    std::size_t i=0;
    for(const auto& o:job.observations)if(o.training){
        const auto& t=o.term;
        Json::Value row(Json::objectValue);
        row["id"]=o.id;row["phase"]=job.model.phases.at(t.phase).name;
        row["step"]=t.step;row["weight"]=t.weight;row["target"]=t.target;
        row["predicted"]=result.observations.at(i);
        row["kind"]=t.kind==ObservableKind::pressure?"pressure":t.kind==ObservableKind::volume?"volume":
                    t.kind==ObservableKind::flow?"flow":"transport";
        row["name"]=(t.kind==ObservableKind::pressure||t.kind==ObservableKind::volume)?
                    job.model.nodes.at(t.index):job.model.branches.at(t.index).name;
        rows.append(row);matrix.append(vector_json(result.weighted_jacobian.at(i)));
        ++i;
    }
    Json::Value out(Json::objectValue);
    out["schema_version"]=1;out["format"]="eon-phase-data-sensitivity";
    out["evaluation_point"]="job_initial_coordinates";
    out["optimizer_executed"]=false;out["jacobian_convention"]="sqrt(weight)*d_prediction/d_z";
    out["scheme"]=job.grid.scheme==Scheme::backward_euler?"backward_euler":"trapezoidal";
    out["variables"]=variables;out["training_observations"]=rows;out["weighted_jacobian"]=matrix;
    out["data_rank"]=rank_json(result.rank);out["relative_cutoff"]=RankOptions{}.relative_cutoff;
    out["absolute_cutoff"]=RankOptions{}.absolute_cutoff;
    if(weighted)*weighted=result.weighted_jacobian;
    out["adjoint_batches"]=integer_json((m+15)/16);
    return out;
}

Json::Value fit_report(const Job& job,const UnifiedFit& fit){
    Json::Value out(Json::objectValue);
    out["schema_version"]=1;
    out["backend"]=job.backend;out["status"]=fit.status;
    out["converged"]=fit.converged;out["stationary"]=fit.stationary;
    out["gradient_tolerance"]=fit.gradient_tolerance;out["optimizer"]=fit.optimizer;
    out["coordinates"]=vector_json(fit.coordinates);
    out["gradient"]=vector_json(fit.evaluation.gradient);
    out["objective_history"]=fit.history;
    out["data_loss"]=fit.evaluation.data_loss;
    out["regularization_loss"]=fit.evaluation.regularization_loss;
    out["projected_gradient_inf"]=fit.projected_gradient_inf;
    out["iterations"]=fit.iterations;out["evaluations"]=integer_json(fit.evaluations);
    out["invalid_trials"]=fit.invalid_trials;out["last_invalid_trial"]=fit.last_invalid_trial;
    out["observations"]=predictions(job,fit.evaluation,fit.cached_training_predictions);
    out["fitted_model"]=fitted_model(job,fit.evaluation.config);
    return out;
}


std::size_t profile_index(const char* token){
    const std::string s(token);
    std::size_t index=0;
    const auto parsed=std::from_chars(s.data(),s.data()+s.size(),index);
    if(s.empty()||parsed.ec!=std::errc{}||parsed.ptr!=s.data()+s.size())
        fail("profile","expected unsigned zero-based coordinate index");
    return index;
}
double profile_number(const char* token,const char* mode="profile"){
    const std::string s(token);
    if(s.empty()||s.size()>128)fail(mode,"invalid numeric token");
    std::istringstream input(s);
    input.imbue(std::locale::classic());
    double value=0.;
    input>>std::noskipws>>value;
    if(!input||!input.eof()||!std::isfinite(value))
        fail(mode,"expected finite decimal number");
    return value;
}

// Exact conditional optimization: absorb only the fixed coordinate into
// the base model, remove it from the nuisance vector, and preserve all
// observation identities, weights, and other coordinate transforms.
Json::Value profile_report(const Job& job,std::size_t index,double sigma,const Vector& points){
    const double variance=sigma*sigma;
    if(!(sigma>0.)||!std::isfinite(variance)||!(variance>0.))
        fail("profile","positive representable noise variance required");
    if(job.variables.size()<2||job.variables.size()>16||index>=job.variables.size()||
       job.data.terms.empty()||job.data.terms.size()>16||job.observations.size()>64||
       points.size()<2||points.size()>9)
        fail("profile","requires 2-16 coordinates, 1-16 training/at most 64 total observations and 2-9 grid points");
    if(job.backend=="eonopt_pattern")
        fail("profile","requires a supported differentiable backend");
    for(const auto& v:job.variables)
        if(v.penalty!=0.)fail("profile","data likelihood requires zero parameter penalties");
    const auto& fixed=job.variables[index];
    for(std::size_t j=0;j<points.size();++j)
        if(!std::isfinite(points[j])||points[j]<fixed.lower||points[j]>fixed.upper||
           (j&&!(points[j]>points[j-1])))
            fail("profile","grid must be strictly increasing and within original bounds");
    std::uint64_t samples=0;
    for(const auto steps:job.grid.steps)samples+=static_cast<std::uint64_t>(steps)+1;
    if(samples>2000)fail("profile","sample budget exceeded");
    std::uint64_t evaluations=job.options.max_evaluations,actions=0;
#ifdef EON_PHASE_CLI_EONOPT
    if(job.backend!="native_adjoint"){
        evaluations=job.trust_options.max_evaluations;
        actions=job.trust_options.max_actions;
        if(actions==0)fail("profile","positive trust action budget required");
    }
#endif
    const auto fits=static_cast<std::uint64_t>(points.size())+1;
    if(evaluations==0||evaluations>4096||fits*evaluations>8192||fits*actions>20000)
        fail("profile","aggregate declared optimizer budget exceeded");

    // Validate original metadata, including overlap and all parameter
    // endpoints, before dropping the fixed coordinate.
    (void)PhaseInverseProblem(Network(job.model),job.inventory,job.grid,job.variables,job.data);
    const PhaseInverseProblem transform(Network(job.model),job.inventory,job.grid,
                                        {fixed},job.data);
    std::vector<Job> conditional;
    conditional.reserve(points.size());
    for(const auto z:points){
        Job reduced=job;
        reduced.model=transform.config_at(Vector{z});
        reduced.variables.erase(reduced.variables.begin()+static_cast<std::ptrdiff_t>(index));
        (void)PhaseInverseProblem(Network(reduced.model),reduced.inventory,reduced.grid,
                                  reduced.variables,reduced.data);
        conditional.push_back(std::move(reduced));
    }

    Json::Value out(Json::objectValue),indices(Json::arrayValue);
    for(std::size_t j=0;j<job.variables.size();++j)if(j!=index)indices.append(integer_json(j));
    out["schema_version"]=1;
    out["format"]="eon-phase-profile-likelihood";
    out["scope"]="local_stationary_grid_not_global_or_confidence_interval";
    out["noise_model"]="independent_gaussian_variance_sigma_squared_over_positive_weight";
    out["sigma_scale"]=sigma;
    out["fixed_coordinate_index"]=integer_json(index);
    out["nuisance_indices"]=indices;
    out["requested_grid"]=vector_json(points);
    out["optimizer_evaluation_budget_upper_bound"]=integer_json(static_cast<std::size_t>(fits*evaluations));
    out["optimizer_action_budget_upper_bound"]=integer_json(static_cast<std::size_t>(fits*actions));
    out["complete"]=false;
    out["points"]=Json::Value(Json::arrayValue);
    const auto baseline=fit_job(job);
    out["baseline_fit"]=fit_report(job,baseline);
    if(!(baseline.converged&&baseline.stationary)){
        out["status"]="baseline_nonconverged";
        return out;
    }
    const double baseline_loss=baseline.evaluation.data_loss;
    bool complete=true,inconsistent=false;
    for(std::size_t j=0;j<points.size();++j){
        Json::Value point(Json::objectValue);
        point["fixed_coordinate"]=points[j];
        point["delta_data_loss"]=Json::Value();
        point["minus_two_log_likelihood_ratio"]=Json::Value();
        point["roundoff_clamped"]=false;
        try{
            const auto fit=fit_job(conditional[j]);
            Vector full=fit.coordinates;
            full.insert(full.begin()+static_cast<std::ptrdiff_t>(index),points[j]);
            point["nuisance_fit"]=fit_report(conditional[j],fit);
            point["full_coordinates"]=vector_json(full);
            if(!(fit.converged&&fit.stationary)){
                point["status"]="nuisance_nonconverged";
                complete=false;
            }else{
                const double delta=fit.evaluation.data_loss-baseline_loss;
                const double tol=1e-10*std::max({1.,std::abs(baseline_loss),std::abs(fit.evaluation.data_loss)});
                if(!std::isfinite(delta))throw std::runtime_error("Nonfinite profile loss difference");
                point["delta_data_loss"]=delta;
                if(delta < -tol){
                    point["status"]="below_baseline";
                    inconsistent=true;
                }else{
                    const double ratio=2.*(std::max(0.,delta)/variance);
                    if(!std::isfinite(ratio)){
                        point["status"]="likelihood_ratio_unrepresentable";
                        complete=false;
                    }else{
                        point["roundoff_clamped"]=delta<0.;
                        point["minus_two_log_likelihood_ratio"]=ratio;
                        point["status"]="stationary_local_point";
                    }
                }
            }
        }catch(const std::exception& e){
            point["status"]="point_error";
            point["error"]=e.what();
            point["delta_data_loss"]=Json::Value();
            point["minus_two_log_likelihood_ratio"]=Json::Value();
            complete=false;
        }
        out["points"].append(std::move(point));
    }
    if(inconsistent){
        // A better conditional minimum disproves the baseline as the
        // reference for every likelihood ratio, including earlier points.
        for(auto& point:out["points"]){
            point["minus_two_log_likelihood_ratio"]=Json::Value();
            point["roundoff_clamped"]=false;
        }
        out["status"]="baseline_inconsistent";
    }else{
        out["complete"]=complete;
        out["status"]=complete?"complete_local_grid":"incomplete_local_grid";
    }
    return out;
}

// Explicit post-fit pass only. Keep ordinary reports and optimizer counters unchanged.
Json::Value spread_report(Job job,const UnifiedFit& fit,double sigma){
    Json::Value out(Json::objectValue);
    out["sigma"]=sigma;
    out["sd_z"]=Json::Value();
    if(!fit.converged||!fit.stationary){
        out["status"]="not_converged";
        return out;
    }
    Vector penalty;
    bool boundary=false;
    for(std::size_t i=0;i<job.variables.size();++i){
        auto& v=job.variables[i];
        v.initial=fit.coordinates.at(i);
        boundary=boundary||v.initial<=v.lower||v.initial>=v.upper;
        penalty.push_back(v.penalty);
    }
    Matrix weighted;
    const auto diagnostic=sensitivity_report(job,&weighted);
    const auto r=local_spread::triangular(weighted,penalty);
    const auto augmented=sensitivity_rank(r);
    out["penalties"]=vector_json(penalty);
    out["data_rank"]=diagnostic["data_rank"];
    out["augmented_rank"]=rank_json(augmented);
    out["adjoint_batches"]=diagnostic["adjoint_batches"];
    if(boundary)out["status"]="active_bound";
    else if(augmented.rank!=penalty.size())out["status"]="rank_deficient";
    else{
        out["status"]="local_gaussian";
        out["sd_z"]=vector_json(local_spread::marginal(r,sigma));
    }
    return out;
}

unsigned bootstrap_integer(const char* token){
    const std::string s(token);
    unsigned value=0;
    const auto p=std::from_chars(s.data(),s.data()+s.size(),value);
    if(s.empty()||p.ec!=std::errc{}||p.ptr!=s.data()+s.size())
        fail("bootstrap","expected unsigned decimal count and seed");
    return value;
}

double percentile(const Vector& sorted,double probability){
    const double index=probability*static_cast<double>(sorted.size()-1);
    const auto i=static_cast<std::size_t>(index);
    const double t=index-static_cast<double>(i);
    return (1.-t)*sorted.at(i)+t*sorted.at(i+1);
}

Json::Value bootstrap_report(const Job& job,const Json::Value& baseline,
                             double sigma,unsigned repeats,unsigned seed,unsigned workers,
                             const bootstrap_blocks::Cache& cache,bool progress){
    Json::Value result(Json::objectValue),samples(Json::arrayValue);
    result["method"]="parametric_percentile_z";
    result["seed"]=seed;
    result["requested"]=repeats;
    result["sigma"]=sigma;
    result["samples"]=samples;
    result["intervals"]=Json::Value();
    if(baseline["local_uncertainty"]["status"].asString()!="local_gaussian"){
        result["status"]="baseline_unavailable";
        return result;
    }

    // Use the original estimator (including starts, bounds and penalties).
    // Do not draw for holdouts or inert training observations.
    using namespace bootstrap_blocks;
    std::mt19937 rng(seed);
    const auto uniform=[&](){return (static_cast<double>(rng())+.5)/4294967296.;};
    const auto n=job.variables.size();
    std::vector<Vector> columns(n);
    if(!cache.directory.empty())fs::create_directories(cache.directory);
    for(unsigned first=0;first<repeats;first+=width){
        const unsigned count=std::min(width,repeats-first);
        Block samples_z(count);
        const bool reused=cache.load(first,samples_z,n);
        // Advance the same random stream even across reused blocks.
        Block targets(count);
        for(auto& draw:targets){
            for(Json::ArrayIndex i=0;i<job.observations.size();++i){
                const auto& row=job.observations[i];
                if(!row.training||row.term.weight==0.)continue;
                const double radius=std::sqrt(-2.*std::log(uniform()));
                const double noise=radius*std::cos(6.2831853071795864769*uniform());
                const double sd=sigma/std::sqrt(row.term.weight);
                const double target=baseline["observations"][i]["predicted"].asDouble()+sd*noise;
                if(!(sd>0.)||!std::isfinite(target))fail("bootstrap","invalid generated target");
                draw.push_back(target);
            }
        }
        std::vector<std::string> failures(count);
        std::vector<std::exception_ptr> errors(count);
        if(!reused)parallel(count,workers,[&](unsigned k){
            try{
                Job trial=job;
                std::size_t training=0,draw=0;
                for(auto& row:trial.observations){
                    if(!row.training)continue;
                    auto& term=trial.data.terms.at(training++);
                    if(term.weight>0.)row.term.target=term.target=targets[k].at(draw++);
                }
                auto fit=fit_job(trial);
                if(!fit.converged||!fit.stationary)failures[k]=fit.status;
                else samples_z[k]=std::move(fit.coordinates);
            }catch(...){errors[k]=std::current_exception();}
        });
        for(unsigned k=0;k<count;++k){
            if(errors[k])std::rethrow_exception(errors[k]);
            if(!failures[k].empty()){
                result["status"]="refit_failed";
                result["failure_status"]=failures[k];
                result["samples"]=std::move(samples);
                return result;
            }
            for(std::size_t j=0;j<n;++j){
                const double value=samples_z[k].at(j);
                const auto& v=job.variables[j];
                if(!(value>=v.lower&&value<=v.upper))fail("bootstrap","out-of-bounds sample");
                columns[j].push_back(value);
            }
            samples.append(vector_json(samples_z[k]));
        }
        if(!reused)cache.save(first,samples_z);
        if(progress)std::cerr<<"bootstrap "<<(first+count)<<"/"<<repeats
                             <<(reused?" restored":" computed")<<'\n';
    }
    Json::Value intervals(Json::arrayValue);
    for(std::size_t j=0;j<n;++j){
        auto& col=columns[j];
        const auto& v=job.variables[j];
        std::sort(col.begin(),col.end());
        Json::Value entry(Json::objectValue);
        entry["lower"]=percentile(col,.025);
        entry["median"]=percentile(col,.5);
        entry["upper"]=percentile(col,.975);
        entry["bound_hits"]=static_cast<unsigned>(std::count(col.begin(),col.end(),v.lower)
                                               +std::count(col.begin(),col.end(),v.upper));
        intervals.append(entry);
    }
    result["samples"]=std::move(samples);
    result["intervals"]=std::move(intervals);
    result["status"]="complete";
    return result;
}

} // namespace

int main(int argc,char** argv){
    try{
        const bool bootstrap=argc>=6&&argc<=8&&std::string(argv[1])=="--bootstrap";
        const bool spread=bootstrap||(argc==4&&std::string(argv[1])=="--uncertainty");
        const bool sensitivity=argc==3&&std::string(argv[1])=="--sensitivity";
        const bool profile=argc>=2&&std::string(argv[1])=="--profile";
        if((profile&&(argc<7||argc>14))||(!profile&&argc!=2&&!sensitivity&&!spread))
            throw std::invalid_argument("Usage: eon-phase-inverse JOB.yaml | --capabilities | --sensitivity JOB.yaml | --uncertainty JOB.yaml SIGMA | --bootstrap JOB.yaml SIGMA COUNT SEED [WORKERS [DIRECTORY]] | --profile JOB.yaml INDEX SIGMA Z0 Z1 [Z...]");
        if(argc==2&&std::string(argv[1])=="--capabilities"){print_json(capabilities());return 0;}
        const auto input=read_job(argv[(sensitivity||profile||spread)?2:1]);
        const auto docs=YAML::LoadAll(input);
        if(docs.size()!=1)throw std::invalid_argument("Expected exactly one YAML document");
        const auto job=decode(docs.front());
        if(sensitivity){print_json(sensitivity_report(job));return 0;}
        if(profile){
            Vector points;
            for(int i=5;i<argc;++i)points.push_back(profile_number(argv[i]));
            const auto report=profile_report(job,profile_index(argv[3]),profile_number(argv[4]),points);
            print_json(report);
            return report["complete"].asBool()?0:2;
        }
        const double sigma=spread?profile_number(argv[3],"uncertainty"):1.;
        if(spread&&(!(sigma>0.)||job.data.terms.size()>64||job.backend=="eonopt_matrix_free_trust"))
            fail("uncertainty","requires positive sigma, at most 64 training rows and an explicit backend");
        const unsigned repeats=bootstrap?bootstrap_integer(argv[4]):0;
        const unsigned seed=bootstrap?bootstrap_integer(argv[5]):0;
        const unsigned workers=bootstrap&&argc>=7?bootstrap_integer(argv[6]):1;
        if(workers<1||workers>16)fail("bootstrap","workers must be 1-16");
        if(bootstrap&&argc==8&&!*argv[7])fail("bootstrap","empty checkpoint directory");
        if(bootstrap&&(repeats<100||repeats>2000||job.variables.size()>16||
                      std::none_of(job.data.terms.begin(),job.data.terms.end(),
                                   [](const ObjectiveTerm& t){return t.weight>0.;})))
            fail("bootstrap","requires 100-2000 draws, at most 16 variables and positive training weight");
        const auto fit=fit_job(job);
        auto report=fit_report(job,fit);
        if(spread)report["local_uncertainty"]=spread_report(job,fit,sigma);
        if(bootstrap){
            bootstrap_blocks::Cache cache{};
            if(argc==8){
                cache.directory=std::filesystem::u8path(argv[7]);
                Json::StreamWriterBuilder writer;
                writer["precision"]=17;
                std::ostringstream key;
                key<<"eon-bootstrap-v1/"<<seed<<'/'<<repeats<<'/'<<input.size()<<'/'
                   <<input<<Json::writeString(writer,report);
                cache.identity=bootstrap_blocks::checksum(key.str());
            }
            report["bootstrap"]=bootstrap_report(job,report,sigma,repeats,seed,workers,cache,argc>=7);
        }
        print_json(report);
        if(bootstrap)return report["bootstrap"]["status"].asString()=="complete"?0:2;
        return fit.converged?0:2;
    }catch(const std::exception& e){
        std::cerr<<"phase inverse: "<<e.what()<<'\n';return 1;
    }
}
