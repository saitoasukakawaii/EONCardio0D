// Stream named CSV columns through the same public diagnostic API
// that is used for in-memory solver results. No implicit beat or wrap.
#include <eoncardio0d/flow_phases.hpp>
#include <eoncardio0d/pressure_volume.hpp>
#include <eoncardio0d/sampled_signal.hpp>
#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <iomanip>
#include <iostream>
#include <limits>
#include <string>
#include <vector>

namespace {
using namespace eon::cardio::diagnostic;
using Row=std::vector<std::string>;

// Quoted fields can contain commas, embedded line endings and escaped
// quotes. Reject malformed rows instead of shifting the column indices.
bool record(std::istream& in,Row& row) {
    row.clear();
    if(in.peek()==EOF) return false;
    for(;;) {
        auto& cell=row.emplace_back();
        bool quoted=in.peek()=='"';
        if(quoted) in.get();
        int c;
        for(;;) {
            c=in.get();
            if(quoted) {
                if(c==EOF) throw std::invalid_argument("unterminated quoted field");
                if(c=='"') {
                    if(in.peek()!='"') {
                        c=in.get();
                        break;
                    }
                    in.get();
                }
            } else {
                if(c==EOF || c==',' || c=='\n' || c=='\r') break;
                if(c=='"') throw std::invalid_argument("quote inside unquoted field");
            }
            cell.push_back(static_cast<char>(c));
        }
        if(c==',') continue;
        if(c=='\r' && in.peek()=='\n') in.get();
        if(c==EOF || c=='\n' || c=='\r') return true;
        throw std::invalid_argument("invalid CSV delimiter");
    }
}

std::size_t column(const Row& header,const std::string& key) {
    if(key.empty() || std::count(header.begin(),header.end(),key)!=1)
        throw std::invalid_argument("missing or ambiguous column: "+key);
    return static_cast<std::size_t>(std::find(header.begin(),header.end(),key)-header.begin());
}

double number(const std::string& cell) {
    // strtod is in the C locale by default. Exclude hex, nonfinite,
    // out-of-range and partial tokens, including embedded null bytes.
    if(cell.find_first_not_of(" \t\r\n0123456789eE+-.")!=std::string::npos)
        throw std::invalid_argument("invalid numeric field");
    char* end=nullptr;
    errno=0;
    const char* start=cell.c_str();
    const double x=std::strtod(start,&end);
    if(end==start || (errno==ERANGE && x==0.) || !std::isfinite(x) ||
       cell.find_first_not_of(" \r\n\t",static_cast<std::size_t>(end-start))!=std::string::npos)
        throw std::invalid_argument("invalid numeric field");
    return x;
}

void write(const SignalSummary& a) {
    std::cout<<"{\"points\":"<<a.points<<",\"repeated_intervals\":"<<a.repeated_intervals
             <<",\"duration_s\":"<<a.duration_s<<",\"sample_mean\":"<<a.sample_mean
             <<",\"time_mean\":"<<a.time_mean<<",\"integral\":"<<a.integral
             <<",\"positive_integral\":"<<a.positive_integral
             <<",\"negative_integral\":"<<a.negative_integral<<"}\n";
}

void write(const PressureVolume& p,std::size_t n) {
    std::cout<<"{\"points\":"<<n<<",\"volume_min_ml\":"<<p.volume_min_ml
             <<",\"volume_max_ml\":"<<p.volume_max_ml<<",\"volume_span_ml\":"<<p.volume_span_ml
             <<",\"volume_min_index\":"<<p.volume_min_step<<",\"volume_max_index\":"<<p.volume_max_step
             <<",\"pressure_min_mmhg\":"<<p.pressure_min_mmhg
             <<",\"pressure_max_mmhg\":"<<p.pressure_max_mmhg
             <<",\"volume_change_ml\":"<<p.volume_change_ml
             <<",\"pressure_change_mmhg\":"<<p.pressure_change_mmhg<<",\"path_work_j\":"<<p.path_work_j;
    if(p.loop_work_j)
        std::cout<<",\"closure_correction_j\":"<<*p.closure_correction_j
                 <<",\"loop_work_j\":"<<*p.loop_work_j;
    std::cout<<"}\n";
}

void write(const PhaseIntegral& p) {
    std::cout<<"{\"duration_s\":"<<p.duration_s<<",\"mean_pressure_mmhg\":"<<p.mean_pressure_mmhg
             <<",\"net_ml\":"<<p.net_ml<<",\"forward_ml\":"<<p.forward_ml
             <<",\"reverse_ml\":"<<p.reverse_ml<<",\"absolute_ml\":"<<p.absolute_ml<<"}";
}

void write(const PhaseSummary& p) {
    auto field=[](const char* name,std::optional<double> value) {
        std::cout<<",\""<<name<<"\":";
        if(value) std::cout<<*value;
        else std::cout<<"null";
    };
    std::cout<<"{\"points\":"<<p.points<<",\"repeated_intervals\":"<<p.repeated_intervals
             <<",\"split_s\":"<<p.split_s<<",\"duration_s\":"<<p.duration_s
             <<",\"mean_ml_s\":"<<p.mean_ml_s<<",\"min_ml_s\":"<<p.min_ml_s
             <<",\"max_ml_s\":"<<p.max_ml_s<<",\"systole\":";
    write(p.systole);
    std::cout<<",\"diastole\":";
    write(p.diastole);
    field("pulsatility_index",p.pulsatility_index);
    field("diastolic_systolic_ratio",p.diastolic_systolic_ratio);
    field("diastolic_filling_pct",p.diastolic_filling_pct);
    field("diastolic_resistance_index",p.diastolic_resistance_index);
    std::cout<<"}\n";
}

void run(int argc,char** argv) {
    const std::string mode=argc>=2?argv[1]:"";
    const bool pv=mode=="pv", phases=mode=="phases";
    const int required=phases?7:4;
    const std::string option=argc==required+1?argv[required]:"";
    if((argc!=required && argc!=required+1) || (!pv && !phases && mode!="signal") ||
       (phases && std::string(argv[5])!="--split") ||
       (argc==required+1 && option!=(pv?"--chord":"--allow-repeated")))
        throw std::invalid_argument(
            "usage: eon-trace signal TIME_S VALUE [--allow-repeated] < input.csv\n"
            "       eon-trace phases TIME_S PRESSURE_MMHG FLOW_ML_S --split S [--allow-repeated] < input.csv\n"
            "       eon-trace pv PRESSURE_MMHG VOLUME_ML [--chord] < input.csv");
    const auto order=option=="--allow-repeated"?TimeOrder::allow_repeated:TimeOrder::strictly_increasing;
    std::optional<FlowPhases> beat;
    if(phases) beat.emplace(number(argv[6]),order);
    std::cin.tie(nullptr);
    std::ios_base::sync_with_stdio(false);
    if(std::cin.peek()==0xef) {
        for(int b:{0xef,0xbb,0xbf})
            if(std::cin.get()!=b) throw std::invalid_argument("expected UTF-8 input");
    }
    Row cells;
    if(!record(std::cin,cells)) throw std::invalid_argument("missing CSV header");
    const auto width=cells.size(), a=column(cells,argv[2]), b=column(cells,argv[3]);
    const auto c=phases?column(cells,argv[4]):width;
    if(a==b || a==c || b==c) throw std::invalid_argument("distinct columns required");
    PressureVolumePath path;
    SampledSignal series(order);
    std::size_t index=1;
    while(record(std::cin,cells)) {
        ++index;
        try {
            if(cells.size()!=width) throw std::invalid_argument("wrong column count");
            const double first=number(cells[a]), second=number(cells[b]);
            if(pv) path.append(first,second);
            else if(beat) beat->append(first,second,number(cells[c]));
            else series.append(first,second);
        } catch(const std::exception& e) {
            throw std::runtime_error("record "+std::to_string(index)+": "+e.what());
        }
    }
    if(std::cin.bad() || !std::cin.eof()) throw std::runtime_error("input error");
    std::cout<<std::setprecision(std::numeric_limits<double>::max_digits10);
    if(pv) write(path.summary(option.empty()?PathClosure::open:PathClosure::straight_chord),path.size());
    else if(beat) write(beat->summary());
    else write(series.summary());
    if(!std::cout) throw std::runtime_error("output error");
}
} // namespace

int main(int argc,char** argv) try {
    run(argc,argv);
    return 0;
} catch(const std::exception& e) {
    std::cerr<<"eon-trace: "<<e.what()<<'\n';
    return 2;
}
