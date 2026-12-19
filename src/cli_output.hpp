#pragma once

#include <eoncardio0d/core.hpp>

#include <filesystem>
#include <string>
#include <vector>

namespace eon::cardio {
struct TransientResult;

namespace cli {

// Validate paths and column names before solving. Both writers return the
// exact JSON text written to disk for the CLI's machine-readable stdout.
class OutputFiles {
public:
    OutputFiles(const std::filesystem::path& input, const std::filesystem::path& directory,
                const Config& cfg);
    std::string write_periodic(const Result& result, bool with_diagnostics) const;
    std::string write_cuff(const TransientResult& result) const;

private:
    const Config& cfg_;
    std::filesystem::path csv_, json_;
    std::vector<std::string> names_;
};

} // namespace cli
} // namespace eon::cardio
