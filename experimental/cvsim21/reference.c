// Link only to the unmodified pinned MIT-LCP CVSim-21 C backend.
// Fixed step RK4 is a controlled numerical experiment, not the original
// simulator's adaptive rkqc protocol or a reproduction of patient traces.
#include "sim/simulator.h"
#include "sim/equation.h"
#include <string.h>

static void header(void){
    printf("time_s,hr_signal,atrial_s,ventricular_s,PR_s,Ta_s,Tv_s,HR_sum,clock_count,beats,angle_deg,Pth,carotid,loss_ml");
    for(int i=0;i<21;++i)printf(",P%d",i);
    for(int i=0;i<21;++i)printf(",V%d",i);
    for(int i=0;i<24;++i)printf(",Q%d",i);
    for(int i=0;i<4;++i)printf(",R%d",i);
    for(int i=0;i<4;++i)printf(",V0_%d",i);
    printf(",C_RV,C_LV,C_RV_latched,C_LV_latched,source_V12_ml\n");
}
static void row(const Data_vector* d,const Reflex_vector* c,const Parameter_vector* p,int beats){
    printf("%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%d,%d,%.17g,%.17g,%.17g,%.17g",
        d->time[0],c->hr[0],d->time[1],d->time[6],d->time[2],d->time[3],d->time[4],c->hr[1],c->step_cnt,beats,
        d->tilt_angle,d->x[24],d->tilt[0],d->tilt[1]);
    for(int i=0;i<21;++i)printf(",%.17g",d->x[i]);
    // The author output clips leg distending volume for negative transmural
    // pressure even though its differential compliance stays nonzero.
    // Reconstruct signed physical storage separately; retain the literal
    // reported value in a dedicated column (never hide the difference).
    const double leg=c->volume[3]+2*p->vec[72]/M_PI*
        atan(M_PI*p->vec[39]*(d->x[12]-d->x[22])/(2*p->vec[72]));
    for(int i=0;i<21;++i)printf(",%.17g",i==12?leg:d->v[i]);
    for(int i=0;i<24;++i)printf(",%.17g",d->q[i]);
    for(int i=0;i<4;++i)printf(",%.17g",c->resistance[i]);
    for(int i=0;i<4;++i)printf(",%.17g",c->volume[i]);
    printf(",%.17g,%.17g,%.17g,%.17g,%.17g\n",c->compliance[0],c->compliance[1],d->c[4],d->c[5],d->v[12]);
}
int main(int argc,char** argv){
    Hemo hemo={0};Cardiac cardiac={0};Micro_r micro={0};
    System_parameters sys={0};Reflex reflex={0};Timing timing={0};
    Parameter_vector p={0};Data_vector d={0};Reflex_vector c={0};Impulse_vector imp={0};
    initial_ptr(&hemo,&cardiac,&micro,&sys,&reflex,&timing);
    mapping_ptr(&hemo,&cardiac,&micro,&sys,&reflex,&timing,&p);
    if(argc==2&&!strcmp(argv[1],"parameters")){
        for(int i=0;i<N_PARAMETER;++i)printf("%d %.17g\n",i,p.vec[i]);
        return 0;
    }
    if(argc==2&&!strcmp(argv[1],"return-probe")){
        p.vec[91]=60;p.vec[92]=4;p.vec[94]=30;
        puts("time_s,angle_deg,loss_ml,leak_ml_s");
        const double times[]={43.999,44.,44.001,45.,46.,47.,47.999,48.,48.001};
        for(unsigned i=0;i<sizeof(times)/sizeof(times[0]);++i){
            Tilt_vector flux={0};Data_vector q={0};
            q.time[5]=times[i];q.x[24]=p.vec[31];
            tilt(&q,&p,&flux,10.,44.);
            printf("%.17g,%.17g,%.17g,%.17g\n",times[i],q.tilt_angle,q.tilt[1],flux.flow[0]+flux.flow[1]+flux.flow[2]);
        }
        return 0;
    }
    estimate_ptr(&d,&p,&c);elastance_ptr(&d,&p);
    eqns_ptr(&d,&p,&c,0,10.,44.);
    if(argc==2&&!strcmp(argv[1],"initial")){
        for(int i=0;i<21;++i)printf("%.17g %.17g\n",d.x[i],d.v[i]);
        return 0;
    }
    if(argc==2&&!strcmp(argv[1],"clock")){
        puts("time_s,atrial_s,ventricular_s,PR_s,Ta_s,Tv_s,old_atrial_s,pending_ventricular_s,pending_PR,pending_Ta,pending_Tv,HR_sum,count,beats,CR,CL");
        double dt,hr,cr,cl;int k,beats=0;
        while((k=scanf("%lf %lf %lf %lf",&dt,&hr,&cr,&cl))==4){
            c.hr[0]=hr;c.compliance[0]=cr;c.compliance[1]=cl;
            d.time[1]=sanode(&d,&c,&p,dt);d.time[0]+=dt;if(c.step_cnt==1)++beats;
            printf("%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%d,%d,%.17g,%.17g\n",
                d.time[0],d.time[1],d.time[6],d.time[2],d.time[3],d.time[4],d.time_new[0],d.time_new[5],
                d.time_new[2],d.time_new[3],d.time_new[4],c.hr[1],c.step_cnt,beats,d.c[4],d.c[5]);
        }
        return k==EOF?0:3;
    }
    if(argc!=4)return 2;
    const int enabled=!strcmp(argv[1],"tilt-off")||!strcmp(argv[1],"tilt-both");
    const int feedback=!strcmp(argv[1],"both")||!strcmp(argv[1],"tilt-both");
    if(!enabled&&!feedback&&strcmp(argv[1],"off"))return 2;
    const int denom=atoi(argv[2]),seconds=atoi(argv[3]);
    if((denom!=2048&&denom!=4096&&denom!=8192&&denom!=16384&&denom!=32768)||seconds<1||seconds>44)return 2;
    p.vec[91]=60;p.vec[92]=4;p.vec[94]=30;
    queue_reset();makeImp(&imp,&p);
    int beats=0;const double h=1./denom;header();row(&d,&c,&p,beats);
    for(int k=1;k<=seconds*denom;++k){
        // Update derivative after the preceding accepted controller update.
        elastance_ptr(&d,&p);eqns_ptr(&d,&p,&c,enabled,10.,44.);
        rk4_ptr(&d,&c,&p,h,enabled,10.,44.);
        if(c.step_cnt==1)++beats;
        queue_ptr(&d,&imp,&c,&p,h,feedback,feedback);
        elastance_ptr(&d,&p);eqns_ptr(&d,&p,&c,enabled,10.,44.);
        if(k%(denom/128)==0)row(&d,&c,&p,beats);
    }
    return ferror(stdout)?4:0;
}
