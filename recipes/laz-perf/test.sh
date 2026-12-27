#!/usr/bin/env bash
# recipes/laz-perf/test.sh — check the installed laz-perf: headers and the
# LAZPERF CMake package are present, and (linux, macos) a CMake consumer of
# LAZPERF::lazperf builds and runs:
#   - writes a LAZ 1.4 point format 6 file and reads every point back;
#   - compresses one chunk to memory and decompresses it, the way a COPC
#     reader decodes one hierarchy node fetched by byte range.
# windows: run under bash without vcvars (CVC_WINHOST), so the files only.
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"

P="${CVC_INSTALL_DIR%/}"
PLAT="${CVC_PLATFORM:-linux}"
echo "-- laz-perf test (${PLAT}) --"

fail() { echo "FAIL: $*" >&2; exit 1; }
ok()   { echo "  OK: $*"; }

for h in lazperf.hpp lazperf_base.hpp header.hpp readers.hpp writers.hpp vlr.hpp filestream.hpp; do
    test -f "${P}/include/lazperf/${h}" || fail "include/lazperf/${h} missing"
done
test -f "${P}/lib/cmake/LAZPERF/lazperf-config.cmake" || fail "lib/cmake/LAZPERF/lazperf-config.cmake missing"
test -f "${P}/lib/cmake/LAZPERF/lazperf-targets.cmake" || fail "lib/cmake/LAZPERF/lazperf-targets.cmake missing"
ok "headers and CMake package present"

case "${PLAT}" in
    linux|macos) ;;
    windows)
        test -f "${P}/lib/lazperf.lib" || fail "lib/lazperf.lib missing"
        test -f "${P}/bin/lazperf.dll" || fail "bin/lazperf.dll missing"
        ok "lazperf.lib and lazperf.dll present (no compiler in a Windows host's test shell)"
        exit 0 ;;
    *) ok "no consumer built on ${PLAT}"; exit 0 ;;
esac

command -v cmake >/dev/null 2>&1 || fail "cmake not on PATH"
T="$(mktemp -d)"
trap 'rm -rf "${T}"' EXIT
cat > "${T}/CMakeLists.txt" <<'CMAKE'
cmake_minimum_required(VERSION 3.16)
project(lazperf_consumer CXX)
set(CMAKE_CXX_STANDARD 17)
find_package(LAZPERF CONFIG REQUIRED)
add_executable(consumer consumer.cpp)
target_link_libraries(consumer PRIVATE LAZPERF::lazperf)
CMAKE
cat > "${T}/consumer.cpp" <<'CXX'
#include <lazperf/readers.hpp>
#include <lazperf/writers.hpp>

#include <cstdint>
#include <cstdio>
#include <cstring>
#include <string>
#include <vector>

// LAS 1.4 point format 6: 30 bytes.
static const int kFormat = 6;
static const size_t kSize = 30;
static const int kPoints = 5000;

static std::vector<char> make_point(int i) {
  std::vector<char> p(kSize, 0);
  const int32_t x = 1000 + i * 7, y = 2000 + (i * 13) % 997, z = 150 + (i % 31);
  const uint16_t intensity = uint16_t(i * 37);
  const uint8_t returns = 0x11;  // return 1 of 1
  const uint8_t cls = uint8_t(i % 3 == 0 ? 6 : 2);  // building / ground
  const double t = 1.0e5 + i * 1.0e-4;
  std::memcpy(&p[0], &x, 4);
  std::memcpy(&p[4], &y, 4);
  std::memcpy(&p[8], &z, 4);
  std::memcpy(&p[12], &intensity, 2);
  p[14] = char(returns);
  p[16] = char(cls);
  std::memcpy(&p[22], &t, 8);
  return p;
}

int main(int argc, char **argv) {
  const std::string path = argc > 1 ? argv[1] : "points.laz";
  {
    lazperf::writer::named_file::config c(lazperf::vector3(0.01, 0.01, 0.01),
                                          lazperf::vector3(0, 0, 0), 1000);
    c.pdrf = kFormat;
    c.minor_version = 4;
    lazperf::writer::named_file w(path, c);
    for (int i = 0; i < kPoints; ++i) w.writePoint(make_point(i).data());
    w.close();
  }
  {
    lazperf::reader::named_file r(path);
    if (r.pointCount() != uint64_t(kPoints)) {
      std::printf("file: %llu points, want %d\n", (unsigned long long)r.pointCount(), kPoints);
      return 1;
    }
    std::vector<char> got(kSize);
    for (int i = 0; i < kPoints; ++i) {
      r.readPoint(got.data());
      if (got != make_point(i)) { std::printf("file: point %d differs\n", i); return 1; }
    }
  }
  std::printf("file: %d LAZ 1.4 format 6 points round-trip\n", kPoints);

  std::vector<unsigned char> chunk;
  {
    lazperf::writer::chunk_compressor cc(kFormat, 0);
    for (int i = 0; i < kPoints; ++i) cc.compress(make_point(i).data());
    chunk = cc.done();
  }
  lazperf::reader::chunk_decompressor cd(kFormat, 0, reinterpret_cast<const char *>(chunk.data()));
  std::vector<char> got(kSize);
  for (int i = 0; i < kPoints; ++i) {
    cd.decompress(got.data());
    if (got != make_point(i)) { std::printf("chunk: point %d differs\n", i); return 1; }
  }
  std::printf("chunk: %d points in %zu bytes (raw %zu) round-trip\n", kPoints, chunk.size(),
              kSize * kPoints);
  return 0;
}
CXX

cmake -S "${T}" -B "${T}/build" -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_PREFIX_PATH="${P}" -DCMAKE_BUILD_RPATH="${P}/lib" >/dev/null \
    || fail "configuring a find_package(LAZPERF) consumer"
cmake --build "${T}/build" >/dev/null || fail "building the consumer"
"${T}/build/consumer" "${T}/points.laz" || fail "laz-perf round trips"
ok "LAZPERF::lazperf consumer: file and chunk round trips"
echo "laz-perf test: OK"
