cmake_minimum_required(VERSION 3.16)
project(EONPlot LANGUAGES CXX)
include(FetchContent)
# Numeric paths only. Avoid pulling optional image codecs and host GUI libraries
# into the installed solver runtime.
foreach(dep IN ITEMS JPEG TIFF ZLIB PNG LAPACK BLAS FFTW OpenCV)
  set(CMAKE_DISABLE_FIND_PACKAGE_${dep} TRUE)
endforeach()
foreach(opt IN ITEMS BUILD_EXAMPLES BUILD_TESTS BUILD_PACKAGE BUILD_INSTALLER
    WITH_OPENCV BUILD_HIGH_RESOLUTION_WORLD_MAP BUILD_SHARED_LIBS)
  set(MATPLOTPP_${opt} OFF CACHE BOOL "" FORCE)
endforeach()
set(BUILD_SHARED_LIBS OFF)
FetchContent_Declare(eon_matplot
  URL https://codeload.github.com/alandefreitas/matplotplusplus/tar.gz/2ccbb7ff86295bb4d3aca2938dce09ca3accb1ef
  URL_HASH SHA256=4e5f4df7f8b305c1c9858b363eff7b7359b8f81c47c6546e1f3589ee084799d6)
FetchContent_MakeAvailable(eon_matplot)
add_executable(eon-plot main.cpp)
target_compile_features(eon-plot PRIVATE cxx_std_17)
target_link_libraries(eon-plot PRIVATE Matplot++::matplot)
if(MINGW)
  target_link_options(eon-plot PRIVATE -static)
endif()
if(MSVC)
  foreach(lib IN ITEMS matplot nodesoup eon-plot)
    set_property(TARGET ${lib} PROPERTY MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")
  endforeach()
endif()
configure_file("${eon_matplot_SOURCE_DIR}/LICENSE" "${CMAKE_CURRENT_BINARY_DIR}/Matplot++.txt" COPYONLY)
