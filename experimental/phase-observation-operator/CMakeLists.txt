cmake_minimum_required(VERSION 3.16)
project(EONPhaseObservationOperator LANGUAGES CXX)
include(CTest)
add_library(eon_phase_observation_operator INTERFACE)
add_library(EON::PhaseObservationOperator ALIAS eon_phase_observation_operator)
target_compile_features(eon_phase_observation_operator INTERFACE cxx_std_17)
target_include_directories(eon_phase_observation_operator INTERFACE
  "${CMAKE_CURRENT_SOURCE_DIR}/include"
  "${CMAKE_CURRENT_SOURCE_DIR}/../phase-identifiability/include"
  "${CMAKE_CURRENT_SOURCE_DIR}/../phase-adjoint/include"
  "${CMAKE_CURRENT_SOURCE_DIR}/../phase-tangent/include"
  "${CMAKE_CURRENT_SOURCE_DIR}/../../include")
if(BUILD_TESTING)
  add_executable(test_phase_observation_operator test_phase_observation_operator.cpp)
  target_link_libraries(test_phase_observation_operator PRIVATE EON::PhaseObservationOperator)
  if(MSVC)
    target_compile_options(test_phase_observation_operator PRIVATE /W4 /WX /fp:strict /utf-8)
  else()
    target_compile_options(test_phase_observation_operator PRIVATE -Wall -Wextra -Wpedantic -Wconversion -Wshadow -Werror)
  endif()
  add_test(NAME test_phase_observation_operator COMMAND test_phase_observation_operator)
endif()
