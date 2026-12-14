#pragma once
#include <eoncardio0d/experimental/native_trajectory.hpp>
#include <eoncardio0d/experimental/floquet_lapack.hpp>
namespace eon::cardio::experimental {
// NativePeriodMap is the caller's checked, reduced fixed-phase map.
// This optional backend does not certify the upstream orbit or event sequence.
inline FloquetLapackSpectrum native_floquet_lapack(const NativePeriodMap& p,
        const FloquetLapackOptions& options={}) {
    return checked_floquet_spectrum(p.monodromy,options);
}
}
