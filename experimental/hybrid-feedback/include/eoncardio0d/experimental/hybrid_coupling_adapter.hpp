#pragma once
#include <eoncardio0d/experimental/hybrid_feedback.hpp>
#include <eoncardiocoupling/coupling.hpp>

namespace eon::cardio::experimental {
// Optional bridge to the independent coupling repository. No copy of its
// interface Newton algorithm and no dependency in the standalone 0D kernel.
class HybridCouplingAdapter final : public coupling::Model {
    std::unique_ptr<HybridFeedbackNetwork> network_;
    std::vector<std::string> ports_;
    coupling::Matrix trial_jacobian_;
    HybridCouplingAdapter(std::unique_ptr<HybridFeedbackNetwork> n,std::vector<std::string> ports)
        :network_(std::move(n)),ports_(std::move(ports)){}
public:
    HybridCouplingAdapter(Config cfg,std::vector<std::string> ports,
            std::vector<HybridResistanceBinding> bindings={},HybridFeedbackControls ctl={})
        :network_(std::make_unique<HybridFeedbackNetwork>(std::move(cfg),std::move(bindings),ctl)),ports_(std::move(ports)){
        static_assert(HybridFeedbackNetwork::pressure_pa_per_mmhg()==coupling::pa_per_mmhg,"SI convention mismatch");
        std::set<std::string> seen;
        if(ports_.empty())throw std::invalid_argument("No coupling ports");
        for(const auto& p:ports_){
            const auto& nodes=network_->config().nodes;
            if(!seen.insert(p).second||std::none_of(nodes.begin(),nodes.end(),[&](const Node& n){
                return n.name==p&&n.activation==Activation::pressure;}))
                throw std::invalid_argument("Invalid coupling port: "+p);
        }
    }
    std::size_t port_count()const noexcept override{return ports_.size();}
    std::unique_ptr<coupling::Model> clone()const override{
        return std::unique_ptr<coupling::Model>(new HybridCouplingAdapter(network_->clone(),ports_));
    }
    coupling::Vector advance(double t,double h,const coupling::Vector& p)override{
        trial_jacobian_.clear();
        try{return network_->advance_ports(t,h,ports_,p,&trial_jacobian_);}
        catch(const SolveFailure& e){throw coupling::TrialFailure(e.what());}
    }
    coupling::Matrix trial_volume_jacobian()const override{return trial_jacobian_;}
    const HybridFeedbackNetwork& network()const{return *network_;}
    double storage_change_m3()const{return (network_->inventory_ml()-network_->initial_inventory_ml())*coupling::m3_per_ml;}
};
}
