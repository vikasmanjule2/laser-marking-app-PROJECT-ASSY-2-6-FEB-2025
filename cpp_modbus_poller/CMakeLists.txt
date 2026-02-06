cmake_minimum_required(VERSION 3.10)
project(ModbusPollerService)

set(CMAKE_CXX_STANDARD 17)

# Find nlohmann_json (header-only)
find_package(nlohmann_json 3.2.0 REQUIRED)

# Find libmodbus
find_path(LIBMODBUS_INCLUDE_DIR modbus.h)
find_library(LIBMODBUS_LIBRARY NAMES modbus)

if(NOT LIBMODBUS_INCLUDE_DIR OR NOT LIBMODBUS_LIBRARY)
    message(FATAL_ERROR "libmodbus not found. Please install libmodbus and set LIBMODBUS_INCLUDE_DIR/LIBMODBUS_LIBRARY.")
endif()

include_directories(${LIBMODBUS_INCLUDE_DIR})

add_executable(ModbusPollerService ModbusPollerService.cpp)

target_link_libraries(ModbusPollerService
    PRIVATE
        nlohmann_json::nlohmann_json
        ${LIBMODBUS_LIBRARY}
        ws2_32
) 