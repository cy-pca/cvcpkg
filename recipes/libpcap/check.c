/*
 * recipes/libpcap/check.c -- a libpcap consumer that test.sh builds against
 * the installed headers and library, and runs.
 *
 *   check WORKDIR VERSION
 *
 * 1. pcap_lib_version() is libpcap VERSION; DLT names map both ways.
 * 2. Writes WORKDIR/frames.pcap with pcap_open_dead + pcap_dump: six Ethernet
 *    frames (IPv4 UDP to port 53, TCP SYN to port 80, ICMP echo, IPv6 UDP
 *    port 123, a broadcast ARP request, VLAN 100 UDP to port 53), addressed
 *    in the documentation ranges (RFC 5737, RFC 3849).  Reads it back with
 *    pcap_open_offline and compares every header and byte.
 * 3. Compiles a table of filter expressions, with and without the optimizer,
 *    and checks which frames each one matches, both reading the savefile
 *    through pcap_setfilter and with pcap_offline_filter on the frames in
 *    memory.  A malformed expression must be refused with a message.
 * 4. Writes WORKDIR/frame.pcapng by hand (SHB, IDB, EPB) and reads it.
 * 5. pcap_findalldevs lists the "any" device, and no D-Bus or Bluetooth one.
 * 6. If lo is up and this process may capture on it (root or CAP_NET_RAW),
 *    captures a UDP datagram it sends to itself on 127.0.0.1 through a filter
 *    on its port; otherwise says why that step is skipped.
 *
 * Exits 0 when every check passes.
 */
#define _GNU_SOURCE /* memmem */

#include <pcap/pcap.h>

#include <arpa/inet.h>
#include <errno.h>
#include <netinet/in.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>

static int failures;

#define FAIL(...)                                                              \
    do {                                                                       \
        fprintf(stderr, "FAIL: ");                                             \
        fprintf(stderr, __VA_ARGS__);                                          \
        fputc('\n', stderr);                                                   \
        failures++;                                                            \
    } while (0)
#define OK(...)                                                                \
    do {                                                                       \
        printf("  OK: ");                                                      \
        printf(__VA_ARGS__);                                                   \
        putchar('\n');                                                         \
    } while (0)

/* ------------------------------------------------------------------ frames */

#define NFRAMES 6
#define BASE_SEC 1767225600L /* 2026-01-01T00:00:00Z */

struct frame {
    unsigned char b[128];
    size_t n;
};
static struct frame frames[NFRAMES];

static const unsigned char MAC_A[6] = {0x02, 0x00, 0x5e, 0x00, 0x00, 0x01};
static const unsigned char MAC_B[6] = {0x02, 0x00, 0x5e, 0x00, 0x00, 0x02};
static const unsigned char BCAST[6] = {0xff, 0xff, 0xff, 0xff, 0xff, 0xff};

static void put16(unsigned char *p, unsigned v)
{
    p[0] = (unsigned char)(v >> 8);
    p[1] = (unsigned char)v;
}

static void put32(unsigned char *p, uint32_t v)
{
    put16(p, v >> 16);
    put16(p + 2, v & 0xffff);
}

static unsigned inet_csum(const unsigned char *p, size_t n)
{
    uint32_t s = 0;
    for (size_t i = 0; i + 1 < n; i += 2)
        s += (uint32_t)(p[i] << 8 | p[i + 1]);
    if (n & 1)
        s += (uint32_t)(p[n - 1] << 8);
    while (s >> 16)
        s = (s & 0xffff) + (s >> 16);
    return ~s & 0xffff;
}

static size_t put_eth(unsigned char *p, const unsigned char *dst, unsigned type)
{
    memcpy(p, dst, 6);
    memcpy(p + 6, MAC_A, 6);
    put16(p + 12, type);
    return 14;
}

/* An IPv4 header at p for a payload of plen bytes that follows it. */
static size_t put_ipv4(unsigned char *p, unsigned proto, const char *src,
                       const char *dst, size_t plen)
{
    memset(p, 0, 20);
    p[0] = 0x45;
    put16(p + 2, (unsigned)(20 + plen));
    put16(p + 4, 0x1234);
    put16(p + 6, 0x4000); /* DF */
    p[8] = 64;
    p[9] = (unsigned char)proto;
    inet_pton(AF_INET, src, p + 12);
    inet_pton(AF_INET, dst, p + 16);
    put16(p + 10, inet_csum(p, 20));
    return 20;
}

static size_t put_ipv6(unsigned char *p, unsigned nh, const char *src,
                       const char *dst, size_t plen)
{
    memset(p, 0, 40);
    p[0] = 0x60;
    put16(p + 4, (unsigned)plen);
    p[6] = (unsigned char)nh;
    p[7] = 64;
    inet_pton(AF_INET6, src, p + 8);
    inet_pton(AF_INET6, dst, p + 24);
    return 40;
}

static size_t put_udp(unsigned char *p, unsigned sport, unsigned dport,
                      const char *data)
{
    size_t dl = strlen(data);
    put16(p, sport);
    put16(p + 2, dport);
    put16(p + 4, (unsigned)(8 + dl));
    put16(p + 6, 0);
    memcpy(p + 8, data, dl);
    return 8 + dl;
}

static void build_frames(void)
{
    unsigned char *p;
    size_t n;

    /* 0: IPv4 UDP 192.0.2.1:5353 -> 198.51.100.2:53 */
    p = frames[0].b;
    n = put_eth(p, MAC_B, 0x0800);
    size_t l4 = put_udp(p + n + 20, 5353, 53, "query");
    n += put_ipv4(p + n, 17, "192.0.2.1", "198.51.100.2", l4) + l4;
    frames[0].n = n;

    /* 1: IPv4 TCP SYN 192.0.2.1:40000 -> 198.51.100.2:80 */
    p = frames[1].b;
    n = put_eth(p, MAC_B, 0x0800);
    unsigned char *t = p + n + 20;
    memset(t, 0, 20);
    put16(t, 40000);
    put16(t + 2, 80);
    put32(t + 4, 1000);
    t[12] = 0x50; /* data offset 5 */
    t[13] = 0x02; /* SYN */
    put16(t + 14, 65535);
    n += put_ipv4(p + n, 6, "192.0.2.1", "198.51.100.2", 20) + 20;
    frames[1].n = n;

    /* 2: IPv4 ICMP echo request 192.0.2.1 -> 198.51.100.2 */
    p = frames[2].b;
    n = put_eth(p, MAC_B, 0x0800);
    unsigned char *ic = p + n + 20;
    ic[0] = 8;
    ic[1] = 0;
    put16(ic + 2, 0);
    put16(ic + 4, 1);
    put16(ic + 6, 1);
    memcpy(ic + 8, "ping", 4);
    put16(ic + 2, inet_csum(ic, 12));
    n += put_ipv4(p + n, 1, "192.0.2.1", "198.51.100.2", 12) + 12;
    frames[2].n = n;

    /* 3: IPv6 UDP [2001:db8::1]:123 -> [2001:db8::2]:123 */
    p = frames[3].b;
    n = put_eth(p, MAC_B, 0x86dd);
    l4 = put_udp(p + n + 40, 123, 123, "ntp");
    n += put_ipv6(p + n, 17, "2001:db8::1", "2001:db8::2", l4) + l4;
    frames[3].n = n;

    /* 4: ARP request, broadcast: who has 198.51.100.2? tell 192.0.2.1 */
    p = frames[4].b;
    n = put_eth(p, BCAST, 0x0806);
    unsigned char *a = p + n;
    put16(a, 1);
    put16(a + 2, 0x0800);
    a[4] = 6;
    a[5] = 4;
    put16(a + 6, 1);
    memcpy(a + 8, MAC_A, 6);
    inet_pton(AF_INET, "192.0.2.1", a + 14);
    memset(a + 18, 0, 6);
    inet_pton(AF_INET, "198.51.100.2", a + 24);
    n += 28;
    memset(p + n, 0, 60 - n); /* pad to the minimum frame */
    frames[4].n = 60;

    /* 5: 802.1Q VLAN 100, IPv4 UDP 192.0.2.1:5353 -> 198.51.100.53:53 */
    p = frames[5].b;
    n = put_eth(p, MAC_B, 0x8100);
    put16(p + n, 100); /* PCP 0, DEI 0, VID 100 */
    put16(p + n + 2, 0x0800);
    n += 4;
    l4 = put_udp(p + n + 20, 5353, 53, "vlan");
    n += put_ipv4(p + n, 17, "192.0.2.1", "198.51.100.53", l4) + l4;
    frames[5].n = n;
}

static void frame_hdr(int i, struct pcap_pkthdr *h)
{
    h->ts.tv_sec = BASE_SEC + i;
    h->ts.tv_usec = 1000 * (i + 1);
    h->caplen = (bpf_u_int32)frames[i].n;
    h->len = (bpf_u_int32)frames[i].n;
}

/* ------------------------------------------------------------ savefile I/O */

static int write_pcap(const char *path)
{
    pcap_t *dead = pcap_open_dead_with_tstamp_precision(
        DLT_EN10MB, 65535, PCAP_TSTAMP_PRECISION_MICRO);
    if (!dead) {
        FAIL("pcap_open_dead_with_tstamp_precision returned NULL");
        return -1;
    }
    pcap_dumper_t *d = pcap_dump_open(dead, path);
    if (!d) {
        FAIL("pcap_dump_open(%s): %s", path, pcap_geterr(dead));
        pcap_close(dead);
        return -1;
    }
    for (int i = 0; i < NFRAMES; i++) {
        struct pcap_pkthdr h;
        frame_hdr(i, &h);
        pcap_dump((u_char *)d, &h, frames[i].b);
    }
    if (pcap_dump_flush(d) != 0)
        FAIL("pcap_dump_flush failed");
    pcap_dump_close(d);
    pcap_close(dead);
    return 0;
}

static int read_back(const char *path)
{
    char err[PCAP_ERRBUF_SIZE];
    pcap_t *p = pcap_open_offline(path, err);
    if (!p) {
        FAIL("pcap_open_offline(%s): %s", path, err);
        return -1;
    }
    if (pcap_datalink(p) != DLT_EN10MB)
        FAIL("%s: link type %d, not DLT_EN10MB", path, pcap_datalink(p));
    if (pcap_snapshot(p) != 65535)
        FAIL("%s: snapshot length %d, not 65535", path, pcap_snapshot(p));
    if (pcap_major_version(p) != PCAP_VERSION_MAJOR ||
        pcap_minor_version(p) != PCAP_VERSION_MINOR)
        FAIL("%s: savefile version %d.%d", path, pcap_major_version(p),
             pcap_minor_version(p));
    struct pcap_pkthdr *h;
    const u_char *data;
    int i = 0, rc;
    while ((rc = pcap_next_ex(p, &h, &data)) == 1) {
        struct pcap_pkthdr want;
        if (i >= NFRAMES) {
            FAIL("%s: more than %d frames", path, NFRAMES);
            break;
        }
        frame_hdr(i, &want);
        if (h->ts.tv_sec != want.ts.tv_sec || h->ts.tv_usec != want.ts.tv_usec ||
            h->caplen != want.caplen || h->len != want.len)
            FAIL("%s: frame %d header differs (ts %ld.%06ld caplen %u len %u)",
                 path, i, (long)h->ts.tv_sec, (long)h->ts.tv_usec, h->caplen,
                 h->len);
        else if (memcmp(data, frames[i].b, frames[i].n) != 0)
            FAIL("%s: frame %d bytes differ", path, i);
        i++;
    }
    if (rc != PCAP_ERROR_BREAK)
        FAIL("%s: pcap_next_ex ended with %d (%s)", path, rc, pcap_geterr(p));
    if (i != NFRAMES)
        FAIL("%s: read %d frames, wrote %d", path, i, NFRAMES);
    pcap_close(p);
    return 0;
}

/* ----------------------------------------------------------------- filters */

struct ftest {
    const char *expr;
    unsigned want; /* bit i: frame i matches */
};

static const struct ftest filters[] = {
    {"udp port 53", 1u << 0},
    {"tcp dst port 80 and tcp[tcpflags] & tcp-syn != 0", 1u << 1},
    {"icmp[icmptype] == icmp-echo", 1u << 2},
    {"ip6 and udp port 123", 1u << 3},
    {"arp and ether broadcast", 1u << 4},
    {"vlan 100 and udp port 53", 1u << 5},
    {"ip", (1u << 0) | (1u << 1) | (1u << 2)},
    {"udp", (1u << 0) | (1u << 3)},
    {"host 198.51.100.2", (1u << 0) | (1u << 1) | (1u << 2) | (1u << 4)},
    {"src net 192.0.2.0/24 and not arp", (1u << 0) | (1u << 1) | (1u << 2)},
    {"not ip and not ip6", (1u << 4) | (1u << 5)},
    {"ether src 02:00:5e:00:00:01", (1u << NFRAMES) - 1},
    {"ether dst 02:00:5e:00:00:01", 0},
};

static unsigned match_savefile(const char *path, const char *expr, int optimize)
{
    char err[PCAP_ERRBUF_SIZE];
    pcap_t *p = pcap_open_offline(path, err);
    if (!p) {
        FAIL("pcap_open_offline(%s): %s", path, err);
        return ~0u;
    }
    struct bpf_program prog;
    if (pcap_compile(p, &prog, expr, optimize, PCAP_NETMASK_UNKNOWN) != 0) {
        FAIL("pcap_compile(\"%s\", optimize=%d): %s", expr, optimize,
             pcap_geterr(p));
        pcap_close(p);
        return ~0u;
    }
    if (pcap_setfilter(p, &prog) != 0)
        FAIL("pcap_setfilter(\"%s\"): %s", expr, pcap_geterr(p));
    pcap_freecode(&prog);
    unsigned got = 0;
    struct pcap_pkthdr *h;
    const u_char *data;
    while (pcap_next_ex(p, &h, &data) == 1) {
        long i = (long)h->ts.tv_sec - BASE_SEC;
        if (i >= 0 && i < NFRAMES)
            got |= 1u << i;
        else
            got |= 1u << 31;
    }
    pcap_close(p);
    return got;
}

static unsigned match_offline_filter(const char *expr, int optimize)
{
    pcap_t *dead = pcap_open_dead(DLT_EN10MB, 65535);
    struct bpf_program prog;
    if (!dead) {
        FAIL("pcap_open_dead returned NULL");
        return ~0u;
    }
    if (pcap_compile(dead, &prog, expr, optimize, PCAP_NETMASK_UNKNOWN) != 0) {
        FAIL("pcap_compile(\"%s\", optimize=%d) on a dead handle: %s", expr,
             optimize, pcap_geterr(dead));
        pcap_close(dead);
        return ~0u;
    }
    unsigned got = 0;
    for (int i = 0; i < NFRAMES; i++) {
        struct pcap_pkthdr h;
        frame_hdr(i, &h);
        if (pcap_offline_filter(&prog, &h, frames[i].b))
            got |= 1u << i;
    }
    pcap_freecode(&prog);
    pcap_close(dead);
    return got;
}

static void check_filters(const char *path)
{
    size_t nf = sizeof(filters) / sizeof(filters[0]);
    int bad = 0;
    for (size_t k = 0; k < nf; k++) {
        for (int opt = 0; opt <= 1; opt++) {
            unsigned s = match_savefile(path, filters[k].expr, opt);
            unsigned m = match_offline_filter(filters[k].expr, opt);
            if (s != filters[k].want || m != filters[k].want) {
                FAIL("filter \"%s\" (optimize=%d): savefile matched 0x%x, "
                     "pcap_offline_filter 0x%x, want 0x%x",
                     filters[k].expr, opt, s, m, filters[k].want);
                bad++;
            }
        }
    }
    if (!bad)
        OK("%zu filter expressions match the expected frames, with and "
           "without the optimizer, in a savefile and with pcap_offline_filter",
           nf);

    pcap_t *dead = pcap_open_dead(DLT_EN10MB, 65535);
    struct bpf_program prog;
    if (pcap_compile(dead, &prog, "tcp port 80 and and", 1,
                     PCAP_NETMASK_UNKNOWN) == 0) {
        FAIL("pcap_compile accepted \"tcp port 80 and and\"");
        pcap_freecode(&prog);
    } else if (pcap_geterr(dead)[0] == '\0') {
        FAIL("pcap_compile refused \"tcp port 80 and and\" without a message");
    } else {
        OK("pcap_compile refuses \"tcp port 80 and and\": %s",
           pcap_geterr(dead));
    }
    pcap_close(dead);
}

/* ------------------------------------------------------------------ pcapng */

static void put_u32le(FILE *f, uint32_t v)
{
    /* Host byte order: the byte-order magic tells the reader which. */
    fwrite(&v, 4, 1, f);
}

static void check_pcapng(const char *path)
{
    FILE *f = fopen(path, "wb");
    if (!f) {
        FAIL("fopen(%s): %s", path, strerror(errno));
        return;
    }
    const struct frame *fr = &frames[0];
    uint16_t u16;
    int64_t seclen = -1;

    /* Section Header Block */
    put_u32le(f, 0x0A0D0D0A);
    put_u32le(f, 28);
    put_u32le(f, 0x1A2B3C4D);
    u16 = 1;
    fwrite(&u16, 2, 1, f);
    u16 = 0;
    fwrite(&u16, 2, 1, f);
    fwrite(&seclen, 8, 1, f);
    put_u32le(f, 28);

    /* Interface Description Block: Ethernet, snaplen 65535 */
    put_u32le(f, 0x00000001);
    put_u32le(f, 20);
    u16 = 1; /* LINKTYPE_ETHERNET */
    fwrite(&u16, 2, 1, f);
    u16 = 0;
    fwrite(&u16, 2, 1, f);
    put_u32le(f, 65535);
    put_u32le(f, 20);

    /* Enhanced Packet Block: frame 0, microsecond timestamp (the default) */
    uint32_t padded = (uint32_t)((fr->n + 3) & ~(size_t)3);
    uint32_t total = 32 + padded;
    uint64_t ts = (uint64_t)(BASE_SEC + 0) * 1000000u + 1000u;
    put_u32le(f, 0x00000006);
    put_u32le(f, total);
    put_u32le(f, 0);
    put_u32le(f, (uint32_t)(ts >> 32));
    put_u32le(f, (uint32_t)ts);
    put_u32le(f, (uint32_t)fr->n);
    put_u32le(f, (uint32_t)fr->n);
    fwrite(fr->b, 1, fr->n, f);
    static const unsigned char zero[4];
    fwrite(zero, 1, padded - fr->n, f);
    put_u32le(f, total);
    if (fclose(f) != 0) {
        FAIL("writing %s: %s", path, strerror(errno));
        return;
    }

    char err[PCAP_ERRBUF_SIZE];
    pcap_t *p = pcap_open_offline(path, err);
    if (!p) {
        FAIL("pcap_open_offline(%s) (pcapng): %s", path, err);
        return;
    }
    if (pcap_datalink(p) != DLT_EN10MB)
        FAIL("pcapng: link type %d, not DLT_EN10MB", pcap_datalink(p));
    struct bpf_program prog;
    if (pcap_compile(p, &prog, "udp dst port 53", 1, PCAP_NETMASK_UNKNOWN) != 0 ||
        pcap_setfilter(p, &prog) != 0) {
        FAIL("pcapng: filter: %s", pcap_geterr(p));
        pcap_close(p);
        return;
    }
    pcap_freecode(&prog);
    struct pcap_pkthdr *h;
    const u_char *data;
    int rc = pcap_next_ex(p, &h, &data);
    if (rc != 1)
        FAIL("pcapng: pcap_next_ex returned %d (%s)", rc, pcap_geterr(p));
    else if (h->ts.tv_sec != BASE_SEC || h->ts.tv_usec != 1000 ||
             h->caplen != fr->n || memcmp(data, fr->b, fr->n) != 0)
        FAIL("pcapng: the frame read back differs");
    else if ((rc = pcap_next_ex(p, &h, &data)) != PCAP_ERROR_BREAK)
        FAIL("pcapng: expected the end of the file, got %d", rc);
    else
        OK("reads a pcapng section (SHB, IDB, EPB) and filters it");
    pcap_close(p);
}

/* ------------------------------------------------------------------ devices */

/* What pcap_findalldevs says of lo: -1 not listed, 0 down, 1 up. */
static int lo_up = -1;

static void check_devices(void)
{
    char err[PCAP_ERRBUF_SIZE];
    pcap_if_t *devs = NULL;
    if (pcap_findalldevs(&devs, err) != 0) {
        FAIL("pcap_findalldevs: %s", err);
        return;
    }
    /* Only the devices libpcap itself adds are named in the output, not the
     * host's interfaces.  D-Bus and Bluetooth capture would add dbus-system,
     * dbus-session and bluetooth-monitor; they are built out. */
    static const char *const notable[] = {"any", "lo", "nflog", "nfqueue"};
    int seen[4] = {0}, n = 0;
    for (pcap_if_t *d = devs; d; d = d->next) {
        n++;
        for (size_t k = 0; k < 4; k++)
            if (strcmp(d->name, notable[k]) == 0)
                seen[k] = 1;
        if (strcmp(d->name, "lo") == 0) {
            lo_up = (d->flags & PCAP_IF_UP) ? 1 : 0;
            if (!(d->flags & PCAP_IF_LOOPBACK))
                FAIL("pcap_findalldevs does not flag lo as a loopback device "
                     "(flags 0x%x)", d->flags);
        }
        if (strncmp(d->name, "dbus-", 5) == 0 ||
            strncmp(d->name, "bluetooth", 9) == 0)
            FAIL("pcap_findalldevs lists %s, from a capture module that "
                 "should be built out", d->name);
    }
    pcap_freealldevs(devs);
    char have[64] = "";
    for (size_t k = 0; k < 4; k++)
        if (seen[k]) {
            if (have[0])
                strcat(have, ", ");
            strcat(have, notable[k]);
        }
    if (!seen[0])
        FAIL("pcap_findalldevs lists no \"any\" device (%d devices)", n);
    else
        OK("pcap_findalldevs lists %d devices, among them %s", n, have);
}

/* --------------------------------------------------------------------- live */

static double now(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (double)t.tv_sec + (double)t.tv_nsec / 1e9;
}

static void check_live(void)
{
    char err[PCAP_ERRBUF_SIZE];
    if (lo_up != 1) {
        printf("  SKIP: live capture: lo is %s\n",
               lo_up < 0 ? "not listed" : "down");
        return;
    }
    pcap_t *p = pcap_create("lo", err);
    if (!p) {
        printf("  SKIP: live capture: pcap_create(lo): %s\n", err);
        return;
    }
    if (pcap_set_snaplen(p, 2048) != 0 || pcap_set_immediate_mode(p, 1) != 0 ||
        pcap_set_timeout(p, 100) != 0) {
        FAIL("pcap_set_snaplen/immediate_mode/timeout on lo: %s",
             pcap_geterr(p));
        pcap_close(p);
        return;
    }
    int rc = pcap_activate(p);
    if (rc < 0) {
        const char *msg = pcap_geterr(p);
        if (rc == PCAP_ERROR_PERM_DENIED || rc == PCAP_ERROR_NO_SUCH_DEVICE ||
            rc == PCAP_ERROR_IFACE_NOT_UP || rc == PCAP_ERROR_CAPTURE_NOTSUP ||
            strstr(msg, strerror(EAFNOSUPPORT)) || strstr(msg, strerror(EPERM)))
            printf("  SKIP: live capture on lo: %s (%s)\n",
                   pcap_statustostr(rc), msg);
        else
            FAIL("pcap_activate(lo): %s (%s)", pcap_statustostr(rc), msg);
        pcap_close(p);
        return;
    }

    int rx = socket(AF_INET, SOCK_DGRAM, 0);
    int tx = socket(AF_INET, SOCK_DGRAM, 0);
    struct sockaddr_in sa;
    socklen_t salen = sizeof(sa);
    memset(&sa, 0, sizeof(sa));
    sa.sin_family = AF_INET;
    sa.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    if (rx < 0 || tx < 0 || bind(rx, (struct sockaddr *)&sa, sizeof(sa)) != 0 ||
        getsockname(rx, (struct sockaddr *)&sa, &salen) != 0) {
        FAIL("a UDP socket on 127.0.0.1: %s", strerror(errno));
        goto out;
    }
    unsigned port = ntohs(sa.sin_port);
    char expr[96], payload[64];
    snprintf(expr, sizeof(expr), "udp and dst host 127.0.0.1 and dst port %u",
             port);
    snprintf(payload, sizeof(payload), "cvcpkg-libpcap-check-%ld",
             (long)getpid());
    struct bpf_program prog;
    if (pcap_compile(p, &prog, expr, 1, PCAP_NETMASK_UNKNOWN) != 0 ||
        pcap_setfilter(p, &prog) != 0) {
        FAIL("live filter \"%s\": %s", expr, pcap_geterr(p));
        goto out;
    }
    pcap_freecode(&prog);
    if (sendto(tx, payload, strlen(payload), 0, (struct sockaddr *)&sa,
               sizeof(sa)) < 0) {
        FAIL("sendto 127.0.0.1:%u: %s", port, strerror(errno));
        goto out;
    }
    int seen = 0;
    double deadline = now() + 5.0;
    while (!seen && now() < deadline) {
        struct pcap_pkthdr *h;
        const u_char *data;
        rc = pcap_next_ex(p, &h, &data);
        if (rc < 0) {
            FAIL("live pcap_next_ex: %s", pcap_geterr(p));
            goto out;
        }
        if (rc == 1 && h->caplen >= strlen(payload) &&
            memmem(data, h->caplen, payload, strlen(payload)))
            seen = 1;
    }
    if (!seen)
        FAIL("no captured datagram to 127.0.0.1:%u within 5 s", port);
    else
        OK("captured its own UDP datagram to 127.0.0.1:%u on lo (%s)", port,
           pcap_datalink_val_to_name(pcap_datalink(p)));
out:
    if (rx >= 0)
        close(rx);
    if (tx >= 0)
        close(tx);
    pcap_close(p);
}

/* --------------------------------------------------------------------- main */

int main(int argc, char **argv)
{
    if (argc != 3) {
        fprintf(stderr, "usage: %s WORKDIR VERSION\n", argv[0]);
        return 2;
    }
    const char *dir = argv[1], *version = argv[2];
    char err[PCAP_ERRBUF_SIZE];
    char want[64], pcap_path[4096], ng_path[4096];

    if (pcap_init(PCAP_CHAR_ENC_UTF_8, err) != 0)
        FAIL("pcap_init: %s", err);

    const char *v = pcap_lib_version();
    snprintf(want, sizeof(want), "libpcap version %s", version);
    if (strncmp(v, want, strlen(want)) != 0 ||
        (v[strlen(want)] != '\0' && v[strlen(want)] != ' '))
        FAIL("pcap_lib_version() is \"%s\", not %s", v, want);
    else
        OK("%s", v);

    if (pcap_datalink_name_to_val("EN10MB") != DLT_EN10MB ||
        strcmp(pcap_datalink_val_to_name(DLT_EN10MB), "EN10MB") != 0 ||
        pcap_datalink_name_to_val("LINUX_SLL2") != DLT_LINUX_SLL2)
        FAIL("DLT name lookups");
    else
        OK("DLT names: EN10MB = %d (%s), LINUX_SLL2 = %d", DLT_EN10MB,
           pcap_datalink_val_to_description(DLT_EN10MB), DLT_LINUX_SLL2);

    build_frames();
    snprintf(pcap_path, sizeof(pcap_path), "%s/frames.pcap", dir);
    snprintf(ng_path, sizeof(ng_path), "%s/frame.pcapng", dir);
    if (write_pcap(pcap_path) == 0 && read_back(pcap_path) == 0 && !failures)
        OK("wrote %d frames to a pcap savefile and read them back unchanged",
           NFRAMES);
    check_filters(pcap_path);
    check_pcapng(ng_path);
    check_devices();
    check_live();

    if (failures) {
        fprintf(stderr, "%d check(s) failed\n", failures);
        return 1;
    }
    return 0;
}
