#pragma once
#include <eoncardio0d/experimental/config_adapter.hpp>
#include <set>
#include <array>

namespace eon::cardio::experimental {

// T17–T19, Mynard & Smolich 2015 (DOI 10.1007/s10439-015-1313-8).
// Two storage rows and all incidence/ledger rows remain owned by the base
// network. Only tissue-pressure, transmural law and three flow rows are
// replaced. No separate lagged pressure solve or artificial volume floor.
class CoronaryMechanics {
    struct Layer {
        CoronaryLayer d;
        std::size_t pim,outer,ventp,ventv,pa,pv,va,vv,up,down,qi,qm,qo;
        double v0;
    };
    std::vector<Layer> layers_;
    struct Values {
        double pim,dp_vent,dp_outer,dv_vent,ga,gm,gv,dga,dgma,dgmv,dgv;
    };
    static Values values(const Layer& l,const Vector& x){
        const auto& d=l.d;
        const double va=x[l.va],vv=x[l.vv],sv=x[l.ventv]-l.v0;
        if(!(va>0&&vv>0&&sv>0))throw SolveFailure("Nonpositive coronary effective volume: "+d.name);
        const double a=d.fixed_resistance?1.:va/d.v1,b=d.fixed_resistance?1.:vv/d.v2,m=std::min(a,b);
        const double aw=.75*(m/a)*(m/a),bw=.25*(m/b)*(m/b),w=aw+bw;
        if(!(w>0&&std::isfinite(w)))throw SolveFailure("Invalid coronary conductance");
        const double ga=a*a/d.r1,gm=(m*m/w)/d.rm,gv=b*b/d.r2;
        const double vp=x[l.ventp],outer=x[l.outer],k=d.alpha/sv;
        Values z{(1-d.depth)*outer+(d.depth+k)*vp,d.depth+k,1-d.depth,
            -k*vp/sv,ga,gm,gv,2*ga/va,2*gm*(aw/w)/va,2*gm*(bw/w)/vv,2*gv/vv};
        if(d.fixed_resistance)z.dga=z.dgma=z.dgmv=z.dgv=0;
        if(!implicit_detail::finite({z.pim,z.dp_vent,z.dp_outer,z.dv_vent,z.ga,z.gm,z.gv,
            z.dga,z.dgma,z.dgmv,z.dgv}))throw SolveFailure("Nonfinite coronary law: "+d.name);
        return z;
    }
public:
    using Lookup=std::function<std::size_t(const std::string&)>;
    using Append=std::function<std::size_t(const std::string&)>;
    CoronaryMechanics(const Config& cfg,const Lookup& find,const Append& append){
        std::set<std::string> names,internal,legs;
        const auto node=[&](const std::string& name)->const Node&{
            for(const auto& n:cfg.nodes)if(n.name==name)return n;
            throw std::invalid_argument("Missing coronary node: "+name);
        };
        for(const auto& d:cfg.coronary){
            if(d.drive)throw std::invalid_argument("Single-ventricle coronary drive requires the RK4 network");
            if(d.name.empty()||!names.insert(d.name).second||d.from==d.to||
               (d.wall!="LV"&&d.wall!="RV"&&d.wall!="septum")||
               !implicit_detail::finite({d.depth,d.alpha,d.c1,d.c2,d.v1,d.v2,d.r1,d.rm,d.r2,d.ptm1,d.ptm2})||
               d.depth<0||d.depth>1||d.alpha<0||d.c1<=0||d.c2<=0||d.v1<=0||d.v2<=0||
               d.r1<=0||d.rm<=0||d.r2<=0)
                throw std::invalid_argument("Invalid coronary layer: "+d.name);
            if(!internal.insert(d.name+".a").second||!internal.insert(d.name+".v").second)
                throw std::invalid_argument("Duplicate coronary internal node");
        }
        for(const auto& d:cfg.coronary){
            for(const auto& key:{d.from,d.to}){
                const auto& n=node(key);
                if(internal.count(key)||(n.activation!=Activation::passive&&n.activation!=Activation::pressure))
                    throw std::invalid_argument("Coronary external ports must be vascular or prescribed pressure");
            }
            const auto h=std::find_if(cfg.hearts.begin(),cfg.hearts.end(),[&](const auto& x){return x.name==d.heart;});
            if(h==cfg.hearts.end())throw std::invalid_argument("Unknown coronary heart: "+d.heart);
            const std::string vent=d.wall=="RV"?h->rv:h->lv;
            const auto& vn=node(vent);
            if(!(vn.vinit>vn.v0))throw std::invalid_argument("Nonpositive initial stressed ventricular volume");
            const std::string a=d.name+".a",v=d.name+".v";
            const auto storage=[&](const std::string& key,double c,double vol,double ptm){
                const auto& n=node(key);
                if(n.activation!=Activation::passive||n.ep!=1/c||n.vinit!=vol||n.v0!=0||
                   n.pext!=ptm-vol/c||n.ea!=0||n.s!=0||n.slope!=0||n.beta!=0||
                   n.pactive!=0||n.qsource!=0||n.ks!=0||n.kappa!=0||n.mu_av!=0)
                    throw std::invalid_argument("Invalid expanded coronary storage: "+key);
            };
            storage(a,d.c1,d.v1,d.ptm1);storage(v,d.c2,d.v2,d.ptm2);
            const auto leg=[&](const std::string& suffix,const std::string& from,const std::string& to,double resistance){
                const std::string key=d.name+suffix;
                for(const auto& e:cfg.branches)if(e.name==key){
                    if(e.from!=from||e.to!=to||e.r!=resistance||e.l!=0||e.k!=0||e.qinit!=0||
                       e.valve||e.bed||e.dynamic_valve||e.cq!=0||e.kp!=0||e.kf!=0||
                       e.kb!=0||e.kv!=0||e.stop!=0||e.reference!=0||e.min_angle!=0||
                       !legs.insert(key).second)
                        throw std::invalid_argument("Invalid expanded coronary branch: "+key);
                    return find("Q_"+canonical_branch(key));
                }
                throw std::invalid_argument("Missing expanded coronary branch: "+key);
            };
            const auto qi=leg(".in",d.from,a,d.r1),qm=leg(".mid",a,v,d.rm),qo=leg(".out",v,d.to,d.r2);
            layers_.push_back({d,append("Pim_"+d.name),
                find(d.wall=="septum"?"P_"+h->rv:"Ppc_"+h->name),find("P_"+vent),find("V_"+vent),
                find("P_"+a),find("P_"+v),find("V_"+a),find("V_"+v),
                find("P_"+d.from),find("P_"+d.to),qi,qm,qo,vn.v0});
        }
        for(const auto& e:cfg.branches)
            if(!legs.count(e.name)&&(internal.count(e.from)||internal.count(e.to)))
                throw std::invalid_argument("Unexpected third coronary port: "+e.name);
        for(const auto& d:cfg.diaphragms)
            if(internal.count(d.atrium)||internal.count(d.ventricle))
                throw std::invalid_argument("Coronary storage cannot be a KG chamber");
    }
    void initial_guess(Vector& x)const{
        for(const auto& l:layers_){
            const auto z=values(l,x);const auto& d=l.d;
            x[l.pim]=z.pim;
            x[l.pa]=z.pim+d.ptm1+(x[l.va]-d.v1)/d.c1;
            x[l.pv]=z.pim+d.ptm2+(x[l.vv]-d.v2)/d.c2;
            x[l.qi]=z.ga*(x[l.up]-x[l.pa]);
            x[l.qm]=z.gm*(x[l.pa]-x[l.pv]);
            x[l.qo]=z.gv*(x[l.pv]-x[l.down]);
        }
    }
    void residual(const Vector& x,Vector& f)const{
        for(const auto& l:layers_){
            const auto z=values(l,x);const auto& d=l.d;
            f[l.pim]=x[l.pim]-z.pim;
            f[l.pa]=x[l.pa]-x[l.pim]-d.ptm1-(x[l.va]-d.v1)/d.c1;
            f[l.pv]=x[l.pv]-x[l.pim]-d.ptm2-(x[l.vv]-d.v2)/d.c2;
            f[l.qi]=x[l.qi]-z.ga*(x[l.up]-x[l.pa]);
            f[l.qm]=x[l.qm]-z.gm*(x[l.pa]-x[l.pv]);
            f[l.qo]=x[l.qo]-z.gv*(x[l.pv]-x[l.down]);
        }
    }
    void jacobian(const Vector& x,Matrix& j)const{
        const auto clear=[&](std::size_t row){std::fill(j[row].begin(),j[row].end(),0.);};
        for(const auto& l:layers_){
            const auto z=values(l,x);
            for(auto row:{l.pim,l.pa,l.pv,l.qi,l.qm,l.qo})clear(row);
            j[l.pim][l.pim]=1;
            j[l.pim][l.ventp]-=z.dp_vent;j[l.pim][l.outer]-=z.dp_outer;
            j[l.pim][l.ventv]=-z.dv_vent;
            j[l.pa][l.pa]=1;j[l.pa][l.pim]=-1;j[l.pa][l.va]=-1/l.d.c1;
            j[l.pv][l.pv]=1;j[l.pv][l.pim]=-1;j[l.pv][l.vv]=-1/l.d.c2;
            j[l.qi][l.qi]=1;j[l.qi][l.up]=-z.ga;j[l.qi][l.pa]=z.ga;
            j[l.qi][l.va]=-z.dga*(x[l.up]-x[l.pa]);
            j[l.qm][l.qm]=1;j[l.qm][l.pa]=-z.gm;j[l.qm][l.pv]=z.gm;
            j[l.qm][l.va]=-z.dgma*(x[l.pa]-x[l.pv]);j[l.qm][l.vv]=-z.dgmv*(x[l.pa]-x[l.pv]);
            j[l.qo][l.qo]=1;j[l.qo][l.pv]=-z.gv;j[l.qo][l.down]=z.gv;
            j[l.qo][l.vv]=-z.dgv*(x[l.pv]-x[l.down]);
        }
    }
};
} // namespace eon::cardio::experimental
