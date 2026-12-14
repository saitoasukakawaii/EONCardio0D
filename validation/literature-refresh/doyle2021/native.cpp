// Standalone experimental phase-switched volume solver; not production Network.
#include <algorithm>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <numeric>
#include <stdexcept>
#include <string>
#include <vector>
using V=std::vector<double>;
struct Model {
    bool biv,fail;
    double T;
    V c,b;
    double rc,rv,rpa;
    explicit Model(const std::string& s):biv(s=="biv"),fail(s=="failing"),T((fail?.78:1.)/60.),rc(fail?21.7:15.5),rv(fail?1.4:1.),rpa(fail?1.5:.6) {
        if(!biv&&!fail&&s!="healthy") throw std::invalid_argument("unknown case");
        c=biv?V{.02,.04,.0018,.025,.024}:V{fail?.028:.02,.0018,.025,fail?.00768:.024};
        b=biv?V{0.,0.,2.1,1.5,.507}:V{0.,2.1,1.5,.507};
    }
    V pressure(const V& x,bool s) const {
        V p=x;
        for(std::size_t i=0;i<x.size();++i) p[i]=(x[i]-b[i])/c[i];
        if(s) {p[0]=(x[0]+.5)/(fail?.007:.005); if(biv)p[1]=(x[1]+.1)/.0075;}
        return p;
    }
    V observe(const V& x,bool s) const {
        auto p=pressure(x,s); std::size_t a=biv?2:1,v=a+1,u=a+2;
        const double qa=s?p[0]-p[a]:0.,qc=(p[a]-p[v])/rc;
        const double qv=biv?(s?0.:(p[v]-p[1])/rv):(p[v]-p[u])/(rv+rpa);
        const double qpa=biv?(s?(p[1]-p[u])/rpa:0.):qv;
        const double qpv=s?0.:(p[u]-p[0])/1.2;
        return {s?p[0]:p[a],biv?(s?p[1]:p[u]):p[v]-rv*qv,p[u],qa,qc,qv,qpa,qpv};
    }
    V rhs(const V& x,bool s) const {
        const auto o=observe(x,s); const double qa=o[3],qc=o[4],qv=o[5],qpa=o[6],qpv=o[7];
        return biv?V{qpv-qa,qv-qpa,qa-qc,qc-qv,qpa-qpv}:V{qpv-qa,qa-qc,qc-qv,qpa-qpv};
    }
    V step(const V& x,bool s,double h) const {
        const auto add=[](V a,const V& k,double dt){for(std::size_t i=0;i<a.size();++i)a[i]+=dt*k[i];return a;};
        auto k1=rhs(x,s),k2=rhs(add(x,k1,h/2),s),k3=rhs(add(x,k2,h/2),s),k4=rhs(add(x,k3,h),s);V y=x;
        for(std::size_t i=0;i<y.size();++i)y[i]+=h*(k1[i]+2*k2[i]+2*k3[i]+k4[i])/6;
        return y;
    }
};
int main(int argc,char**argv){
    if(argc!=3)throw std::invalid_argument("native case steps-per-phase");
    Model m(argv[1]); const int n=std::stoi(argv[2]); if(n<1000||n%1000)throw std::invalid_argument("steps must be multiple of 1000");
    V x=m.biv?V{.05,.05,2.23,1.9,.77}:V{.05,2.23,1.9,.82};
    std::cout<<std::setprecision(17)<<"phase,systole,"<<(m.biv?"LV,RV,a,v,p,":"LV,a,v,p,")<<"PA,Ppa,Pp,Qa,Qc,Qv,Qpa,Qpv\n";
    for(int beat=0;beat<=100;++beat)for(bool s:{false,true}){
        double duration=s?.3:.7,h=duration*m.T/n;
        for(int j=0;j<=n;++j){
            if(beat==100&&j%(n/1000)==0){std::cout<<(s?.7:0.)+duration*j/n<<','<<int(s);for(double z:x)std::cout<<','<<z;for(double z:m.observe(x,s))std::cout<<','<<z;std::cout<<'\n';}
            if(j<n)x=m.step(x,s,h);
            for(double z:x)if(!std::isfinite(z)||z<0)throw std::runtime_error("invalid volume");
        }
    }
}
