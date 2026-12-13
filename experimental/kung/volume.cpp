// Independent stressed-volume, incidence-based reconstruction of the
// released Kung et al. Fontan exercise model. Original package DOI
// 10.17632/r654xpb8n2.1 (CC BY 4.0); publication DOI 10.1115/1.4027271.
// Uses author-generated parameters, no patient-specific refit.
#include <algorithm>
#include <array>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <map>
#include <stdexcept>
#include <string>
#include <vector>
using State=std::array<double,21>;
struct Link{int a,b,qi;double r,l,k;bool diode;};
struct Model{
    std::map<std::string,double> params;
    std::array<double,21> C{};
    std::array<int,21> region{};
    std::vector<Link> links;
    double fc,fr,pi,tsvs,tsas,t1,Emax,Eoff,Vsv0,P0ith,Apith,P0iab,Apiab,Trr,CCsa,csa,dsa,Vsa0,Rmyo,Lav,Kav,Kao,Rsvc,Rthivc;
    std::array<double,2> Rp,Rd;
    double get(const std::string& n)const{return params.at(n);}
    explicit Model(const std::string& filename){
        std::ifstream f(filename);std::string name;double value;
        while(f>>name>>value){if(!std::isfinite(value)||!params.emplace(name,value).second)throw std::runtime_error("invalid parameter");}
        if(!f.eof())throw std::runtime_error("parameter parse");
        fc=get("fc");fr=get("fr");pi=get("pi");tsvs=get("Tsvs");tsas=get("Tsas");t1=get("T1");Emax=get("a");Eoff=get("Eoffset");
        Vsv0=get("Vsv0");P0ith=get("P0ith");Apith=get("Apith");P0iab=get("P0iab");Apiab=get("Apiab");
        Trr=get("Trr");CCsa=get("CCsa");csa=get("csa");dsa=get("dsa");Vsa0=get("Vsa0");Rmyo=get("Rmyo");Lav=get("Lav");Kav=get("Kav");Kao=get("Kao");
        Rsvc=get("Rsvc");Rthivc=get("R0thivc");Rp={get("Rp1"),get("Rp2")};Rd={get("Rd1"),get("Rd2")};
        auto storage=[&](int i,const std::string& key,int reg){C[i-1]=get(key);region[i-1]=reg;};
        storage(1,"Csvc",1);storage(2,"Cub",0);storage(4,"Cao",1);storage(6,"Cthao",1);storage(8,"Cabao",2);
        storage(10,"Clega",0);storage(11,"Clegv",0);storage(12,"Cabivc",2);storage(13,"Cthivc",1);
        storage(17,"Cl",2);storage(18,"Ck",2);storage(19,"Ci",2);storage(20,"Ca1",1);storage(21,"Ca2",1);
        auto R=[&](int a,int b,const std::string& key,bool diode=false){links.push_back({a-1,b-1,-1,get(key),0,0,diode});};
        auto RL=[&](int a,int b,int q,const std::string& r,const std::string& l){links.push_back({a-1,b-1,q-1,get(r),get(l),0,false});};
        RL(4,2,3,"Ruba","Luba");R(2,1,"Rubv");RL(4,6,5,"Rthao","Lthao");RL(6,8,7,"Rabao","Labao");
        R(6,17,"Rla");R(6,18,"Rka");R(8,19,"Ria");RL(8,10,9,"Rlega","Llega");R(10,11,"Rlegc");R(11,12,"Rlegv",true);
        R(12,13,"R0abivc");R(18,13,"Rkv");R(17,13,"Rlv");R(19,17,"Riv");
        links.push_back({19,13,-1,Rd[0],0,0,false});links.push_back({20,13,-1,Rd[1],0,0,false});
    }
    std::array<double,3> outside(double t)const{
        const double tr=60/fr,tm=std::fmod(t,tr),ts=Trr*tr;
        const double a=tm<ts?.5*(1-std::cos(2*pi*tm/ts)):0;
        return {0,P0ith+Apith*a,P0iab+Apiab*a};
    }
    double elastance(double t)const{
        // Source stores Fourier coefficients in single-precision complex
        // literals. Preserve those values, including released signs, not
        // rounded values in the article's table.
        constexpr std::array<float,20> re={.223791662f,.041053540f,-.231401116f,.017514609f,.013159473f,-.047293329f,-.001339371f,-.000039917f,-.012594069f,-.001121362f,.001600754f,-.002965519f,.000445087f,.000958265f,.000004164f,.000041503f,-.000014608f,-.000094191f,-.000035561f,-.000039917f};
        constexpr std::array<float,20> im={0,-.409484599f,-.026813529f,.085190160f,-.050109864f,.000210483f,.022154522f,-.005933291f,.002455735f,.009165310f,.000559328f,.001610140f,.003430950f,.000409491f,.000557564f,.000217449f,.000330808f,.000170295f,.000198275f,.000147014f};
        const double tm=std::fmod(t,60/fc);double sum=0;
        if(tm/tsvs<=3.33333)for(std::size_t k=0;k<re.size();++k){
            const double a=2*pi*static_cast<double>(k)*tm*.3/tsvs;
            sum+=static_cast<double>(re[k])*std::cos(a)-static_cast<double>(im[k])*std::sin(a);}
        return Emax*sum+Eoff;
    }
    State to_volume(State x,double t)const{
        const auto ext=outside(t);
        for(std::size_t i=0;i<x.size();++i)if(C[i]>0)x[i]=C[i]*(x[i]-ext[static_cast<std::size_t>(region[i])]);
        return x;
    }
    double inventory(const State& x)const{
        double s=x[13]+x[15];for(std::size_t i=0;i<x.size();++i)if(C[i]>0)s+=x[i];return s;
    }
    struct Eval{State d{},physical{};std::array<double,11> extra{};};
    Eval evaluate(const State& x,double t)const{
        Eval out;auto& d=out.d;auto p=x;
        const auto ext=outside(t);
        for(std::size_t i=0;i<x.size();++i)if(C[i]>0)p[i]=x[i]/C[i]+ext[static_cast<std::size_t>(region[i])];
        const double Tc=60/fc,tm=std::fmod(t,Tc),Tsad=Tc-tsas;
        double Aa=0;
        if(tm<=t1)Aa=.5*(1-std::cos(2*pi*(tm-t1+tsas)/tsas));
        else if(t1+Tsad<=tm&&tm<=Tc)Aa=.5*(1-std::cos(2*pi*(tm-t1-Tsad)/tsas));
        const double elas=elastance(t);
        p[13]=Aa*(x[13]-Vsa0)/CCsa+csa*std::expm1(dsa*(x[13]-Vsa0))+ext[1];
        p[15]=elas*(x[15]-Vsv0)+ext[1];
        const auto transfer=[&](int a,int b,double q){d[static_cast<std::size_t>(a)]-=q;d[static_cast<std::size_t>(b)]+=q;};
        for(const auto& z:links){
            const auto a=static_cast<std::size_t>(z.a),b=static_cast<std::size_t>(z.b);const double dp=p[a]-p[b];
            double q=dp/z.r;
            if(z.qi>=0){const auto k=static_cast<std::size_t>(z.qi);q=x[k];d[k]=(dp-z.r*q)/z.l;}
            else if(z.diode)q=std::max(0.,q);
            transfer(z.a,z.b,q);
        }
        // Eliminate zero-storage Fontan junction using its scalar continuity.
        const double pb=(p[0]/Rsvc+p[12]/Rthivc+p[19]/Rp[0]+p[20]/Rp[1])/(1/Rsvc+1/Rthivc+1/Rp[0]+1/Rp[1]);
        const double qsvc=(p[0]-pb)/Rsvc,qivc=(p[12]-pb)/Rthivc,qpl=(pb-p[19])/Rp[0],qpr=(pb-p[20])/Rp[1];
        d[0]-=qsvc;d[12]-=qivc;d[19]+=qpl;d[20]+=qpr;
        const double qao=p[15]>p[3]?(std::sqrt(Rmyo*Rmyo+4*Kao*(p[15]-p[3]))-Rmyo)/(2*Kao):0;
        // Released reference clamps trial AV flow, not the stored RK4 base.
        const double qav=std::max(0.,x[14]);
        d[14]=(p[13]-p[15]-Kav*qav*qav)/Lav;
        if(qav==0&&p[13]<p[15]-Rmyo*qao)d[14]=0;
        transfer(13,15,qav);transfer(15,3,qao);
        out.physical=x;
        for(std::size_t i=0;i<x.size();++i)if(C[i]>0)out.physical[i]=p[i];
        out.physical[14]=qav;
        out.extra={qivc,p[13],p[15]-Rmyo*qao,qsvc,qao,qpl+qpr,(p[16]-p[12])/get("Rlv"),pb,ext[1],(p[11]-p[12])/get("R0abivc"),elas};
        return out;
    }
};
State add(const State& x,const State& k,double a){State y=x;for(std::size_t i=0;i<y.size();++i)y[i]+=a*k[i];return y;}
int main(int argc,char** argv){
    try{
        if(argc!=4)throw std::invalid_argument("usage: kung-volume params.txt initVals.f90 output.csv");
        const Model m(argv[1]);std::ifstream f(argv[2]);State x{};for(double& v:x)if(!(f>>v))throw std::runtime_error("initial state");
        x=m.to_volume(x,0);const double initial=m.inventory(x);
        // Source evaluates 1e-3 / 50 in default REAL then assigns to REAL*8.
        constexpr double h=static_cast<double>(1e-3f/50.f);
        std::ofstream o(argv[3]);if(!o)throw std::runtime_error("output");o<<std::setprecision(17);
        double t=0,drift=0;
        for(unsigned i=1;i<=600000;++i){
            const auto k1=m.evaluate(x,t);
            if(i%50==0){for(double v:k1.physical)o<<v<<',';for(double v:k1.extra)o<<v<<',';o<<t<<','<<m.inventory(x)-initial<<'\n';}
            const auto k2=m.evaluate(add(x,k1.d,h/2),t+h/2);
            const auto k3=m.evaluate(add(x,k2.d,h/2),t+h/2);
            const auto k4=m.evaluate(add(x,k3.d,h),t+h);
            for(std::size_t j=0;j<x.size();++j)x[j]+=h/6*(k1.d[j]+2*k2.d[j]+2*k3.d[j]+k4.d[j]);
            t+=h;drift=std::max(drift,std::abs(m.inventory(x)-initial));
            if(!std::isfinite(drift)||!std::all_of(x.begin(),x.end(),[](double v){return std::isfinite(v);}))throw std::runtime_error("nonfinite state");
        }
        if(drift>1e-7)throw std::runtime_error("stressed volume ledger");
        std::cout<<std::setprecision(17)<<drift<<'\n';
        return 0;
    }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}
