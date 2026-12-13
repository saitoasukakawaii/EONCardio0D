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
    std::cout<<"Session partial-failure isolation and invalid-time recovery passed\n";
}
