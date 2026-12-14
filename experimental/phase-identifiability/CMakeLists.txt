cmake_minimum_required(VERSION 3.16)
project(EONPhaseIdentifiability LANGUAGES CXX)
include(CTest)
add_library(eon_phase_identifiability INTERFACE)
add_library(EON::PhaseIdentifiability ALIAS eon_phase_identifiability)
target_include_directories(eon_phase_identifiability INTERFACE
  "${CMAKE_CURRENT_SOURCE_DIR}/include"
  "${CMAKE_CURRENT_SOURCE_DIR}/../phase-adjoint/include"
  "${CMAKE_CURRENT_SOURCE_DIR}/../phase-tangent/include"
  "${CMAKE_CURRENT_SOURCE_DIR}/../../include")
target_compile_features(eon_phase_identifiability INTERFACE cxx_std_17)
add_executable(test_phase_identifiability test_phase_identifiability.cpp)
target_link_libraries(test_phase_identifiability PRIVATE EON::PhaseIdentifiability)
if(MSVC)
  target_compile_options(test_phase_identifiability PRIVATE /W4 /WX /fp:strict /utf-8)
else()
  target_compile_options(test_phase_identifiability PRIVATE -Wall -Wextra -Wpedantic -Wconversion -Wshadow -Werror)
endif()
add_test(NAME test_phase_identifiability COMMAND test_phase_identifiability)
