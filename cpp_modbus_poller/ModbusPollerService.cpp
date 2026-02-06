// ModbusPollerService.cpp
// Production-ready Modbus TCP polling service for integration with Python app
// Uses libmodbus, listens for JSON requests over TCP, returns JSON responses

#include <iostream>
#include <thread>
#include <vector>
#include <map>
#include <set>
#include <string>
#include <sstream>
#include <mutex>
#include <condition_variable>
#include <queue>
#include <atomic>
#include <csignal>
#include <winsock2.h>
#include <ws2tcpip.h>
#include <nlohmann/json.hpp>
#include <modbus.h>
#include <windows.h>

#pragma comment(lib, "Ws2_32.lib")

using json = nlohmann::json;

constexpr int SERVER_PORT = 15020;
constexpr int BUFFER_SIZE = 8192;
constexpr int MODBUS_TIMEOUT_SEC = 1;
constexpr int MODBUS_TIMEOUT_USEC = 0;

std::atomic<bool> running(true);

void signal_handler(int signal) {
    running = false;
}

struct TagRequest {
    std::string tag;
    std::string type; // "coil" or "register"
    int address;
};

struct PollRequest {
    std::string ip;
    int port;
    std::vector<TagRequest> tags;
};

class ModbusPoller {
public:
    ModbusPoller(const std::string& ip, int port)
        : ip_(ip), port_(port), ctx_(nullptr) {}
    ~ModbusPoller() { disconnect(); }

    bool connect() {
        disconnect();
        ctx_ = modbus_new_tcp(ip_.c_str(), port_);
        if (!ctx_) return false;
        struct timeval timeout = { MODBUS_TIMEOUT_SEC, MODBUS_TIMEOUT_USEC };
        modbus_set_response_timeout(ctx_, &timeout);
        if (modbus_connect(ctx_) == -1) {
            modbus_free(ctx_);
            ctx_ = nullptr;
            return false;
        }
        return true;
    }

    void disconnect() {
        if (ctx_) {
            modbus_close(ctx_);
            modbus_free(ctx_);
            ctx_ = nullptr;
        }
    }

    // Poll all tags, batching by type and consecutive addresses
    std::map<std::string, json> poll(const std::vector<TagRequest>& tags) {
        std::map<std::string, json> results;
        // Group by type
        std::vector<TagRequest> coils, registers;
        for (const auto& t : tags) {
            if (t.type == "coil") coils.push_back(t);
            else if (t.type == "register") registers.push_back(t);
        }
        // Batch read coils
        batch_read(coils, true, results);
        // Batch read registers
        batch_read(registers, false, results);
        return results;
    }

private:
    void batch_read(const std::vector<TagRequest>& tags, bool is_coil, std::map<std::string, json>& results) {
        if (tags.empty() || !ctx_) return;
        // Sort by address for batching
        auto sorted = tags;
        std::sort(sorted.begin(), sorted.end(), [](const TagRequest& a, const TagRequest& b) {
            return a.address < b.address;
        });
        size_t i = 0;
        while (i < sorted.size()) {
            int start_addr = sorted[i].address;
            int batch_size = 1;
            // Find consecutive addresses for batching
            while (i + batch_size < sorted.size() &&
                   sorted[i + batch_size].address == start_addr + batch_size &&
                   sorted[i + batch_size].type == sorted[i].type) {
                batch_size++;
            }
            // Read batch
            if (is_coil) {
                std::vector<uint8_t> dest(batch_size);
                int rc = modbus_read_bits(ctx_, start_addr, batch_size, dest.data());
                for (int j = 0; j < batch_size; ++j) {
                    const auto& tag = sorted[i + j].tag;
                    if (rc == batch_size) results[tag] = dest[j];
                    else results[tag] = nullptr;
                }
            } else {
                std::vector<uint16_t> dest(batch_size);
                int rc = modbus_read_registers(ctx_, start_addr, batch_size, dest.data());
                for (int j = 0; j < batch_size; ++j) {
                    const auto& tag = sorted[i + j].tag;
                    if (rc == batch_size) results[tag] = dest[j];
                    else results[tag] = nullptr;
                }
            }
            i += batch_size;
        }
    }

    std::string ip_;
    int port_;
    modbus_t* ctx_;
};

class TCPServer {
public:
    TCPServer(int port) : port_(port), listen_sock_(INVALID_SOCKET) {}
    ~TCPServer() { stop(); }

    bool start() {
        WSADATA wsaData;
        if (WSAStartup(MAKEWORD(2,2), &wsaData) != 0) {
            std::cerr << "WSAStartup failed\n";
            return false;
        }
        listen_sock_ = socket(AF_INET, SOCK_STREAM, 0);
        if (listen_sock_ == INVALID_SOCKET) {
            std::cerr << "Socket creation failed\n";
            return false;
        }
        sockaddr_in server_addr = {};
        server_addr.sin_family = AF_INET;
        server_addr.sin_addr.s_addr = INADDR_ANY;
        server_addr.sin_port = htons(port_);
        if (bind(listen_sock_, (sockaddr*)&server_addr, sizeof(server_addr)) == SOCKET_ERROR) {
            std::cerr << "Bind failed\n";
            closesocket(listen_sock_);
            return false;
        }
        if (listen(listen_sock_, 5) == SOCKET_ERROR) {
            std::cerr << "Listen failed\n";
            closesocket(listen_sock_);
            return false;
        }
        std::cout << "ModbusPollerService listening on port " << port_ << std::endl;
        return true;
    }

    void stop() {
        if (listen_sock_ != INVALID_SOCKET) {
            closesocket(listen_sock_);
            listen_sock_ = INVALID_SOCKET;
        }
        WSACleanup();
    }

    void serve() {
        while (running) {
            sockaddr_in client_addr;
            int addrlen = sizeof(client_addr);
            SOCKET client_sock = accept(listen_sock_, (sockaddr*)&client_addr, &addrlen);
            if (client_sock == INVALID_SOCKET) continue;
            std::thread(&TCPServer::handle_client, this, client_sock).detach();
        }
    }

private:
    void handle_client(SOCKET client_sock) {
        char buffer[BUFFER_SIZE] = {0};
        int bytes = recv(client_sock, buffer, BUFFER_SIZE - 1, 0);
        if (bytes <= 0) {
            closesocket(client_sock);
            return;
        }
        buffer[bytes] = '\0';
        try {
            auto req_json = json::parse(buffer);
            if (req_json["cmd"] == "poll") {
                std::string ip = req_json["ip"];
                int port = req_json["port"];
                std::vector<TagRequest> tags;
                for (const auto& t : req_json["tags"]) {
                    tags.push_back({ t["tag"], t["type"], t["address"] });
                }
                ModbusPoller poller(ip, port);
                if (!poller.connect()) {
                    json resp = { {"results", json::object()} };
                    for (const auto& t : tags) resp["results"][t.tag] = nullptr;
                    std::string resp_str = resp.dump() + "\n";
                    send(client_sock, resp_str.c_str(), (int)resp_str.size(), 0);
                    closesocket(client_sock);
                    return;
                }
                auto results = poller.poll(tags);
                poller.disconnect();
                json resp = { {"results", results} };
                std::string resp_str = resp.dump() + "\n";
                send(client_sock, resp_str.c_str(), (int)resp_str.size(), 0);
            }
        } catch (const std::exception& e) {
            std::cerr << "Error handling client: " << e.what() << std::endl;
        }
        closesocket(client_sock);
    }

    int port_;
    SOCKET listen_sock_;
};

int main() {
    // Explicitly load libmodbus.dll from the application directory
    HMODULE hModbus = LoadLibraryA("libmodbus.dll");
    if (!hModbus) {
        std::cerr << "Failed to load libmodbus.dll from application directory!" << std::endl;
        return 1;
    }
    signal(SIGINT, signal_handler);
    TCPServer server(SERVER_PORT);
    if (!server.start()) return 1;
    server.serve();
    server.stop();
    return 0;
} 