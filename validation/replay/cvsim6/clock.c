// Record the native IPFM clock independently of pressure or flow data.
#include "sim/simulator.h"

int main(void) {
    Hemo hemo = {0};
    Cardiac cardiac = {0};
    Reflex reflex = {0};
    Micro_r micro = {0};
    System_parameters system = {0};
    Timing timing = {0};
    Parameter_vector params = {0};
    Data_vector state = {0};
    Reflex_vector control = {0};
    initial_ptr(&hemo,&cardiac,&micro,&system,&reflex,&timing);
    mapping_ptr(&hemo,&cardiac,&micro,&system,&reflex,&timing,&params);
    estimate_ptr(&state,&params,&control);
    const double T = 60./params.vec[90];
    const int n = 80000;
    const double dt = T/n;
    puts("beat,elapsed_s,clock_s,offset_ms");
    for (int beat=1; beat<=24; ++beat) {
        for (int i=0; i<n; ++i) {
            state.time[1]=sanode(&state,&control,&params,dt);
            state.time[0]+=dt;
        }
        const double phase = state.time[1];
        printf("%d,%.15g,%.15g,%.15g\n",beat,beat*T,phase,1000*remainder(phase,T));
    }
    return ferror(stdout) ? 1 : 0;
}
