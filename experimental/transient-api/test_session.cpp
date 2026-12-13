#include <eoncardio0d/experimental/transient_session.hpp>
#include <iostream>
namespace api=eon::cardio::experimental::transient;
namespace ex=eon::cardio::experimental;
void require(bool b,const char* s){if(!b)throw std::runtime_error(s);}
int main(){
    auto cfg=eon::cardio::parse_yaml("hr: 60\nmodules:\n - {type: Pressure, name: S, P: 10}\n - {type: C, name: A, C: 2, Vinit: 1}\n - {type: R, name: feed, from: S, to: A, R: 3}\n");
    ex::TimeControls c;c.initial_dt=.001;c.max_dt=.001;c.max_attempts=1;
    api::HybridSession session(cfg,c);
    bool rejected=false;
    try{session.advance(0);}catch(const std::invalid_argument&){rejected=true;}
    require(rejected&&!session.faulted()&&session.sample().time_s==0,"Invalid time must not mutate");
    // First subinterval is accepted, then the second exceeds budget.
    // The wrapper must not expose a partly advanced state with stale transport.
    rejected=false;
    try{session.advance(.002);}catch(const ex::SolveFailure&){rejected=true;}
    require(rejected&&session.faulted(),"Partial failure must poison session");
    rejected=false;try{(void)session.sample();}catch(const std::logic_error&){rejected=true;}
    require(rejected,"Faulted sample leaked");
    rejected=false;try{(void)session.statistics();}catch(const std::logic_error&){rejected=true;}
    require(rejected,"Faulted stats leaked");
    rejected=false;try{session.advance(.003);}catch(const std::logic_error&){rejected=true;}
    require(rejected,"Faulted session resumed");
    namespace bf=ex::bound_feedback;
    bf::Controls fc;fc.control_dt=.125;fc.max_dt=.01;
    bf::Binding r{"r","S","feed",bf::Kind::resistance_scale,12,.1,.5,.5,.25,.5,3};
    api::BoundFeedbackSession feedback(cfg,{r},fc);
    const auto& channels=feedback.channels();
    auto get=[&](const char* name){
        const auto it=std::find_if(channels.begin(),channels.end(),[&](const api::Channel& x){return x.name==name;});
        require(it!=channels.end(),"Missing feedback channel");
        return feedback.sample().values.at(static_cast<std::size_t>(it-channels.begin()));
    };
    rejected=false;try{feedback.advance(121);}catch(const std::invalid_argument&){rejected=true;}
    require(rejected&&!feedback.faulted(),"Invalid feedback time mutated session");
    feedback.advance(.4);
    require(std::abs(get("feedback_r_applied")-1)<1e-12,
        "Unexpected held controller response");
    feedback.advance(1.3);
    require(feedback.events().size()==1&&std::abs(feedback.events()[0].time_s-1)<1e-11,
        "Exact phase reset event missing");
    require(feedback.events()[0].kind=="phase_reset","Wrong feedback event kind");
    require(std::abs(get("V_A")-1-get("I_feed"))<1e-7,"Feedback transport mismatch");
    require(feedback.statistics().max_balance_error_ml<1e-7,"Feedback ledger error");
    fc.attempt_budget=1;
    api::BoundFeedbackSession failed(cfg,{r},fc);
    rejected=false;try{failed.advance(.02);}catch(const ex::SolveFailure&){rejected=true;}
    require(rejected&&failed.faulted(),"Feedback partial advance must poison session");
    rejected=false;try{(void)failed.events();}catch(const std::logic_error&){rejected=true;}
    require(rejected,"Faulted feedback event leak");
    rejected=false;try{(void)failed.statistics();}catch(const std::logic_error&){rejected=true;}
    require(rejected,"Faulted feedback stats leak");
    std::cout<<"Session partial-failure isolation, feedback channels and exact beat event passed\\n";
}
