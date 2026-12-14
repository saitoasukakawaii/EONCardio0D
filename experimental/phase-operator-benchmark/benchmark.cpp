#include <eoncardio0d/experimental/phase_observation_operator.hpp>
#include <chrono>
#include <charconv>
#include <cstdint>
#include <iostream>
#include <stdexcept>
#include <string>
#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <psapi.h>
#elif defined(__linux__)
#include <sys/resource.h>
#endif

using namespace eon::cardio::phase;
namespace {
using Clock=std::chrono::steady_clock;

std::size_t parse_count(const char* text,std::size_t low,std::size_t high){
    const std::string s(text);
    std::size_t n=0;
    const auto p=std::from_chars(s.data(),s.data()+s.size(),n);
    if(p.ec!=std::errc{}||p.ptr!=s.data()+s.size()||n<low||n>high)
        throw std::invalid_argument("Count out of supported range");
    return n;
}
double elapsed_ms(Clock::time_point start){
    return std::chrono::duration<double,std::milli>(Clock::now()-start).count();
}
std::uint64_t peak_rss(){
#ifdef _WIN32
    PROCESS_MEMORY_COUNTERS info{};
    info.cb=static_cast<DWORD>(sizeof(info));
    if(!GetProcessMemoryInfo(GetCurrentProcess(),&info,info.cb))
        throw std::runtime_error("GetProcessMemoryInfo failed");
    return static_cast<std::uint64_t>(info.PeakWorkingSetSize);
#elif defined(__linux__)
    rusage info{};
    if(getrusage(RUSAGE_SELF,&info)!=0||info.ru_maxrss<=0)
        throw std::runtime_error("getrusage failed");
    return static_cast<std::uint64_t>(info.ru_maxrss)*1024u;
#else
    return 0;
#endif
}
Config model(){
    return {{"a","b","c"},{{"ab",0,1,2.,false},{"bc",1,2,3.,false},{"ca",2,0,4.,false}},
        {{"fill",.7,{{2.,0.},{3.,0.},{4.,0.}},{false,true,true}},
         {"eject",.3,{{1.,-1.},{3.,0.},{4.,0.}},{true,true,false}}}};
}
std::vector<SensitivityCoordinate> coordinates(){
    return {{{ParameterKind::relative_resistance,0,all_phases},.8},
            {{ParameterKind::relative_compliance,1,all_phases},.7},
            {{ParameterKind::relative_compliance,0,1},1.2},
            {{ParameterKind::reference_volume_ml,0,1},2.}};
}
std::vector<SensitivityObservation> observations(std::size_t n){
    using K=ObservableKind;
    std::vector<SensitivityObservation> rows;
    rows.reserve(n);
    for(std::size_t i=0;i<n;++i){
        const auto phase=(i/8)%2;
        const auto step=static_cast<unsigned>((i/16)%41);
        const double weight=1./static_cast<double>(n);
        const std::vector<SensitivityObservation> group{
            {phase,step,K::volume,0,weight},{phase,step,K::pressure,0,weight},
            {phase,step,K::pressure,2,.25*weight},{phase,step,K::flow,0,weight},
            {phase,step,K::flow,2,weight},{phase,step,K::transport,0,weight},
            {phase,step,K::transport,2,.5*weight},{phase,step,K::volume,1,weight}};
        rows.push_back(group[i%group.size()]);
    }
    return rows;
}

// Both modes start from the SAME cached primal construction. The explicit
// comparator uses batched reverse sweeps on that cache, not a deliberately
// slower fresh-primal-per-row method or a normal-matrix inverse.
Matrix assemble(const PhaseObservationOperator& op,
                const std::vector<SensitivityCoordinate>& params,
                const std::vector<SensitivityObservation>& rows){
    std::vector<Parameter> parameters;
    for(const auto& p:params)parameters.push_back(p.parameter);
    Matrix j;
    j.reserve(rows.size());
    for(std::size_t i=0;i<rows.size();i+=16){
        std::vector<Objective> objectives;
        for(std::size_t k=i;k<std::min(i+16,rows.size());++k){
            const auto& row=rows[k];
            objectives.push_back({"row_"+std::to_string(k),
                {{row.phase,row.step,row.kind,row.index,0.,std::sqrt(row.weight),LossKind::linear}}});
        }
        auto evaluated=op.cached_adjoint().evaluate(parameters,objectives);
        for(auto& item:evaluated){
            for(std::size_t k=0;k<params.size();++k)item.gradient[k]*=params[k].scale;
            if(!detail::ok(item.gradient))throw std::runtime_error("Nonfinite explicit Jacobian");
            j.push_back(std::move(item.gradient));
        }
    }
    return j;
}
Vector explicit_action(const Matrix& j,const Vector& d,const Vector& penalty){
    Vector out(d.size());
    for(const auto& row:j){
        const double inner=adjoint_detail::dot(row,d);
        for(std::size_t k=0;k<d.size();++k)out[k]+=row[k]*inner;
    }
    for(std::size_t k=0;k<d.size();++k)out[k]+=penalty[k]*d[k];
    if(!detail::ok(out))throw std::runtime_error("Nonfinite explicit action");
    return out;
}
Vector direction(std::size_t i){
    const auto x=static_cast<double>(i%13);
    return {.3+.02*x,-.4+.01*x,.2-.015*x,.65-.025*x};
}
void print_vector(const Vector& v){
    if(!detail::ok(v))throw std::runtime_error("Nonfinite benchmark result");
    std::cout<<'[';
    for(std::size_t i=0;i<v.size();++i){
        if(i)std::cout<<',';
        std::cout<<v[i];
    }
    std::cout<<']';
}
} // namespace

int main(int argc,char** argv){
    try{
        if(argc!=5)throw std::invalid_argument(
            "Usage: phase-operator-benchmark explicit|matrix_free be|trapezoidal ROWS ACTIONS");
        const std::string mode(argv[1]),scheme_name(argv[2]);
        if(mode!="explicit"&&mode!="matrix_free")throw std::invalid_argument("Invalid benchmark mode");
        if(scheme_name!="be"&&scheme_name!="trapezoidal")throw std::invalid_argument("Invalid scheme");
        const auto rows_n=parse_count(argv[3],1,4096),actions=parse_count(argv[4],1,2000);
        const auto params=coordinates();
        const auto rows=observations(rows_n);
        const Grid grid{{40,40},scheme_name=="be"?Scheme::backward_euler:Scheme::trapezoidal};
        const Vector penalty{.2,0.,.3,.7};
        auto start=Clock::now();
        const PhaseObservationOperator op(Network(model()),20.,grid,params,rows);
        const double setup=elapsed_ms(start);
        start=Clock::now();
        Matrix jac;
        if(mode=="explicit")jac=assemble(op,params,rows);
        const double assembly=elapsed_ms(start);
        const auto apply=[&](const Vector& d){
            return mode=="explicit"?explicit_action(jac,d,penalty):op.gauss_newton(d,penalty);
        };
        // Same warm-up in each fresh process, excluded from timed actions.
        const auto warmup=apply(direction(0));
        std::vector<Vector> outputs;
        outputs.reserve(actions);
        start=Clock::now();
        for(std::size_t i=0;i<actions;++i)outputs.push_back(apply(direction(i+1)));
        const double action_time=elapsed_ms(start);
        const auto rss=peak_rss();
        const auto jacobian_bytes=mode=="explicit"?rows_n*params.size()*sizeof(double):0;
        if(!std::isfinite(setup)||!std::isfinite(assembly)||!std::isfinite(action_time))
            throw std::runtime_error("Invalid clock measurement");

        std::cout.precision(17);
        std::cout<<"{\"schema_version\":1,\"mode\":\""<<mode<<"\",\"scheme\":\""<<scheme_name
                 <<"\",\"rows\":"<<rows_n<<",\"parameters\":"<<params.size()<<",\"actions\":"<<actions
                 <<",\"setup_ms\":"<<setup<<",\"assembly_ms\":"<<assembly
                 <<",\"action_total_ms\":"<<action_time<<",\"jacobian_payload_bytes\":"<<jacobian_bytes
                 <<",\"peak_process_rss_bytes\":";
        if(rss)std::cout<<rss;else std::cout<<"null";
        std::cout<<",\"warmup\":";print_vector(warmup);
        std::cout<<",\"outputs\":[";
        for(std::size_t i=0;i<outputs.size();++i){
            if(i)std::cout<<',';
            print_vector(outputs[i]);
        }
        std::cout<<"]}\n";
    }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}
