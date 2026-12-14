cmake_minimum_required(VERSION 3.16)
project(EONPhaseOperatorBenchmark LANGUAGES CXX)
add_executable(phase-operator-benchmark benchmark.cpp)
target_compile_features(phase-operator-benchmark PRIVATE cxx_std_17)
set_target_properties(phase-operator-benchmark PROPERTIES CXX_STANDARD 17 CXX_STANDARD_REQUIRED ON CXX_EXTENSIONS OFF)
target_include_directories(phase-operator-benchmark PRIVATE
  "${CMAKE_CURRENT_SOURCE_DIR}/../phase-observation-operator/include"
  "${CMAKE_CURRENT_SOURCE_DIR}/../phase-identifiability/include"
  "${CMAKE_CURRENT_SOURCE_DIR}/../phase-adjoint/include"
  "${CMAKE_CURRENT_SOURCE_DIR}/../phase-tangent/include"
  "${CMAKE_CURRENT_SOURCE_DIR}/../../include")
if(MSVC)
  target_compile_options(phase-operator-benchmark PRIVATE /W4 /WX /fp:strict /utf-8)
else()
  target_compile_options(phase-operator-benchmark PRIVATE -Wall -Wextra -Wpedantic -Wconversion -Wshadow -Werror)
endif()
if(WIN32)
  target_compile_definitions(phase-operator-benchmark PRIVATE NOMINMAX)
  target_link_libraries(phase-operator-benchmark PRIVATE psapi)
endif()
# Deliberately opt-in: no CTest registration or default-build workload.
