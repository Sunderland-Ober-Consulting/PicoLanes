# Lookout, the window that shows what Warden does (topics/lookout.md), and its tests. Built by
# lookout.job.json, a job of Lanes; bin\lookout.cmd runs that and starts the result.
cmake_minimum_required(VERSION 3.25)
project(lookout LANGUAGES C RC)

if(NOT MSVC)
  message(FATAL_ERROR "Lookout is built with MSVC")
endif()

set(CMAKE_C_STANDARD 17)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_C_EXTENSIONS OFF)
# The C runtime is linked in, so the executable needs no runtime DLL. The debug information is
# in the objects, so the compilers share no mspdbsrv.exe.
set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")
set(CMAKE_MSVC_DEBUG_INFORMATION_FORMAT Embedded)

# 4204 and 4221: an aggregate's initializer that is no constant, which C has had since C99.
add_compile_options(/W4 /WX /utf-8 /wd4204 /wd4221)
# Whole links: an incremental one once called the library it had just been given corrupt.
add_link_options(/INCREMENTAL:NO)
add_compile_definitions(UNICODE _UNICODE _CRT_SECURE_NO_WARNINGS _WIN32_WINNT=0x0A00)

# Everything but the window and the pipe.
set(CORE json.c chart.c day.c lanes.c past.c picture.c plot.c session.c state.c strip.c trace.c)
add_library(lookout_core STATIC ${CORE})

# lookout.rc holds the icon, lookout.ico, which icon.py writes.
add_executable(lookout WIN32 window.c pipe.c lookout.manifest lookout.rc)
target_link_libraries(lookout PRIVATE lookout_core comctl32 dwmapi)

add_executable(lookout_tests tests/tests.c)
target_link_libraries(lookout_tests PRIVATE lookout_core)

# The pipe's thread, against a pipe of the test's own (the review of 0.17.2, LO-5).
add_executable(lookout_pipe_tests tests/pipes.c pipe.c)
target_link_libraries(lookout_pipe_tests PRIVATE lookout_core)

# The same tests under the address sanitizer: a second check of the core's memory. Run by
# `build.cmd test-asan`, which finds the sanitizer's runtime.
add_library(lookout_core_asan STATIC ${CORE})
target_compile_options(lookout_core_asan PRIVATE /fsanitize=address)
add_executable(lookout_tests_asan tests/tests.c)
target_compile_options(lookout_tests_asan PRIVATE /fsanitize=address)
target_link_libraries(lookout_tests_asan PRIVATE lookout_core_asan)
