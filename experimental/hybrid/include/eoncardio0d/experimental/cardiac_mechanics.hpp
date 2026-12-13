#pragma once
#include <eoncardio0d/experimental/config_adapter.hpp>
#include <array>
#include <set>

namespace eon::cardio::experimental {

// Replace only the base constitutive row of a coupled Mynard chamber. The
// storage equation, incidence and external-volume ledger are kept intact.
inline Node mechanical_base_node(Node n) {
    if(n.activation==Activation::mynard) {
        if(n.s!=0||n.slope!=0||n.beta!=0||n.pactive!=0||n.pext!=0||n.qsource!=0)
            throw std::invalid_argument("Conflicting Mynard chamber law: "+n.name);
        n.activation=Activation::two_hill;n.ks=n.kappa=n.mu_av=0;
    }
    return n;
}

class CardiacMechanics {
    struct DiaphragmLink {
        Diaphragm d; std::size_t pa,pv,va,vv,x,w;
        TimeFunction ea,ev;
    };
    struct Chamber {
        Node n;
        std::size_t p=0,v=0;
        TimeFunction E;
        // signed incidence: positive means outflow from this chamber
        std::vector<std::pair<std::size_t,double>> out;
    };
    struct Heart {
        MynardHeart h;std::array<Chamber,4> c;std::size_t ppc=0;
    };
    struct BedLink {Bed b;std::size_t a,bp,q;};
    std::vector<DiaphragmLink> kg_;
    std::vector<Heart> hearts_;
    std::vector<BedLink> beds_;
    static double ef(const Node& n,const TimeFunction& f,double t) {
        return n.ep+n.ea*f(t);
    }
    static double outflow(const Chamber& c,const Vector& x) {
        double q=0;for(const auto& b:c.out)q+=b.second*x[b.first];return q;
    }
    static double ppc(const Heart& h,const Vector& x) {
        double v=h.h.vextra;for(const auto& c:h.c)v+=x[c.v];
        const double p=h.h.kpc==0?0:h.h.kpc*std::exp((v-h.h.vpc0)/h.h.phi);
        if(!std::isfinite(p))throw SolveFailure("Pericardial pressure overflow");
        return p;
    }
    struct HeartTerms {double sep,nat,term,stressed,own_out,mu;};
    static HeartTerms terms(const Heart& h,std::size_t i,double t,const Vector& x) {
        const auto& c=h.c[i];const auto& other=h.c[i^1];const auto& vent=h.c[i|2];
        const double e=ef(c.n,c.E,t),e_other=ef(other.n,other.E,t);
        const double sep=c.n.kappa*e+other.n.kappa*e_other;
        if(!(sep>0&&std::isfinite(sep)&&e>0))throw SolveFailure("Nonpositive septal elastance");
        const double mu=c.n.mu_av/1333.22;
        const double nat=e*sep/(e+sep)-mu*outflow(vent,x);
        const double stressed=x[c.v]-c.n.v0,q=outflow(c,x);
        return {sep,nat,stressed*(1-c.n.ks*q)+x[other.p]/sep,stressed,q,mu};
    }
public:
    using Append=std::function<std::size_t(const std::string&,bool,double)>;
    CardiacMechanics(const Config& cfg,const ResidualNetwork& net,const Append& append) {
        std::set<std::string> paired,heart_names,kg_names,represented;
        const auto node=[&](const std::string& name)->const Node&{
            for(const auto& n:cfg.nodes)if(n.name==name)return n;
            throw std::invalid_argument("Unknown cardiac node: "+name);
        };
        for(const auto& d:cfg.diaphragms){
            const auto& a=node(d.atrium);const auto& b=node(d.ventricle);
            if(!implicit_detail::finite({d.mass,d.area,d.ke,d.kf,d.ksta,d.kstv})||
               d.mass<=0||d.area<=0||d.ke<0||d.kf<0||d.ksta<0||d.kstv<0||
               d.name.empty()||!kg_names.insert(d.name).second||
               !paired.insert(a.name).second||!paired.insert(b.name).second)
                throw std::invalid_argument("Invalid or overlapping KG diaphragm");
            for(const auto* n:{&a,&b})
                if(n->activation==Activation::pressure||n->activation==Activation::junction||
                   n->activation==Activation::mynard||n->beta!=0||n->s!=0||n->slope!=0)
                    throw std::invalid_argument("KG requires non-Mynard linear elastic storage");
            TimeFunction ea=activation_function(a,cfg.hr),ev=activation_function(b,cfg.hr);
            kg_.push_back({d,net.dof("P_"+a.name),net.dof("P_"+b.name),
                net.dof("V_"+a.name),net.dof("V_"+b.name),
                append("KG_m_"+d.name,true,1.),append("KG_m_s_"+d.name,true,1.),
                [a,ea](double t){return ef(a,ea,t);},[b,ev](double t){return ef(b,ev,t);}});
        }
        for(const auto& h:cfg.hearts){
            if(!implicit_detail::finite({h.kpc,h.vpc0,h.phi,h.vextra})||
               h.kpc<0||h.vpc0<=0||h.phi<=0||h.vextra<0||h.name.empty()||
               !heart_names.insert(h.name).second)
                throw std::invalid_argument("Invalid pericardial parameters");
            Heart g;g.h=h;const std::array<std::string,4> order{h.la,h.ra,h.lv,h.rv};
            for(std::size_t i=0;i<4;++i){
                const auto& n=node(order[i]);
                if(!paired.insert(n.name).second||n.activation!=Activation::mynard||
                   !implicit_detail::finite({n.ks,n.kappa,n.mu_av})||
                   n.ks<0||n.kappa<0||n.mu_av<0||(i>=2&&n.mu_av!=0))
                    throw std::invalid_argument("Invalid or overlapping Mynard chamber: "+n.name);
                represented.insert(n.name);
                auto& c=g.c[i];c.n=n;c.p=net.dof("P_"+n.name);c.v=net.dof("V_"+n.name);
                c.E=activation_function(mechanical_base_node(n),cfg.hr);
                for(const auto& b:cfg.branches){
                    const double sign=(b.from==n.name?1.:0.)-(b.to==n.name?1.:0.);
                    if(sign!=0)c.out.push_back({net.dof("Q_"+canonical_branch(b.name)),sign});
                }
            }
            for(std::size_t i:{std::size_t{0},std::size_t{2}})
                if(!(g.c[i].n.kappa*g.c[i].n.ep+g.c[i+1].n.kappa*g.c[i+1].n.ep>0))
                    throw std::invalid_argument("Zero minimum septal elastance");
            g.ppc=append("Ppc_"+h.name,false,100.);
            hearts_.push_back(std::move(g));
        }
        for(const auto& n:cfg.nodes)if(n.activation==Activation::mynard&&!represented.count(n.name))
            throw std::invalid_argument("Mynard chamber without heart: "+n.name);
        for(const auto& e:cfg.branches)if(e.bed){
            const auto& b=*e.bed;
            if(!implicit_detail::finite({b.r0,b.ptm0,b.pzf,b.pext})||b.r0<=0||b.ptm0<=b.pzf)
                throw std::invalid_argument("Invalid pressure-dependent bed: "+e.name);
            beds_.push_back({b,net.dof("P_"+e.from),net.dof("P_"+e.to),
                net.dof("Q_"+canonical_branch(e.name))});
        }
    }
    void initial_guess(Vector& x,double)const{
        for(const auto& h:hearts_)x[h.ppc]=ppc(h,x);
    }
    void residual(double t,const Vector& x,const Vector& d,Vector& f)const {
        // Preserve the published KS pressure-force and sweep sign convention.
        // Its possible nonconjugate work sign is NOT silently corrected.
        for(const auto& g:kg_){
            const double a=1e6*g.d.area,pa=133.322*g.d.area;
            f[g.va]+=a*x[g.w];f[g.vv]-=a*x[g.w];
            f[g.x]=d[g.x]-x[g.w];
            f[g.w]=g.d.mass*d[g.w]-g.d.ksta*g.ea(t)+g.d.kstv*g.ev(t)
                -pa*(x[g.pv]-x[g.pa])+g.d.kf*x[g.w]+g.d.ke*x[g.x];
        }
        for(const auto& h:hearts_){
            f[h.ppc]=x[h.ppc]-ppc(h,x);
            for(std::size_t i=0;i<4;++i){
                const auto z=terms(h,i,t,x);
                f[h.c[i].p]=x[h.c[i].p]-x[h.ppc]-z.nat*z.term;
            }
        }
        for(const auto& z:beds_){
            const double g=std::max(0.,x[z.a]-z.b.pext-z.b.pzf)/(z.b.r0*(z.b.ptm0-z.b.pzf));
            f[z.q]=x[z.q]-g*(x[z.a]-x[z.bp]);
        }
    }
    void jacobian(double t,const Vector& x,Matrix& j,double alpha)const {
        const auto clear=[&](std::size_t row){std::fill(j[row].begin(),j[row].end(),0);};
        for(const auto& g:kg_){
            const double a=1e6*g.d.area,pa=133.322*g.d.area;
            j[g.va][g.w]+=a;j[g.vv][g.w]-=a;
            clear(g.x);clear(g.w);
            j[g.x][g.x]=alpha;j[g.x][g.w]=-1;
            j[g.w][g.w]=g.d.mass*alpha+g.d.kf;j[g.w][g.x]=g.d.ke;
            j[g.w][g.pa]=pa;j[g.w][g.pv]=-pa;
        }
        for(const auto& h:hearts_){
            clear(h.ppc);j[h.ppc][h.ppc]=1;
            const double p=ppc(h,x);
            for(const auto& c:h.c)j[h.ppc][c.v]=-p/h.h.phi;
            for(std::size_t i=0;i<4;++i){
                const auto& c=h.c[i];const auto& other=h.c[i^1];const auto& vent=h.c[i|2];
                const auto z=terms(h,i,t,x);
                clear(c.p);
                j[c.p][c.p]=1;j[c.p][h.ppc]=-1;j[c.p][other.p]=-z.nat/z.sep;
                j[c.p][c.v]=-z.nat*(1-c.n.ks*z.own_out);
                for(const auto& b:c.out)j[c.p][b.first]+=z.nat*z.stressed*c.n.ks*b.second;
                for(const auto& b:vent.out)j[c.p][b.first]+=z.mu*z.term*b.second;
            }
        }
        for(const auto& z:beds_){
            clear(z.q);j[z.q][z.q]=1;
            const double u=x[z.a]-z.b.pext-z.b.pzf;
            if(u>0){
                const double c=1/(z.b.r0*(z.b.ptm0-z.b.pzf));
                j[z.q][z.a]=-c*(u+x[z.a]-x[z.bp]);j[z.q][z.bp]=c*u;
            }
        }
    }
};
} // namespace eon::cardio::experimental
