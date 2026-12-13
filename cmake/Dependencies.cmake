include(FetchContent)

# Each dependency is built with the active generator, architecture and CRT.
# CMake 4 drops old policy compatibility requested by yaml-cpp 0.8.0.
if(CMAKE_VERSION VERSION_GREATER_EQUAL 4 AND NOT DEFINED CMAKE_POLICY_VERSION_MINIMUM)
  set(CMAKE_POLICY_VERSION_MINIMUM 3.5)
endif()
set(FETCHCONTENT_UPDATES_DISCONNECTED ON)
set(YAML_CPP_BUILD_TOOLS OFF CACHE BOOL "" FORCE)
set(YAML_CPP_BUILD_TESTS OFF CACHE BOOL "" FORCE)
set(YAML_CPP_INSTALL OFF CACHE BOOL "" FORCE)
set(YAML_CPP_FORMAT_SOURCE OFF CACHE BOOL "" FORCE)
set(YAML_BUILD_SHARED_LIBS OFF CACHE BOOL "" FORCE)
set(YAML_MSVC_SHARED_RT OFF CACHE BOOL "" FORCE)
set(JSONCPP_WITH_TESTS OFF CACHE BOOL "" FORCE)
set(JSONCPP_WITH_POST_BUILD_UNITTEST OFF CACHE BOOL "" FORCE)
set(JSONCPP_WITH_CMAKE_PACKAGE OFF CACHE BOOL "" FORCE)
set(JSONCPP_WITH_PKGCONFIG_SUPPORT OFF CACHE BOOL "" FORCE)
set(JSONCPP_STATIC_WINDOWS_RUNTIME ON CACHE BOOL "" FORCE)
set(BUILD_SHARED_LIBS OFF CACHE BOOL "" FORCE)
set(BUILD_STATIC_LIBS ON CACHE BOOL "" FORCE)
set(BUILD_OBJECT_LIBS OFF CACHE BOOL "" FORCE)

FetchContent_Declare(eon_yaml
  GIT_REPOSITORY https://github.com/jbeder/yaml-cpp.git
  GIT_TAG f7320141120f720aecc4c32be25586e7da9eb978  # 0.8.0
  GIT_SUBMODULES "")
FetchContent_Declare(eon_json
  GIT_REPOSITORY https://github.com/open-source-parsers/jsoncpp.git
  GIT_TAG 89e2973c754a9c02a49974d839779b151e95afd6  # 1.9.6
  GIT_SUBMODULES "")
FetchContent_MakeAvailable(eon_yaml eon_json)
set(YAML_TARGET yaml-cpp)
set(JSON_TARGET jsoncpp_static)

# Copy these into portable bundles alongside the linked solver.
file(MAKE_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/licenses")
foreach(dep IN ITEMS eon_yaml eon_json)
  configure_file("${${dep}_SOURCE_DIR}/LICENSE"
    "${CMAKE_CURRENT_BINARY_DIR}/licenses/${dep}.txt" COPYONLY)
endforeach()
