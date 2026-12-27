// recipes/grpc/reload-race/main.cc: server-reload-handshaker-factory.patch's
// stress test.
//
// A gRPC server takes its TLS pair from the SSL certificate config fetcher
// (grpc_ssl_server_credentials_create_options_using_config_fetcher), and the
// fetcher returns a new pair on every call, so every accepted connection
// reloads. The port is bound with grpc.expand_wildcard_addrs, which gives it
// one listening socket per local address, all sharing one security connector.
// Client threads connect to every socket at once: most connections are closed
// with an RST as soon as they connect, and every --tls-every'th does a whole
// TLS handshake and checks the server's certificate is one of the two pairs.
//
// Without the patch, two sockets' accepts run add_handshakers at once on two
// threads. One's fetch frees the factory the other has just read outside mu_,
// and the other then creates its handshaker from freed memory: in a release
// build a SEGV, gpr_unref's "prior > 0" CHECK or a corrupted heap within a few
// seconds, and under AddressSanitizer a heap-use-after-free or double-free
// report. --single-socket binds one address, whose accepts are serial, and
// does not race.
//
// The race needs a server thread preempted between its fetch and its
// handshaker, so --hogs N threads (one per CPU by default) spin for the run to
// keep every CPU oversubscribed. --sockets N connects to the first N sockets
// only (all of them are still bound). A TLS handshake the server does not answer within 10 s is counted as
// timed out, not failed: an ASan server under this load is that slow. Exit
// status 0 when the run is clean; 1 when a TLS handshake failed or one of the
// pairs was never served; 77 (skipped) when the host has fewer than two
// addresses to give the port two sockets to connect to, or gRPC could not bind
// them all.

#include <arpa/inet.h>
#include <grpc/credentials.h>
#include <grpc/grpc.h>
#include <grpc/grpc_security.h>
#include <grpc/impl/channel_arg_names.h>
#include <ifaddrs.h>
#include <netinet/in.h>
#include <openssl/err.h>
#include <openssl/evp.h>
#include <openssl/pem.h>
#include <openssl/ssl.h>
#include <openssl/x509.h>
#include <openssl/x509v3.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <unistd.h>

#include <atomic>
#include <cerrno>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

namespace {

struct Pair {
  std::string cert_pem;
  std::string key_pem;
  std::string cert_der;
};

std::string bio_string(BIO* bio) {
  char* data = nullptr;
  long n = BIO_get_mem_data(bio, &data);
  return std::string(data, static_cast<size_t>(n));
}

[[noreturn]] void die(const char* what) {
  std::fprintf(stderr, "reload-race: %s\n", what);
  ERR_print_errors_fp(stderr);
  std::exit(2);
}

// A self-signed P-256 certificate for localhost, its key, and its DER.
Pair make_pair(const char* cn) {
  EVP_PKEY* key = EVP_EC_gen("P-256");
  if (key == nullptr) die("EVP_EC_gen failed");
  X509* x = X509_new();
  X509_set_version(x, 2);
  ASN1_INTEGER_set(X509_get_serialNumber(x), 1);
  X509_gmtime_adj(X509_getm_notBefore(x), -3600);
  X509_gmtime_adj(X509_getm_notAfter(x), 86400L);
  X509_NAME* name = X509_get_subject_name(x);
  X509_NAME_add_entry_by_txt(name, "CN", MBSTRING_ASC,
                             reinterpret_cast<const unsigned char*>(cn), -1, -1,
                             0);
  X509_set_issuer_name(x, name);
  X509_set_pubkey(x, key);
  X509V3_CTX ctx;
  X509V3_set_ctx_nodb(&ctx);
  X509V3_set_ctx(&ctx, x, x, nullptr, nullptr, 0);
  for (const char* ext : {"subjectAltName=DNS:localhost,IP:127.0.0.1",
                          "basicConstraints=critical,CA:TRUE"}) {
    std::string spec(ext);
    std::string ext_name = spec.substr(0, spec.find('='));
    std::string ext_value = spec.substr(spec.find('=') + 1);
    X509_EXTENSION* e = X509V3_EXT_conf(nullptr, &ctx, ext_name.c_str(),
                                        ext_value.c_str());
    if (e == nullptr) die("X509V3_EXT_conf failed");
    X509_add_ext(x, e, -1);
    X509_EXTENSION_free(e);
  }
  if (X509_sign(x, key, EVP_sha256()) == 0) die("X509_sign failed");

  Pair p;
  BIO* bio = BIO_new(BIO_s_mem());
  PEM_write_bio_X509(bio, x);
  p.cert_pem = bio_string(bio);
  BIO_free(bio);
  bio = BIO_new(BIO_s_mem());
  PEM_write_bio_PrivateKey(bio, key, nullptr, nullptr, 0, nullptr, nullptr);
  p.key_pem = bio_string(bio);
  BIO_free(bio);
  unsigned char* der = nullptr;
  int n = i2d_X509(x, &der);
  p.cert_der.assign(reinterpret_cast<char*>(der), static_cast<size_t>(n));
  OPENSSL_free(der);
  X509_free(x);
  EVP_PKEY_free(key);
  return p;
}

struct Fetcher {
  Pair pairs[2];
  std::atomic<unsigned long> fetches{0};
};

// gRPC calls this under the security connector's mu_ as each connection's
// handshake starts. Every call after the first serves the other pair.
grpc_ssl_certificate_config_reload_status fetch(
    void* user_data, grpc_ssl_server_certificate_config** config) {
  auto* f = static_cast<Fetcher*>(user_data);
  unsigned long n = f->fetches.fetch_add(1);
  const Pair& p = f->pairs[n % 2];
  grpc_ssl_pem_key_cert_pair kc = {p.key_pem.c_str(), p.cert_pem.c_str()};
  // No client certificate is requested; the roots are only there because a
  // config must name some.
  *config =
      grpc_ssl_server_certificate_config_create(p.cert_pem.c_str(), &kc, 1);
  return GRPC_SSL_CERTIFICATE_CONFIG_RELOAD_NEW;
}

struct Target {
  sockaddr_storage addr;
  socklen_t len;
  std::string text;
};

std::string addr_text(const sockaddr* sa) {
  char buf[INET6_ADDRSTRLEN] = {0};
  if (sa->sa_family == AF_INET) {
    inet_ntop(AF_INET, &reinterpret_cast<const sockaddr_in*>(sa)->sin_addr, buf,
              sizeof buf);
  } else {
    inet_ntop(AF_INET6, &reinterpret_cast<const sockaddr_in6*>(sa)->sin6_addr,
              buf, sizeof buf);
  }
  return buf;
}

// The local addresses grpc.expand_wildcard_addrs gave a socket each, less the
// link-local IPv6 ones (they need a scope to connect to).
std::vector<Target> local_targets(int port) {
  std::vector<Target> out;
  ifaddrs* ifa = nullptr;
  if (getifaddrs(&ifa) != 0) die("getifaddrs failed");
  for (ifaddrs* it = ifa; it != nullptr; it = it->ifa_next) {
    if (it->ifa_addr == nullptr) continue;
    Target t{};
    if (it->ifa_addr->sa_family == AF_INET) {
      auto* in = reinterpret_cast<sockaddr_in*>(&t.addr);
      std::memcpy(in, it->ifa_addr, sizeof(sockaddr_in));
      in->sin_port = htons(static_cast<uint16_t>(port));
      t.len = sizeof(sockaddr_in);
    } else if (it->ifa_addr->sa_family == AF_INET6) {
      auto* in6 = reinterpret_cast<sockaddr_in6*>(&t.addr);
      std::memcpy(in6, it->ifa_addr, sizeof(sockaddr_in6));
      if (IN6_IS_ADDR_LINKLOCAL(&in6->sin6_addr)) continue;
      in6->sin6_port = htons(static_cast<uint16_t>(port));
      t.len = sizeof(sockaddr_in6);
    } else {
      continue;
    }
    t.text = addr_text(reinterpret_cast<sockaddr*>(&t.addr));
    bool dup = false;
    for (const Target& o : out) dup = dup || o.text == t.text;
    if (!dup) out.push_back(t);
  }
  freeifaddrs(ifa);
  return out;
}

int connect_to(const Target& t) {
  int fd = socket(t.addr.ss_family, SOCK_STREAM, 0);
  if (fd < 0) return -1;
  timeval tv{10, 0};
  setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof tv);
  setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof tv);
  if (connect(fd, reinterpret_cast<const sockaddr*>(&t.addr), t.len) != 0) {
    close(fd);
    return -1;
  }
  return fd;
}

void close_with_rst(int fd) {
  linger l{1, 0};
  setsockopt(fd, SOL_SOCKET, SO_LINGER, &l, sizeof l);
  close(fd);
}

struct Counts {
  std::atomic<unsigned long> connects{0};
  std::atomic<unsigned long> connect_failures{0};
  std::atomic<unsigned long> tls_ok[2] = {};
  std::atomic<unsigned long> tls_failures{0};
  std::atomic<unsigned long> tls_timeouts{0};
  std::atomic<unsigned long> per_target[64] = {};
};

constexpr int kTimedOut = -2;

// A whole TLS handshake on fd. Returns the pair served (0 or 1); kTimedOut when
// the server did not answer within the socket's 10 s timeout; or -1, with why
// in *why.
int tls_handshake(SSL_CTX* ctx, int fd, const Fetcher& f, std::string* why) {
  SSL* ssl = SSL_new(ctx);
  SSL_set_fd(ssl, fd);
  static const unsigned char kAlpn[] = {2, 'h', '2'};
  SSL_set_alpn_protos(ssl, kAlpn, sizeof kAlpn);
  SSL_set_tlsext_host_name(ssl, "localhost");
  int served = -1;
  int rc = SSL_connect(ssl);
  if (rc != 1) {
    int saved_errno = errno;
    int ssl_error = SSL_get_error(ssl, rc);
    bool want = ssl_error == SSL_ERROR_WANT_READ ||
                ssl_error == SSL_ERROR_WANT_WRITE;
    if (want && (saved_errno == EAGAIN || saved_errno == EWOULDBLOCK)) {
      SSL_free(ssl);
      ERR_clear_error();
      return kTimedOut;
    }
    char err[256] = {0};
    ERR_error_string_n(ERR_peek_error(), err, sizeof err);
    *why = "SSL_connect: SSL_get_error " + std::to_string(ssl_error) +
           ", errno " +
           std::to_string(saved_errno) + " (" + std::strerror(saved_errno) +
           "), " + err;
  } else {
    X509* peer = SSL_get1_peer_certificate(ssl);
    if (peer != nullptr) {
      unsigned char* der = nullptr;
      int n = i2d_X509(peer, &der);
      std::string d(reinterpret_cast<char*>(der), static_cast<size_t>(n));
      OPENSSL_free(der);
      X509_free(peer);
      for (int i = 0; i < 2; ++i) {
        if (d == f.pairs[i].cert_der) served = i;
      }
    }
    if (served < 0) *why = "the server's certificate is neither pair";
    SSL_shutdown(ssl);
  }
  SSL_free(ssl);
  ERR_clear_error();
  return served;
}

void stop_server(grpc_server* server, grpc_completion_queue* cq) {
  grpc_server_shutdown_and_notify(server, cq, nullptr);
  grpc_server_cancel_all_calls(server);
  grpc_completion_queue_next(cq, gpr_inf_future(GPR_CLOCK_REALTIME), nullptr);
  grpc_server_destroy(server);
  grpc_completion_queue_shutdown(cq);
  while (grpc_completion_queue_next(cq, gpr_inf_future(GPR_CLOCK_REALTIME),
                                    nullptr)
             .type != GRPC_QUEUE_SHUTDOWN) {
  }
  grpc_completion_queue_destroy(cq);
  grpc_shutdown_blocking();
}

int usage() {
  std::fprintf(stderr,
               "usage: reload-race [--seconds N] [--threads N] [--tls-every N] "
               "[--sockets N] [--hogs N] [--single-socket]\n");
  return 2;
}

}  // namespace

int main(int argc, char** argv) {
  int seconds = 20;
  int threads = 2 * static_cast<int>(std::thread::hardware_concurrency());
  int tls_every = 16;
  int max_sockets = 64;
  int hogs = static_cast<int>(std::thread::hardware_concurrency());
  bool single_socket = false;
  for (int i = 1; i < argc; ++i) {
    std::string a = argv[i];
    auto next = [&]() -> int {
      if (i + 1 >= argc) std::exit(usage());
      return std::atoi(argv[++i]);
    };
    if (a == "--seconds") {
      seconds = next();
    } else if (a == "--threads") {
      threads = next();
    } else if (a == "--tls-every") {
      tls_every = next();
    } else if (a == "--sockets") {
      max_sockets = next();
    } else if (a == "--hogs") {
      hogs = next();
    } else if (a == "--single-socket") {
      single_socket = true;
    } else {
      return usage();
    }
  }
  if (threads < 2) threads = 2;
  if (tls_every < 1) tls_every = 1;
  if (max_sockets < 1 || max_sockets > 64) max_sockets = 64;

  Fetcher fetcher;
  fetcher.pairs[0] = make_pair("reload-race pair A");
  fetcher.pairs[1] = make_pair("reload-race pair B");

  grpc_init();
  grpc_ssl_server_credentials_options* opts =
      grpc_ssl_server_credentials_create_options_using_config_fetcher(
          GRPC_SSL_DONT_REQUEST_CLIENT_CERTIFICATE, fetch, &fetcher);
  grpc_server_credentials* creds =
      grpc_ssl_server_credentials_create_with_options(opts);
  grpc_arg expand;
  expand.type = GRPC_ARG_INTEGER;
  expand.key = const_cast<char*>(GRPC_ARG_EXPAND_WILDCARD_ADDRS);
  expand.value.integer = 1;
  grpc_channel_args args = {1, &expand};
  grpc_server* server =
      grpc_server_create(single_socket ? nullptr : &args, nullptr);
  grpc_completion_queue* cq = grpc_completion_queue_create_for_next(nullptr);
  grpc_server_register_completion_queue(server, cq, nullptr);
  int port = grpc_server_add_http2_port(
      server, single_socket ? "127.0.0.1:0" : "0.0.0.0:0", creds);
  grpc_server_credentials_release(creds);
  if (port <= 0 && !single_socket) {
    // grpc.expand_wildcard_addrs binds every local address and fails the port
    // if one of them does not bind (an IPv6 address still in DAD, say).
    std::printf(
        "reload-race: SKIP: gRPC could not bind every local address on one "
        "port\n");
    std::fflush(stdout);
    std::_Exit(77);
  }
  if (port <= 0) die("grpc_server_add_http2_port failed");
  grpc_server_start(server);

  std::vector<Target> targets;
  if (single_socket) {
    Target t{};
    auto* in = reinterpret_cast<sockaddr_in*>(&t.addr);
    in->sin_family = AF_INET;
    in->sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    in->sin_port = htons(static_cast<uint16_t>(port));
    t.len = sizeof(sockaddr_in);
    t.text = "127.0.0.1";
    targets.push_back(t);
  } else {
    targets = local_targets(port);
  }
  if (targets.size() > static_cast<size_t>(max_sockets)) {
    targets.resize(static_cast<size_t>(max_sockets));
  }
  std::string names;
  for (const Target& t : targets) names += (names.empty() ? "" : ", ") + t.text;
  std::printf(
      "reload-race: port %d, %zu socket(s) to connect to (%s); %d client "
      "threads and %d spinning for %d s, a TLS handshake every %d "
      "connections\n",
      port, targets.size(), names.c_str(), threads, hogs, seconds, tls_every);
  std::fflush(stdout);
  if (!single_socket && targets.size() < 2) {
    std::printf(
        "reload-race: SKIP: the race needs two sockets on the port, and this "
        "host has one address to connect to\n");
    stop_server(server, cq);
    return 77;
  }

  SSL_CTX* client_ctx = SSL_CTX_new(TLS_client_method());
  X509_STORE* store = SSL_CTX_get_cert_store(client_ctx);
  for (const Pair& p : fetcher.pairs) {
    const unsigned char* d =
        reinterpret_cast<const unsigned char*>(p.cert_der.data());
    X509* x = d2i_X509(nullptr, &d, static_cast<long>(p.cert_der.size()));
    X509_STORE_add_cert(store, x);
    X509_free(x);
  }
  SSL_CTX_set_verify(client_ctx, SSL_VERIFY_PEER, nullptr);

  Counts counts;
  std::mutex why_mu;
  std::vector<std::string> whys;
  std::atomic<bool> stop{false};
  std::vector<std::thread> clients;
  for (int t = 0; t < threads; ++t) {
    clients.emplace_back([&, t] {
      for (unsigned long n = 0; !stop.load(std::memory_order_relaxed); ++n) {
        size_t which = (static_cast<size_t>(t) + n) % targets.size();
        int fd = connect_to(targets[which]);
        if (fd < 0) {
          counts.connect_failures++;
          std::this_thread::sleep_for(std::chrono::milliseconds(1));
          continue;
        }
        counts.connects++;
        counts.per_target[which]++;
        if ((n + static_cast<unsigned long>(t)) % static_cast<unsigned long>(
                tls_every) == 0) {
          std::string why;
          int served = tls_handshake(client_ctx, fd, fetcher, &why);
          if (served == kTimedOut) {
            counts.tls_timeouts++;
          } else if (served < 0) {
            if (counts.tls_failures++ < 5) {
              std::lock_guard<std::mutex> lock(why_mu);
              whys.push_back(why);
            }
          } else {
            counts.tls_ok[served]++;
          }
          close(fd);
        } else {
          close_with_rst(fd);
        }
      }
    });
  }
  for (int h = 0; h < hogs; ++h) {
    clients.emplace_back([&] {
      volatile unsigned long spins = 0;
      while (!stop.load(std::memory_order_relaxed)) spins = spins + 1;
    });
  }
  std::this_thread::sleep_for(std::chrono::seconds(seconds));
  stop = true;
  for (std::thread& c : clients) c.join();

  stop_server(server, cq);
  SSL_CTX_free(client_ctx);

  std::string spread;
  for (size_t i = 0; i < targets.size(); ++i) {
    spread += (i ? ", " : "") + targets[i].text + " " +
              std::to_string(counts.per_target[i].load());
  }
  std::printf(
      "reload-race: %lu connections (%s), %lu refused or failed to connect; "
      "%lu fetches, each a new pair; TLS handshakes: pair A %lu, pair B %lu, "
      "%lu failed, %lu timed out\n",
      counts.connects.load(), spread.c_str(), counts.connect_failures.load(),
      fetcher.fetches.load(), counts.tls_ok[0].load(), counts.tls_ok[1].load(),
      counts.tls_failures.load(), counts.tls_timeouts.load());

  int status = 0;
  if (counts.tls_failures.load() != 0) {
    for (const std::string& w : whys) {
      std::printf("reload-race: a TLS handshake failed: %s\n", w.c_str());
    }
    std::printf("reload-race: FAIL: TLS handshakes failed\n");
    status = 1;
  }
  if (counts.tls_ok[0].load() == 0 || counts.tls_ok[1].load() == 0) {
    std::printf("reload-race: FAIL: a pair was never served\n");
    status = 1;
  }
  if (status == 0) std::printf("reload-race: OK\n");
  return status;
}
