#pragma once

#include <eoncardio0d/core.hpp>

#include <filesystem>
#include <string>
#include <vector>

namespace eon::cardio {
namespace cli {

// Validate paths and column names before solving. Both writers return the
// exact JSON text written to disk for the CLI's machine-readable stdout.
class OutputFiles {
public:
    OutputFiles(const std::filesystem::path& input, const std::filesystem::path& directory,
                const Config& cfg, const std::filesystem::path& waves, bool periodic_init);
    std::string write_periodic(const Result& result, bool with_diagnostics, bool with_pv_work,
                               bool with_energy) const;
    std::string run_cuff(double duration, std::size_t steps) const;
    std::string run_time_course(bool with_energy) const;

private:
    const Config& cfg_;
    std::filesystem::path csv_, json_;
    std::vector<std::string> names_;
    bool periodic_init_;
};

} // namespace cli
} // namespace eon::cardio
