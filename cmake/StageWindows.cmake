cmake_minimum_required(VERSION 3.16)
foreach(var IN ITEMS SOURCE APP CACHE_DIR LICENSES)
  if(NOT DEFINED ${var} OR "${${var}}" STREQUAL "")
    message(FATAL_ERROR "${var} missing. Use the windows-package target.")
  endif()
endforeach()
function(stage name url digest)
  set(archive "${CACHE_DIR}/${name}")
  if(NOT EXISTS "${archive}")
    message(STATUS "Fetching ${name} into ${CACHE_DIR}")
    file(DOWNLOAD "${url}" "${archive}.part" TLS_VERIFY ON
         EXPECTED_HASH "SHA256=${digest}" TIMEOUT 240 SHOW_PROGRESS)
    file(RENAME "${archive}.part" "${archive}")
  endif()
  file(SHA256 "${archive}" actual)
  if(NOT actual STREQUAL digest)
    message(FATAL_ERROR "Checksum mismatch for ${archive}. Replace this cached file.")
  endif()
  execute_process(COMMAND "${CMAKE_COMMAND}" -E tar xf "${archive}"
                  WORKING_DIRECTORY "${APP}/runtime" RESULT_VARIABLE result)
  if(NOT result EQUAL 0)
    message(FATAL_ERROR "Cannot unpack ${archive}")
  endif()
endfunction()

file(MAKE_DIRECTORY "${CACHE_DIR}" "${APP}/runtime" "${APP}/gui" "${APP}/examples")
stage(python.zip
  "https://www.python.org/ftp/python/3.13.12/python-3.13.12-embed-amd64.zip"
  76f238f606250c87c6beac75dccd35ee99070a13490555936abb6cb64ecce3d0)
stage(yaml.whl
  "https://files.pythonhosted.org/packages/97/c9/39d5b874e8b28845e4ec2202b5da735d0199dbe5b8fb85f91398814a9a46/pyyaml-6.0.3-cp313-cp313-win_amd64.whl"
  79005a0d97d5ddabfeeea4cf676af11e647e41d81c9a7722a193022accdb6b7c)

file(COPY "${SOURCE}/validation/replay/sharma-sinus/fig2a.csv" DESTINATION "${APP}/examples/reference")
file(COPY "${SOURCE}/gui/server.py" "${SOURCE}/gui/transient_bridge.py" "${SOURCE}/gui/multiscale_bridge.py" "${SOURCE}/gui/parameter_study.py" "${SOURCE}/gui/suite_inverse.py" "${SOURCE}/gui/suite_medical.py" "${SOURCE}/gui/static" DESTINATION "${APP}/gui")
configure_file("${SOURCE}/experimental/transient-api/cases/cvsim21.json" "${APP}/examples/cvsim21-transient.json" COPYONLY)
file(MAKE_DIRECTORY "${APP}/examples/transient")
configure_file("${SOURCE}/experimental/transient-api/cases/rc.yaml" "${APP}/examples/transient/rc.yaml" COPYONLY)
configure_file("${SOURCE}/experimental/transient-api/cases/bound_feedback.yaml" "${APP}/examples/transient/bound_feedback.yaml" COPYONLY)
file(COPY "${SOURCE}/examples/" DESTINATION "${APP}/examples" FILES_MATCHING
     PATTERN "*.yaml" PATTERN "*.json")
file(COPY "${SOURCE}/validation/lechuga/cases/" DESTINATION "${APP}/examples"
     FILES_MATCHING PATTERN "ph*.yaml")
file(COPY "${SOURCE}/validation/mynard/" DESTINATION "${APP}/examples/mynard"
     FILES_MATCHING PATTERN "*.yaml")
file(COPY "${SOURCE}/validation/replay/arteries/native/" DESTINATION "${APP}/examples/varanis_comparison"
     FILES_MATCHING PATTERN "*.yaml")
file(COPY "${SOURCE}/validation/replay/inverse/tonini.yaml" DESTINATION "${APP}/examples/tonini_driver")
file(COPY "${SOURCE}/validation/replay/ks2006b/" DESTINATION "${APP}/examples/ks2006b_comparison"
     FILES_MATCHING PATTERN "*.yaml")
file(COPY "${SOURCE}/examples/verified/mynard2012.csv" "${SOURCE}/examples/verified/mynard_pulmonary_mitral.csv" DESTINATION "${APP}/examples/verified")
file(COPY "${LICENSES}" DESTINATION "${APP}")
configure_file("${SOURCE}/tools/windows/START.txt" "${APP}/START.txt" COPYONLY)
