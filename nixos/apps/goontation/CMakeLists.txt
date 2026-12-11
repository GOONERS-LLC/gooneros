cmake_minimum_required(VERSION 3.21)

project(Goontation VERSION 1.0.0 LANGUAGES C CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)       
set(CMAKE_AUTORCC ON)

if(NOT CMAKE_BUILD_TYPE)
    set(CMAKE_BUILD_TYPE Release)
endif()

option(GOONTATION_CONSOLE "Keep a console window attached (development)" OFF)
option(GOONTATION_CUDA "Build whisper.cpp with CUDA support (requires CUDA toolkit)" OFF)

find_package(Qt6 6.4 REQUIRED COMPONENTS Widgets Multimedia Network)        

        

include(FetchContent)
FetchContent_Declare(
    whispercpp
    GIT_REPOSITORY https://github.com/ggerganov/whisper.cpp.git
    GIT_TAG v1.9.2
    GIT_SHALLOW TRUE
)
set(WHISPER_BUILD_EXAMPLES OFF CACHE BOOL "" FORCE)
set(WHISPER_BUILD_TESTS OFF CACHE BOOL "" FORCE)
set(WHISPER_BUILD_SERVER OFF CACHE BOOL "" FORCE)
set(WHISPER_BUILD_SHARED OFF CACHE BOOL "" FORCE)
set(GGML_BUILD_EXAMPLES OFF CACHE BOOL "" FORCE)
set(GGML_BUILD_TESTS OFF CACHE BOOL "" FORCE)
set(GGML_BUILD_BENCHMARKS OFF CACHE BOOL "" FORCE)
set(GGML_OPENMP OFF CACHE BOOL "" FORCE)
if(GOONTATION_CUDA)
    set(GGML_CUDA ON CACHE BOOL "" FORCE)
endif()
FetchContent_MakeAvailable(whispercpp)

set(SOURCES
    src/main.cpp
    src/app/AppController.cpp
    src/app/AppConfig.cpp
    src/app/Autostart.cpp
    src/app/ModelCatalog.cpp
    src/app/ModelManager.cpp
    src/app/UpdateChecker.cpp
    src/app/Logging.cpp
    src/audio/AudioRecorder.cpp
    src/asr/Transcriber.cpp
    src/asr/TextProcessor.cpp
    src/platform/Hotkey.cpp
    src/platform/TextInserter.cpp
    src/speech/Speech.cpp
    src/ui/Theme.cpp
    src/ui/Icons.cpp
    src/ui/MainWindow.cpp
    src/ui/ModelManagerDialog.cpp
    src/ui/SettingsDialog.cpp
    src/util/SingleInstance.cpp
    resources/resources.qrc
)

if(WIN32)
    list(APPEND SOURCES resources/app.rc)
endif()

set(HEADERS
    src/app/AppController.h
    src/app/AppConfig.h
    src/app/Autostart.h
    src/app/ModelCatalog.h
    src/app/ModelManager.h
    src/app/UpdateChecker.h
    src/app/Logging.h
    src/audio/AudioRecorder.h
    src/asr/Transcriber.h
    src/asr/TextProcessor.h
    src/platform/Hotkey.h
    src/platform/TextInserter.h
    src/speech/Speech.h
    src/ui/Theme.h
    src/ui/Icons.h
    src/ui/MainWindow.h
    src/ui/ModelManagerDialog.h
    src/ui/SettingsDialog.h
    src/util/SingleInstance.h
)

if(WIN32 AND NOT GOONTATION_CONSOLE)
    add_executable(goontation WIN32 ${SOURCES} ${HEADERS})
else()
    add_executable(goontation ${SOURCES} ${HEADERS})
endif()

target_include_directories(goontation PRIVATE src)

target_link_libraries(goontation PRIVATE
    Qt6::Widgets
    Qt6::Multimedia
    Qt6::Network
    whisper
)

if(UNIX AND NOT APPLE)
    find_package(X11 REQUIRED)
    find_library(X11_XTST_LIBRARY Xtst REQUIRED)
    target_link_libraries(goontation PRIVATE X11::X11 ${X11_XTST_LIBRARY})
endif()

if(GOONTATION_CUDA)
    target_compile_definitions(goontation PRIVATE GOONTATION_WITH_CUDA=1)
endif()

if(GOONTATION_CONSOLE)
    target_compile_definitions(goontation PRIVATE GOONTATION_CONSOLE=1)
endif()

if(WIN32)
    # whisper.cpp builds its shared libs into a separate bin dir; keep
    # them next to the executable.
    add_custom_command(TARGET goontation POST_BUILD
        COMMAND ${CMAKE_COMMAND} -E copy_if_different
            "$<TARGET_FILE:whisper>" "$<TARGET_FILE:ggml>" "$<TARGET_FILE:ggml-base>"
            "$<TARGET_FILE:ggml-cpu>" "$<TARGET_FILE:parakeet>"
            "$<TARGET_FILE_DIR:goontation>"
        COMMENT "Copying whisper runtime DLLs")

    # Stage the Qt runtime DLLs and plugins next to the executable.
    find_program(QT_DEPLOY_EXE windeployqt HINTS
        "${Qt6_DIR}/../../../bin" "${Qt6_DIR}/../../bin")
    if(QT_DEPLOY_EXE)
        add_custom_command(TARGET goontation POST_BUILD
            COMMAND "${QT_DEPLOY_EXE}" --no-translations --no-compiler-runtime
                    --no-system-d3d-compiler --no-opengl-sw
                    "$<TARGET_FILE:goontation>"
            COMMENT "Running windeployqt")
    endif()
endif()

if(MSVC)
    target_compile_options(goontation PRIVATE /W3 /utf-8 /permissive-)
endif()
