#pragma once
#include <eoncardio0d/experimental/hybrid_feedback.hpp>
#include <eonopt/core.hpp>

namespace eon::cardio::experimental {
// Each evaluation starts from an independently initialized accepted state.
// Parameters are explicitly bound to one controller field, never to an
// arbitrary unchecked JSON path. This is black-box finite-difference
// sensitivity, not a smoothness guarantee across valve/contact events.
enum class FeedbackParameter {gain,setpoint,filter_tau,tau,delay};
struct FeedbackParameterSpec {
    std::string binding;
    FeedbackParameter field;
    double lower,upper;
    eonopt::Scale scale=eonopt::Scale::linear;
};
struct FeedbackObservation {std::string channel;double time_s;};
struct FeedbackStudy {
    Config config;
    std::vector<HybridFeedbackBinding> bindings;
    HybridFeedbackControls controls;
    std::vector<FeedbackParameterSpec> parameters;
    std::vector<FeedbackObservation> observations;
};
inline std::string parameter_field(FeedbackParameter f){
    switch(f){
    case FeedbackParameter::gain:return "gain";
    case FeedbackParameter::setpoint:return "setpoint";
    case FeedbackParameter::filter_tau:return "filter_tau";
    case FeedbackParameter::tau:return "tau";
    case FeedbackParameter::delay:return "delay";
    }
    throw std::invalid_argument("Unknown feedback parameter");
}
class FeedbackSensitivityModel {
    FeedbackStudy study_;
    eonopt::ParameterSpace space_;
    std::vector<std::size_t> bindings_;
    static eonopt::ParameterSpace parameter_space(const FeedbackStudy& s){
        if(s.parameters.empty()||s.parameters.size()>32||s.observations.empty()||s.observations.size()>4096)
            throw std::invalid_argument("Invalid sensitivity dimension");
        std::vector<eonopt::Parameter> params;std::set<std::string> names;
        for(const auto& p:s.parameters){
            const auto name=p.binding+"."+parameter_field(p.field);
            if(!names.insert(name).second||!implicit_detail::finite({p.lower,p.upper})||
               !(p.lower<p.upper)||
               ((p.field==FeedbackParameter::tau||p.field==FeedbackParameter::filter_tau)&&p.lower<=0)||
               (p.field==FeedbackParameter::delay&&p.lower<0))
                throw std::invalid_argument("Invalid or duplicate sensitivity parameter");
            params.push_back({name,p.lower,p.upper,p.scale});
        }
        return eonopt::ParameterSpace(std::move(params));
    }
    static double output(const HybridFeedbackNetwork& n,const std::string& key){
        if(key=="HR_signal")return n.heart_rate();
        if(key=="cardiac_phase")return n.cardiac_phase();
        if(key=="inventory_ml")return n.inventory_ml();
        if(key=="external_net_ml")return n.external_ml();
        for(const auto& b:n.channels()){
            const auto p="feedback_"+b.name+"_";
            if(key==p+"command")return b.command;
            if(key==p+"applied")return b.applied;
            if(key==p+"filtered")return b.filtered;
            if(key==p+"observed")return b.observed;
        }
        if(key.rfind("I_",0)==0){
            for(std::size_t i=0;i<n.config().branches.size();++i)
                if(key=="I_"+canonical_branch(n.config().branches[i].name))return n.transport_ml()[i];
        }
        return n.state().value.x.at(n.dof(key));
    }
public:
    explicit FeedbackSensitivityModel(FeedbackStudy s):study_(std::move(s)),space_(parameter_space(study_)){
        for(const auto& p:study_.parameters){
            const auto i=std::find_if(study_.bindings.begin(),study_.bindings.end(),[&](const HybridFeedbackBinding& b){return b.name==p.binding;});
            if(i==study_.bindings.end())throw std::invalid_argument("Unknown parameter binding: "+p.binding);
            bindings_.push_back(static_cast<std::size_t>(i-study_.bindings.begin()));
        }
        double previous=0.;
        for(const auto& o:study_.observations){
            if(o.channel.empty()||!std::isfinite(o.time_s)||o.time_s<previous||o.time_s>120.)
                throw std::invalid_argument("Observations must have ordered physical times");
            previous=o.time_s;
        }
    }
    const eonopt::ParameterSpace& space()const{return space_;}
    eonopt::Vector evaluate(const eonopt::Vector& physical)const{
        (void)space_.normalize(physical); // validate finite bounds, dimensions
        auto b=study_.bindings;
        for(std::size_t i=0;i<physical.size();++i){
            auto& x=b[bindings_[i]];const auto v=physical[i];
            switch(study_.parameters[i].field){
            case FeedbackParameter::gain:x.gain=v;break;
            case FeedbackParameter::setpoint:x.setpoint=v;break;
            case FeedbackParameter::filter_tau:x.filter_tau=v;break;
            case FeedbackParameter::tau:x.tau=v;break;
            case FeedbackParameter::delay:x.delay=v;break;
            }
        }
        auto net=HybridFeedbackNetwork::with_effectors(study_.config,b,study_.controls);
        eonopt::Vector y;y.reserve(study_.observations.size());
        for(const auto& o:study_.observations){
            if(o.time_s>net.time_s())net.advance(o.time_s);
            const double v=output(net,o.channel);
            if(!std::isfinite(v)||net.stats().mass_error>1e-7)throw SolveFailure("Sensitivity trial failed");
            y.push_back(v);
        }
        return y;
    }
};
}
