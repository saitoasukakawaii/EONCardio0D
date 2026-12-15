cmake_minimum_required(VERSION 3.20)
project(EONTreeWorkbench LANGUAGES CXX)
set(EON_COUPLING_SOURCE_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../../coupling" CACHE PATH "Pinned coupling checkout")
add_subdirectory("${EON_COUPLING_SOURCE_DIR}" mixed)
# Keep the pinned CLI and all its original options. Rename its entry point
# only in that translation unit, without modifying the upstream checkout.
set_property(SOURCE "${EON_COUPLING_SOURCE_DIR}/apps/multiscale.cpp"
    TARGET_DIRECTORY eon-multiscale APPEND PROPERTY COMPILE_DEFINITIONS main=eon_mixed_main)
target_sources(eon-multiscale PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/tree_wave.cpp")
set_target_properties(eon-multiscale PROPERTIES RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}")
