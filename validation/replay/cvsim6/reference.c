// Link against an unmodified MIT-LCP CVSim-6 checkout. No EON dependencies.
#include "sim/simulator.h"
#include <string.h>
enum { SAMPLES = 20000, SUB = 4, BEATS = 24 };

int main(int argc, char **argv) {
    if (argc != 3 || (strcmp(argv[1], "paced") && strcmp(argv[1], "native")))
        return 2;
    FILE *inputs = fopen(argv[2], "w");
    if (!inputs) return 3;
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
    // queue_ptr with AB and CP disabled uses the six-compartment resistance.
    // The estimator instead leaves the upper body resistance in this slot.
    control.resistance[0] = params.vec[156];
    elastance_ptr(&state,&control,&params);
    eqns_ptr(&state,&params,&control);
    fprintf(inputs,"name,value\n");
    for (int i=0; i<6; ++i) fprintf(inputs,"V%d,%.17g\n",i,state.v[i]);
    for (int i=0; i<6; ++i) fprintf(inputs,"P%d,%.17g\n",i,state.x[i]);
    int indices[] = {31,45,46,47,48,51,52,53,65,66,67,70,75,90,118,120,153,154,
                     155,156,157,162,163,164,165,166,167};
    for (size_t i=0; i<sizeof(indices)/sizeof(*indices); ++i)
        fprintf(inputs,"p%d,%.17g\n",indices[i],params.vec[indices[i]]);
    if (fclose(inputs)) return 4;
    const Data_vector initial = state;
    const Reflex_vector fixed = control;
    const double dt=60./params.vec[90]/SAMPLES/SUB;
    puts("phase_s,P_LV,P_SA,P_SV,P_RV,P_PA,P_PV,V_LV,V_SA,V_SV,V_RV,V_PA,V_PV,Q_AV,Q_SYS,Q_TV,Q_PUL,Q_LUNG,Q_MV");
    for (int beat=1; beat<=BEATS; ++beat) {
        if (!strcmp(argv[1],"paced")) {
            // Reset the *clock* alone to an exact integer beat. Keep all six
            // pressures, including the preceding end-of-beat numerical error.
            control = fixed;
            memcpy(state.time, initial.time, sizeof(initial.time));
            memcpy(state.time_new, initial.time_new, sizeof(initial.time_new));
            state.time[0]=(beat-1)*SAMPLES*SUB*dt;
            elastance_ptr(&state,&control,&params);
            eqns_ptr(&state,&params,&control);
        }
        for (int j=1; j<=SAMPLES; ++j) {
            for (int k=0; k<SUB; ++k) rk4_ptr(&state,&control,&params,dt);
            if (beat!=BEATS) continue;
            printf("%.17g",j*SUB*dt);
            for (int i=0;i<6;++i) printf(",%.15g",state.x[i]);
            for (int i=0;i<6;++i) printf(",%.15g",state.v[i]);
            for (int i=0;i<6;++i) printf(",%.15g",state.q[i]);
            putchar('\n');
        }
    }
    return ferror(stdout) ? 5 : 0;
}
