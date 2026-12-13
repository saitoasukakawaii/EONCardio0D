// Reference driver links UNMODIFIED MIT-LCP CVSim-21 C source at the
// pinned commit. No EON dependency and no third-party source vendored.
#include "sim/simulator.h"
#include <string.h>
int main(int argc,char** argv){
    Hemo hemo={0};Cardiac cardiac={0};Micro_r micro={0};
    System_parameters sys={0};Reflex r={0};Timing timing={0};
    Parameter_vector p={0};Data_vector d={0};Reflex_vector c={0};Impulse_vector imp={0};
    initial_ptr(&hemo,&cardiac,&micro,&sys,&r,&timing);
    mapping_ptr(&hemo,&cardiac,&micro,&sys,&r,&timing,&p);
    if(argc==2&&!strcmp(argv[1],"parameters")){
        for(int i=0;i<N_PARAMETER;++i)printf("%d %.17g\n",i,p.vec[i]);
        return 0;
    }
    if(argc!=1)return 2;
    queue_reset();makeImp(&imp,&p);
    for(int i=0;i<4;++i)c.volume[i]=p.vec[77+i];
    puts("time_s,hr,sense,C_RV,C_LV,R0,R1,R2,R3,V00,V01,V02,V03,P0,P1,P2,P3");
    double t,dt,ab,ra,th,tilt,v0,v1,v2,v3,e2,e3;
    int ar,cp,k;
    while((k=scanf("%lf %lf %lf %lf %lf %lf %lf %lf %lf %lf %lf %lf %d %d",
          &t,&dt,&ab,&ra,&th,&tilt,&v0,&v1,&v2,&v3,&e2,&e3,&ar,&cp))==14){
        d.time[0]=t;d.x[0]=ab;d.x[15]=ra;d.x[24]=th;d.tilt[0]=tilt;
        d.x[3]=v0;d.x[8]=v1;d.x[10]=v2;d.x[12]=v3;d.x[21]=e2;d.x[22]=e3;
        queue_ptr(&d,&imp,&c,&p,dt,ar,cp);
        printf("%.17g,%.17g,%.17g,%.17g,%.17g",t,c.hr[0],d.x[23],c.compliance[0],c.compliance[1]);
        for(int i=0;i<4;++i)printf(",%.17g",c.resistance[i]);
        for(int i=0;i<4;++i)printf(",%.17g",c.volume[i]);
        printf(",%.17g,%.17g,%.17g,%.17g\n",d.x[3],d.x[8],d.x[10],d.x[12]);
    }
    return k==EOF&&!ferror(stdout)?0:3;
}
