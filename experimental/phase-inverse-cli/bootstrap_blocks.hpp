#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <future>
#include <iomanip>
#include <locale>
#include <random>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

namespace bootstrap_blocks {
namespace fs=std::filesystem;
using Row=std::vector<double>;
using Block=std::vector<Row>;
constexpr unsigned width=16;

// Non-cryptographic checksum for accidental corruption in a private workspace.
inline std::uint64_t checksum(const std::string& bytes){
    std::uint64_t h=14695981039346656037ULL;
    for(char c:bytes)h=(h^static_cast<unsigned char>(c))*1099511628211ULL;
    return h;
}

struct Cache {
    fs::path directory;
    std::uint64_t identity;
    fs::path path(unsigned first) const {
        return directory/("bootstrap-"+std::to_string(first)+".block");
    }
    bool load(unsigned first,Block& rows,std::size_t n) const {
        if(directory.empty()||!fs::exists(path(first)))return false;
        const auto file=path(first);
        if(!fs::is_regular_file(file)||fs::file_size(file)>32768)
            throw std::runtime_error("Invalid bootstrap block size or type");
        std::ifstream in(file,std::ios::binary);
        in.imbue(std::locale::classic());
        std::uint64_t digest=0;
        if(!(in>>digest)||in.get()!='\n')throw std::runtime_error("Missing bootstrap checksum");
        std::ostringstream buf;
        buf<<in.rdbuf();
        const auto data=buf.str();
        if(checksum(data)!=digest)throw std::runtime_error("Bootstrap checksum mismatch");
        std::istringstream values(data);
        values.imbue(std::locale::classic());
        std::uint64_t id=0;
        unsigned start=0;
        if(!(values>>id>>start)||id!=identity||start!=first)
            throw std::runtime_error("Bootstrap checkpoint belongs to another run");
        for(auto& row:rows){
            row.resize(n);
            for(double& x:row)if(!(values>>x)||!std::isfinite(x))
                throw std::runtime_error("Invalid bootstrap coordinate");
        }
        values>>std::ws;
        if(!values.eof())throw std::runtime_error("Unexpected bootstrap checkpoint data");
        return true;
    }
    void save(unsigned first,const Block& rows) const {
        if(directory.empty())return;
        std::ostringstream out;
        out.imbue(std::locale::classic());
        out<<identity<<' '<<first<<'\n'<<std::setprecision(17);
        for(const auto& row:rows){
            for(double x:row)out<<x<<' ';
            out<<'\n';
        }
        const auto data=out.str();
        // A unique staging directory leaves interrupted writes invisible to readers.
        auto staging=path(first);
        staging+=".part-"+std::to_string(std::random_device{}());
        if(!fs::create_directory(staging))throw std::runtime_error("Checkpoint staging collision");
        const auto tmp=staging/"data";
        std::ofstream file(tmp,std::ios::binary);
        file.imbue(std::locale::classic());
        file<<checksum(data)<<'\n'<<data;
        file.close();
        if(!file)throw std::runtime_error("Cannot write bootstrap block");
        fs::rename(tmp,path(first));
        fs::remove(staging);
    }
};

// Worker-owned fits write disjoint slots. The caller consumes them in draw order.
template<class F> void parallel(unsigned count,unsigned workers,F&& fn){
    const auto stride=std::min(count,workers);
    auto run=[&](unsigned worker){
        for(unsigned i=worker;i<count;i+=stride)fn(i);
    };
    std::vector<std::future<void>> tasks;
    for(unsigned i=1;i<stride;++i)tasks.emplace_back(std::async(std::launch::async,run,i));
    run(0);
    for(auto& task:tasks)task.get();
}
}
