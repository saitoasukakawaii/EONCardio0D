#include <eoncardio0d/experimental/valve_events.hpp>
#include <cmath>
#include <iostream>
#include <stdexcept>
using namespace eon::cardio::experimental;
void near(double v,double expected,double tol){
    if(!std::isfinite(v)||std::abs(v-expected)>tol){
        std::cerr<<v<<" vs "<<expected<<" tolerance "<<tol<<'\n';
        throw std::runtime_error("Contact analytic comparison failed");
    }
}
void check(bool ok){if(!ok)throw std::runtime_error("Contact assertion");}
void analytic(bool mirror){
    const double sign=mirror?-1.:1.;
    ContactModel model{0,1,[sign](double t,double,double){
        return sign*(t<=1.5?1.:2*(2-t));
    },[](double t,double,double){return 1-2*t;}};
    EventOptions o;o.max_step_s=.025;
    auto initial=initial_contact(model,0,.5,0,o);
    const auto run=advance_contact(model,initial,2.5,o);
    check(run.events.size()==2);
    check(run.events[0].kind==(mirror?ValveEventKind::lower_impact:ValveEventKind::upper_impact));
    check(run.events[1].kind==(mirror?ValveEventKind::lower_release:ValveEventKind::upper_release));
    near(run.events[0].time_s,1,2e-9);near(run.events[0].omega_before,sign,2e-9);
    near(run.events[0].omega_after,0,0);near(run.events[1].time_s,2,2e-9);
    for(const auto& e:run.events){
        check(e.bracket_left_s<=e.time_s&&e.time_s<=e.bracket_right_s);
        check(e.bracket_right_s-e.bracket_left_s<=o.root_tolerance_s);
    }
    near(run.state.angle,mirror?1./24:1-1./24,2e-9);
    near(run.state.omega,-sign*.25,2e-9);
    near(run.state.forward_ml,.25,2e-9);near(run.state.reverse_ml,4,2e-9);
    near(run.state.net_ml(),-3.75,2e-9);
    near(initial.angle,.5,0);near(initial.time_s,0,0);
}
void contact_initial(){
    ContactModel model{0,1,[](double,double,double){return -1.;},[](double,double,double){return -4.;}};
    auto initial=initial_contact(model,0,0,0);
    check(initial.mode==ContactMode::lower);
    auto x=advance_contact(model,initial,.1);
    check(x.events.empty());near(x.state.angle,0,0);near(x.state.reverse_ml,.4,1e-12);
    bool rejected=false;
    try{(void)initial_contact(model,0,0,-1);}catch(const std::invalid_argument&){rejected=true;}
    check(rejected);
}
int main(){analytic(false);analytic(true);contact_initial();std::cout<<"Analytic impact/release, signed transport and initial-contact tests passed\n";}
