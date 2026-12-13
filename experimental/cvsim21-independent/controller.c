// Independent bridge to the unchanged public CVSim-21 queue_ptr.
// No production C++ headers and no native feedback or clock samples.
#include "sim/simulator.h"
#include <string.h>
static Parameter_vector parameters;
static Data_vector pressure;
static Reflex_vector reflex;
static Impulse_vector impulse;
int init_controller(const double *p){
    memset(&pressure,0,sizeof pressure);
    memset(&reflex,0,sizeof reflex);
    memset(&impulse,0,sizeof impulse);
    for(int i=0;i<N_PARAMETER;++i){
        if(!isfinite(p[i]))return 1;
        parameters.vec[i]=p[i];
    }
    queue_reset();
    makeImp(&impulse,&parameters);
    for(int i=0;i<4;++i)reflex.volume[i]=parameters.vec[77+i];
    return 0;
}
int update_controller(double t,double dt,const double *x,double *out){
    pressure.time[0]=t;
    pressure.x[0]=x[0];pressure.x[15]=x[1];pressure.x[24]=x[2];pressure.tilt[0]=x[3];
    pressure.x[3]=x[4];pressure.x[8]=x[5];pressure.x[10]=x[6];pressure.x[12]=x[7];
    pressure.x[21]=0;pressure.x[22]=0;
    queue_ptr(&pressure,&impulse,&reflex,&parameters,dt,1,1);
    out[0]=reflex.hr[0];out[1]=reflex.compliance[0];out[2]=reflex.compliance[1];
    for(int i=0;i<4;++i){
        out[3+i]=reflex.resistance[i];out[7+i]=reflex.volume[i];
    }
    out[11]=pressure.x[3];out[12]=pressure.x[8];out[13]=pressure.x[10];out[14]=pressure.x[12];
    for(int i=0;i<15;++i)if(!isfinite(out[i]))return 2;
    return 0;
}
