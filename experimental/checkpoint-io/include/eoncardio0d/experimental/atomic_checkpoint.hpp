#pragma once
#include <atomic>
#include <cerrno>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <limits>
#include <sstream>
#include <stdexcept>
#include <string>
#include <system_error>
#include <algorithm>
#include <locale>
#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#else
#include <fcntl.h>
#include <unistd.h>
#endif

namespace eon::cardio::experimental::checkpoint_io {
namespace fs=std::filesystem;
inline constexpr std::size_t max_payload_bytes=512u*1024u*1024u;

// A publication is either the old complete file or the new complete file.
// A failure AFTER rename has a different meaning: the new name may be
// visible, but directory persistence was not confirmed.
struct PublishedDurabilityUnknown : std::runtime_error {
    using std::runtime_error::runtime_error;
};
namespace detail {
inline std::atomic<unsigned long long> sequence{0};
#ifdef _WIN32
inline void os_error(const char* what,DWORD code=GetLastError()){
    throw std::system_error(static_cast<int>(code),std::system_category(),what);
}
inline unsigned long process_id(){return GetCurrentProcessId();}
#else
inline void os_error(const char* what,int code=errno){throw std::system_error(code,std::generic_category(),what);}
inline unsigned long process_id(){return static_cast<unsigned long>(::getpid());}
#endif

// The caller must use a local filesystem with native same-directory rename
// semantics and arrange a single writer. Exclusive temp creation prevents
// accidental clobber of a concurrent/stale staging path.
class Staging {
    fs::path path_;
#ifdef _WIN32
    HANDLE fd_=INVALID_HANDLE_VALUE;
#else
    int fd_=-1;
#endif
    bool owned_=false;
public:
    explicit Staging(const fs::path& final){
        const auto parent=final.parent_path().empty()?fs::path("."):final.parent_path();
        for(unsigned attempt=0;attempt<100;++attempt){
            path_=parent/(".eon-checkpoint-"+std::to_string(process_id())+"-"+std::to_string(sequence.fetch_add(1))+".tmp");
#ifdef _WIN32
            fd_=CreateFileW(path_.c_str(),GENERIC_WRITE,0,nullptr,CREATE_NEW,FILE_ATTRIBUTE_NORMAL,nullptr);
            if(fd_!=INVALID_HANDLE_VALUE){owned_=true;return;}
            const auto code=GetLastError();if(code!=ERROR_FILE_EXISTS&&code!=ERROR_ALREADY_EXISTS)os_error("Create checkpoint staging file",code);
#else
            fd_=::open(path_.c_str(),O_WRONLY|O_CREAT|O_EXCL,0600);
            if(fd_>=0){owned_=true;return;}
            if(errno!=EEXIST)os_error("Create checkpoint staging file");
#endif
        }
        throw std::runtime_error("Cannot allocate unique checkpoint staging file");
    }
    Staging(const Staging&)=delete;
    Staging& operator=(const Staging&)=delete;
    ~Staging(){
#ifdef _WIN32
        if(fd_!=INVALID_HANDLE_VALUE)CloseHandle(fd_);
#else
        if(fd_>=0)::close(fd_);
#endif
        if(owned_){std::error_code ec;fs::remove(path_,ec);}
    }
    void write_and_sync(const std::string& data){
        std::size_t pos=0;
        while(pos<data.size()){
            const auto chunk=std::min<std::size_t>(data.size()-pos,1024u*1024u);
#ifdef _WIN32
            DWORD n=0;
            if(!WriteFile(fd_,data.data()+pos,static_cast<DWORD>(chunk),&n,nullptr))
                os_error("Write checkpoint");
            if(n==0)throw std::runtime_error("Zero checkpoint write");
            pos+=static_cast<std::size_t>(n);
#else
            const auto n=::write(fd_,data.data()+pos,chunk);
            if(n<0){if(errno==EINTR)continue;os_error("Write checkpoint");}
            if(n==0)throw std::runtime_error("Zero checkpoint write");
            pos+=static_cast<std::size_t>(n);
#endif
        }
#ifdef _WIN32
        if(!FlushFileBuffers(fd_))os_error("Sync checkpoint");
        const auto old=fd_;fd_=INVALID_HANDLE_VALUE;
        if(!CloseHandle(old))os_error("Close checkpoint");
#else
        while(::fsync(fd_)!=0){if(errno!=EINTR)os_error("Sync checkpoint");}
        const int old=fd_;fd_=-1;
        if(::close(old)!=0)os_error("Close checkpoint");
#endif
    }
    void publish(const fs::path& final){
#ifdef _WIN32
        // Same directory, never COPY_ALLOWED. WRITE_THROUGH asks the OS
        // to finish the move before returning; no portable directory fsync.
        if(!MoveFileExW(path_.c_str(),final.c_str(),MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH))
            os_error("Publish checkpoint");
        owned_=false;
#else
        const auto parent=final.parent_path().empty()?fs::path("."):final.parent_path();
        const int dir=::open(parent.c_str(),O_RDONLY|O_DIRECTORY);
        if(dir<0)os_error("Open checkpoint directory");
        if(::rename(path_.c_str(),final.c_str())!=0){
            const int code=errno;::close(dir);os_error("Publish checkpoint",code);
        }
        owned_=false;
        int rc=0;do{rc=::fsync(dir);}while(rc!=0&&errno==EINTR);
        const int saved=errno;const int close_rc=::close(dir);
        if(rc!=0)throw PublishedDurabilityUnknown("Checkpoint replaced; directory sync failed: "+std::error_code(saved,std::generic_category()).message());
        if(close_rc!=0)throw PublishedDurabilityUnknown("Checkpoint replaced; directory close failed");
#endif
    }
};
inline void validate_target(const fs::path& path){
    if(path.empty()||path.filename().empty()||path.filename()=="."||path.filename()=="..")
        throw std::invalid_argument("Invalid checkpoint filename");
    // Do not overwrite directories or follow symbolic links. On Windows
    // the underlying local move still controls atomicity. A hostile actor
    // mutating the directory is outside this single-writer contract.
    const auto status=fs::symlink_status(path);
    if(status.type()!=fs::file_type::not_found&&status.type()!=fs::file_type::regular)
        throw std::invalid_argument("Checkpoint target is not a regular file");
}
}

inline void publish_atomic(const fs::path& path,const std::string& payload){
    if(payload.empty()||payload.size()>max_payload_bytes)throw std::invalid_argument("Invalid checkpoint payload length");
    detail::validate_target(path);
    detail::Staging staged(path);staged.write_and_sync(payload);staged.publish(path);
}
inline std::string read_complete(const fs::path& path){
    detail::validate_target(path);
    std::ifstream f(path,std::ios::binary);if(!f)throw std::runtime_error("Cannot read checkpoint");
    std::string out;char buffer[65536];
    while(f){
        f.read(buffer,static_cast<std::streamsize>(sizeof buffer));
        const auto n=static_cast<std::size_t>(f.gcount());
        if(n>max_payload_bytes-out.size())throw std::invalid_argument("Checkpoint exceeds byte limit");
        out.append(buffer,n);
    }
    if(!f.eof()||f.bad()||out.empty())throw std::runtime_error("Incomplete checkpoint read");
    return out;
}
// Serialize completely before staging; model restore retains its own
// version/configuration/clock/ledger checks and strong rollback guarantee.
template<class Network>void save_network(const fs::path& path,const Network& model){
    publish_atomic(path,model.checkpoint());
}
template<class Network>void restore_network(const fs::path& path,Network& model){
    model.restore_checkpoint(read_complete(path));
}
template<class Coupler>void save_coupler(const fs::path& path,const Coupler& model){
    std::ostringstream out;out.imbue(std::locale::classic());model.save_checkpoint(out);
    if(!out)throw std::runtime_error("Coupler checkpoint serialization failed");
    publish_atomic(path,out.str());
}
template<class Coupler>void restore_coupler(const fs::path& path,Coupler& model){
    std::istringstream in(read_complete(path));in.imbue(std::locale::classic());model.load_checkpoint(in);
}
} // namespace eon::cardio::experimental::checkpoint_io
