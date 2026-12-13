cmake_minimum_required(VERSION 3.16)
# Enable Fortran at the common parent of the native static libraries and
# C++ executable so CMake propagates the compiler's implicit runtime links.
project(EONHybridFeedback1D LANGUAGES CXX Fortran)
include(CTest)
set(EON_COUPLING_SOURCE_DIR "" CACHE PATH "Pinned EONCardioCoupling checkout")
if(NOT EON_COUPLING_SOURCE_DIR OR NOT EON_CARDIO1D_SOURCE_DIR)
  message(FATAL_ERROR "Provide pinned coupling and accepted-state-overlay 1D source directories")
endif()
add_subdirectory(../../.. cardio0d EXCLUDE_FROM_ALL)
add_subdirectory("${EON_COUPLING_SOURCE_DIR}" coupling EXCLUDE_FROM_ALL)
add_executable(test_hybrid_native_1d test_hybrid_native_1d.cpp)
target_include_directories(test_hybrid_native_1d PRIVATE
  ../../../experimental/hybrid-feedback/include ../../../experimental/hybrid/include ../../../experimental/dae/include ../../../experimental/hybrid-time/include)
target_link_libraries(test_hybrid_native_1d PRIVATE EON::Cardio0D EON::CardioCoupling1D)
target_compile_features(test_hybrid_native_1d PRIVATE cxx_std_20)
add_test(NAME hybrid_native_1d COMMAND test_hybrid_native_1d "${CMAKE_CURRENT_BINARY_DIR}/native_hybrid_1d.csv")
