# ModbusPollerService

Production-ready C++ Modbus TCP polling service for integration with your Python app.

## Features
- Robust Modbus TCP polling using [libmodbus](https://libmodbus.org/)
- JSON-over-TCP protocol for easy integration
- Batching and queueing for efficient polling
- Handles coils and holding registers
- Designed for Windows (can be ported to Linux)

---

## Dependencies
- [libmodbus](https://libmodbus.org/) (C library for Modbus)
- [nlohmann_json](https://github.com/nlohmann/json) (header-only JSON library)
- CMake 3.10+
- Visual Studio 2019+ or MinGW (for Windows)

---

## Building on Windows

### 1. Install libmodbus
- Download or build libmodbus for Windows: https://github.com/stephane/libmodbus
- Place the `modbus.h` and `libmodbus.lib`/`libmodbus.dll` in a known location.
- Set environment variables if needed:
  - `LIBMODBUS_INCLUDE_DIR` to the directory containing `modbus.h`
  - `LIBMODBUS_LIBRARY` to the path of `libmodbus.lib`

### 2. Install nlohmann_json
- You can use vcpkg: `vcpkg install nlohmann-json`
- Or download the single header file and place it in your include path.

### 3. Build with CMake
```sh
mkdir build
cd build
cmake .. -G "Visual Studio 16 2019"
cmake --build . --config Release
```

---

## Running the Service

1. Make sure `libmodbus.dll` is in your PATH or next to the executable.
2. Run the service:
   ```sh
   ModbusPollerService.exe
   ```
3. The service will listen on TCP port 15020 by default.

---

## Integration with Python
- The Python app will connect to `127.0.0.1:15020` and send JSON requests as described in the codebase.
- No changes needed to the Python app beyond what is already done.

---

## Troubleshooting
- **libmodbus not found:** Ensure the include and library paths are set correctly.
- **nlohmann_json not found:** Use vcpkg or download the header and set your include path.
- **Port in use:** Make sure no other service is using port 15020.
- **Firewall:** Allow the executable through Windows Firewall if needed.

---

## Customization
- You can change the listening port by editing `SERVER_PORT` in `ModbusPollerService.cpp`.
- For advanced batching or protocol support, extend the C++ code as needed.

---

## Support
If you need help building or running the service, please provide your error messages and environment details. 