cmake_minimum_required(VERSION 3.16)
project(EONPhaseInverse LANGUAGES CXX)
include(CTest)
add_library(eon_phase_inverse INTERFACE)
add_library(EON::PhaseInverse ALIAS eon_phase_inverse)
target_include_directories(eon_phase_inverse INTERFACE
  "${CMAKE_CURRENT_SOURCE_DIR}/include"
  "${CMAKE_CURRENT_SOURCE_DIR}/../phase-adjoint/include"
  "${CMAKE_CURRENT_SOURCE_DIR}/../phase-tangent/include"
  "${CMAKE_CURRENT_SOURCE_DIR}/../../include")
target_compile_features(eon_phase_inverse INTERFACE cxx_std_17)
add_executable(test_phase_bounded_inverse test_phase_bounded_inverse.cpp)
target_link_libraries(test_phase_bounded_inverse PRIVATE EON::PhaseInverse)
if(MSVC)
  target_compile_options(test_phase_bounded_inverse PRIVATE /W4 /WX /fp:strict /utf-8)
else()
  target_compile_options(test_phase_bounded_inverse PRIVATE -Wall -Wextra -Wpedantic -Wconversion -Wshadow -Werror)
endif()
add_test(NAME test_phase_bounded_inverse COMMAND test_phase_bounded_inverse)
