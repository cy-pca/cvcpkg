# recipes/grpc/reload-race: a find_package(gRPC) consumer that reloads the
# server's TLS pair on every handshake on a port with several sockets (main.cc).
cmake_minimum_required(VERSION 3.16)
project(grpc_reload_race CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

find_package(Threads REQUIRED)
find_package(OpenSSL REQUIRED)
find_package(gRPC CONFIG REQUIRED)

add_executable(reload-race main.cc)
target_link_libraries(reload-race PRIVATE
  gRPC::grpc OpenSSL::SSL OpenSSL::Crypto Threads::Threads)
