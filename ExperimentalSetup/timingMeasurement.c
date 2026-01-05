#define _GNU_SOURCE
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sched.h>
#include <unistd.h>
#include <inttypes.h>
#include <errno.h>

#if defined(__linux__)
#include <sys/mman.h>
#endif

/* For dl_iterate_phdr() + ELF program headers (used to locate TinyAES sbox without patching vendor code) */
#include <link.h>
#include <elf.h>

/* ============================================================
 *  Select exactly ONE target at compile time:
 *    -DTARGET_TINYAES
 *    -DTARGET_BEARSSL
 *    -DTARGET_OPENSSL
 * ============================================================ */
#if (defined(TARGET_TINYAES) + defined(TARGET_BEARSSL) + defined(TARGET_OPENSSL)) != 1
#error "Define exactly one of TARGET_TINYAES / TARGET_BEARSSL / TARGET_OPENSSL at compile time."
#endif

#if defined(TARGET_TINYAES)
  #define LIBNAME "TinyAES"
  #include "tiny-AES-c/aes.h"
#endif

#if defined(TARGET_BEARSSL)
  #define LIBNAME "BearSSL"
  #include "inner.h"

  typedef struct {
      unsigned num_rounds;
      uint64_t sk_exp[120];
  } bearssl_ct64_ecb_ctx;

  static void bearssl_ct64_ecb_init(bearssl_ct64_ecb_ctx *ctx,
                                    const uint8_t key[16], size_t key_len)
  {
      uint64_t comp_skey[60];
      ctx->num_rounds = br_aes_ct64_keysched(comp_skey, key, key_len);
      br_aes_ct64_skey_expand(ctx->sk_exp, ctx->num_rounds, comp_skey);
  }

  static inline void bearssl_ct64_ecb_encrypt_1block(const bearssl_ct64_ecb_ctx *ctx,
                                                     uint8_t block[16])
  {
      uint32_t w[16];
      uint32_t a0 = br_dec32le(block + 0);
      uint32_t a1 = br_dec32le(block + 4);
      uint32_t a2 = br_dec32le(block + 8);
      uint32_t a3 = br_dec32le(block + 12);

      for (int k = 0; k < 4; k++) {
          w[k*4 + 0] = a0;
          w[k*4 + 1] = a1;
          w[k*4 + 2] = a2;
          w[k*4 + 3] = a3;
      }

      uint64_t q[8];
      br_aes_ct64_interleave_in(&q[0], &q[4], w);
      br_aes_ct64_ortho(q);
      br_aes_ct64_bitslice_encrypt(ctx->num_rounds, ctx->sk_exp, q);
      br_aes_ct64_ortho(q);

      for (int i = 0; i < 4; i++) {
          br_aes_ct64_interleave_out(w + (i << 2), q[i], q[i + 4]);
      }

      br_enc32le(block + 0,  w[0]);
      br_enc32le(block + 4,  w[1]);
      br_enc32le(block + 8,  w[2]);
      br_enc32le(block + 12, w[3]);
  }
#endif

#if defined(TARGET_OPENSSL)
  #define LIBNAME "OpenSSL"
  #include <openssl/aes.h>
#endif

/* ============================================================
 *  rdtsc helpers (x86/x86_64 only)
 * ============================================================ */
#if defined(__x86_64__) || defined(__i386__)
static inline uint64_t rdtsc_start(void) {
    unsigned int lo, hi;
    asm volatile ("cpuid\n\t"
                  "rdtsc\n\t"
                  : "=a"(lo), "=d"(hi)
                  :
                  : "%rbx", "%rcx");
    return ((uint64_t)hi << 32) | lo;
}

static inline uint64_t rdtsc_end(void) {
    unsigned int lo, hi;
    asm volatile ("rdtscp\n\t"
                  "mov %%eax, %0\n\t"
                  "mov %%edx, %1\n\t"
                  "cpuid\n\t"
                  : "=r"(lo), "=r"(hi)
                  :
                  : "%rax","%rbx","%rcx","%rdx");
    return ((uint64_t)hi << 32) | lo;
}

static inline void clflush_line(const void *p) {
    asm volatile("clflush (%0)" :: "r"(p) : "memory");
}
#else
#error "This harness requires x86/x86_64 (rdtsc/rdtscp/clflush)."
#endif

/* ============================================================
 *  misc helpers
 * ============================================================ */
static int hw_byte(uint8_t x) {
    int c = 0;
    for (int i = 0; i < 8; i++) c += (x >> i) & 1;
    return c;
}

static int hw_block16(const uint8_t b[16]) {
    int c = 0;
    for (int j = 0; j < 16; j++) c += hw_byte(b[j]);
    return c;
}

static void print_hex16(const uint8_t x[16]) {
    for (int i = 0; i < 16; i++) printf("%02x", x[i]);
}

/* CPUID AES-NI check: leaf=1, ECX bit 25 */
static int cpu_has_aesni(void) {
#if defined(__x86_64__) || defined(__i386__)
    unsigned int eax, ebx, ecx, edx;
    eax = 1;
    asm volatile("cpuid"
                 : "+a"(eax), "=b"(ebx), "=c"(ecx), "=d"(edx));
    return (ecx & (1u << 25)) != 0;
#else
    return 0;
#endif
}

/* ============================================================
 *  Change #1: randomized order for pt[0] in mode 1 (anti-drift)
 *  IMPORTANT: do NOT consume rand() used for key/plaintexts.
 * ============================================================ */
static inline uint32_t xorshift32(uint32_t *s) {
    uint32_t x = *s;
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    *s = x;
    return x;
}

static void shuffle_perm_u8(uint8_t perm[256], uint32_t *state) {
    for (int i = 0; i < 256; i++) perm[i] = (uint8_t)i;
    for (int i = 255; i > 0; i--) {
        uint32_t r = xorshift32(state);
        int j = (int)(r % (uint32_t)(i + 1));
        uint8_t t = perm[i];
        perm[i] = perm[j];
        perm[j] = t;
    }
}

/* ============================================================
 *  Optional eviction buffer (OFF by default)
 * ============================================================ */
static void evict_cache_lines(const uint8_t *buf, size_t sz, volatile uint8_t *sink) {
    const size_t stride = 64;
    for (size_t i = 0; i < sz; i += stride) {
        *sink ^= buf[i];
    }
    asm volatile("" ::: "memory");
}

/* ============================================================
 *  TinyAES cache experiment WITHOUT patching vendor code:
 *  Locate the static sbox[256] in the main executable at runtime.
 * ============================================================ */
#if defined(TARGET_TINYAES)

static uint8_t gf_mul(uint8_t a, uint8_t b) {
    uint8_t p = 0;
    for (int i = 0; i < 8; i++) {
        if (b & 1) p ^= a;
        uint8_t hi = a & 0x80;
        a <<= 1;
        if (hi) a ^= 0x1B;
        b >>= 1;
    }
    return p;
}

static uint8_t gf_pow(uint8_t a, uint8_t e) {
    uint8_t r = 1;
    while (e) {
        if (e & 1) r = gf_mul(r, a);
        a = gf_mul(a, a);
        e >>= 1;
    }
    return r;
}

static uint8_t gf_inv(uint8_t a) {
    if (a == 0) return 0;
    return gf_pow(a, 254);
}

static uint8_t rotl8(uint8_t x, unsigned r) {
    return (uint8_t)((x << r) | (x >> (8 - r)));
}

static void build_aes_sbox(uint8_t out[256]) {
    for (int i = 0; i < 256; i++) {
        uint8_t x = gf_inv((uint8_t)i);
        uint8_t y = (uint8_t)(x ^ rotl8(x, 1) ^ rotl8(x, 2) ^ rotl8(x, 3) ^ rotl8(x, 4) ^ 0x63);
        out[i] = y;
    }
}

struct sbox_scan_ctx {
    const uint8_t *needle;
    size_t needle_len;
    const uint8_t *found;
};

static const uint8_t *memmem_simple(const uint8_t *hay, size_t hay_len,
                                    const uint8_t *needle, size_t needle_len)
{
    if (needle_len == 0 || hay_len < needle_len) return NULL;
    for (size_t i = 0; i + needle_len <= hay_len; i++) {
        if (hay[i] == needle[0] && memcmp(hay + i, needle, needle_len) == 0) {
            return hay + i;
        }
    }
    return NULL;
}

static int dl_iter_cb(struct dl_phdr_info *info, size_t size, void *data) {
    (void)size;
    struct sbox_scan_ctx *ctx = (struct sbox_scan_ctx*)data;

    /* main executable has empty dlpi_name */
    if (info->dlpi_name && info->dlpi_name[0] != '\0') return 0;

    for (int i = 0; i < info->dlpi_phnum; i++) {
        const ElfW(Phdr) *ph = &info->dlpi_phdr[i];
        if (ph->p_type != PT_LOAD) continue;

        /* read-only segment: readable, not writable */
        if (!(ph->p_flags & PF_R)) continue;
        if (ph->p_flags & PF_W) continue;

        const uint8_t *seg = (const uint8_t *)(info->dlpi_addr + ph->p_vaddr);
        size_t segsz = (size_t)ph->p_memsz;

        const uint8_t *hit = memmem_simple(seg, segsz, ctx->needle, ctx->needle_len);
        if (hit) {
            ctx->found = hit;
            return 1; /* stop */
        }
    }
    return 0;
}

static const uint8_t *locate_tinyaes_sbox(void) {
    static uint8_t sbox_pat[256];
    build_aes_sbox(sbox_pat);

    struct sbox_scan_ctx ctx;
    ctx.needle = sbox_pat;
    ctx.needle_len = 256;
    ctx.found = NULL;

    dl_iterate_phdr(dl_iter_cb, &ctx);
    return ctx.found;
}

static uint64_t reload_time_one(const uint8_t *p, volatile uint8_t *sink) {
    uint64_t t0 = rdtsc_start();
    *sink ^= *p;
    uint64_t t1 = rdtsc_end();
    return (t1 - t0);
}

#endif /* TARGET_TINYAES */

/* ============================================================
 *  usage
 * ============================================================ */
static void usage(const char *prog) {
    fprintf(stderr,
        "Usage: %s [N] [K] [SEED] [CORE] [EVICT_MB] [CACHE_PROBE]\n"
        "  N           samples per mode (default 102400)\n"
        "  K           encryptions per sample averaged (default 1)\n"
        "  SEED        srand seed; same seed => same key/plaintexts (default 42)\n"
        "  CORE        pin to CPU core (default 0)\n"
        "  EVICT_MB    eviction buffer MB (default 0 = disabled)\n"
        "  CACHE_PROBE 0/1 (default 0). If 1 and TinyAES: also write cache_TinyAES_mode*.csv\n",
        prog);
}

/* ============================================================
 *  main
 * ============================================================ */
int main(int argc, char *argv[]) {
    int N = 102400;
    int K = 1;
    unsigned seed = 42;
    int core = 0;
    size_t evict_mb = 0;
    int cache_probe = 0;

    if (argc >= 2 && (!strcmp(argv[1], "-h") || !strcmp(argv[1], "--help"))) {
        usage(argv[0]);
        return 0;
    }

    if (argc >= 2) N = atoi(argv[1]);
    if (argc >= 3) K = atoi(argv[2]);
    if (argc >= 4) seed = (unsigned)strtoul(argv[3], NULL, 10);
    if (argc >= 5) core = atoi(argv[4]);
    if (argc >= 6) evict_mb = (size_t)strtoul(argv[5], NULL, 10);
    if (argc >= 7) cache_probe = atoi(argv[6]) ? 1 : 0;

    if (N <= 0) N = 102400;
    if (K <= 0) K = 1;
    if (core < 0) core = 0;

    /* Pin to a core */
    cpu_set_t set;
    CPU_ZERO(&set);
    CPU_SET(core, &set);
    if (sched_setaffinity(0, sizeof(set), &set) != 0) {
        perror("sched_setaffinity");
    }

#if defined(__linux__)
    if (mlockall(MCL_CURRENT | MCL_FUTURE) != 0) {
        fprintf(stderr, "mlockall failed: %s\n", strerror(errno));
    } else {
        printf("mlockall: OK\n");
    }
#endif

    /* rand() is used for key + tmp[] generation */
    srand(seed);

    /* Fixed key derived from seed */
    uint8_t key[16];
    for (int i = 0; i < 16; i++) key[i] = (uint8_t)(rand() & 0xFF);
    const uint8_t key0 = key[0];

    /* Optional eviction buffer */
    uint8_t *evict_buf = NULL;
    size_t evict_sz = evict_mb * 1024u * 1024u;
    if (evict_sz > 0) {
        void *p = NULL;
        if (posix_memalign(&p, 64, evict_sz) != 0) {
            fprintf(stderr, "posix_memalign failed for eviction buffer (%zu bytes)\n", evict_sz);
            return 1;
        }
        evict_buf = (uint8_t*)p;
        memset(evict_buf, 0xA5, evict_sz);
    }

    printf("=== AES Timing Experiment Metadata ===\n");
    printf("LIB=%s\n", LIBNAME);
    printf("N=%d, K=%d, SEED=%u\n", N, K, seed);
    printf("CPU affinity: core %d (requested)\n", core);
    printf("AES-NI supported by CPU (CPUID): %s\n", cpu_has_aesni() ? "YES" : "NO");
    printf("Eviction buffer: %zu MB (%s)\n", evict_mb, (evict_sz ? "ENABLED" : "DISABLED"));
    printf("Cache probe: %s\n", cache_probe ? "ON" : "OFF");
    printf("Fixed AES key: ");
    print_hex16(key);
    printf("\n");
    printf("AES operation: ECB encrypt 1 block\n");
#if defined(TARGET_BEARSSL)
    printf("BearSSL: ct64 bitslice via internal inner.h\n");
#elif defined(TARGET_TINYAES)
    printf("TinyAES: tiny-AES-c AES_ECB_encrypt\n");
#elif defined(TARGET_OPENSSL)
    printf("OpenSSL: AES_encrypt (low-level; uses AES-NI when available)\n");
#endif
    printf("Mode 1 first-byte order: shuffled permutation (reshuffled every 256 samples)\n");
    printf("======================================\n\n");

    /* Initialize chosen implementation */
#if defined(TARGET_TINYAES)
    struct AES_ctx tiny_ctx;
    AES_init_ctx(&tiny_ctx, key);
    const uint8_t *sbox = NULL;
    if (cache_probe) {
        sbox = locate_tinyaes_sbox();
        if (!sbox) {
            fprintf(stderr, "ERROR: could not locate TinyAES sbox[] in main executable memory.\n");
            fprintf(stderr, "If this happens, compile the TinyAES executable without PIE (-fno-pie -no-pie).\n");
            free(evict_buf);
            return 1;
        }
        printf("TinyAES sbox located at %p (runtime scan; no vendor patch)\n", (void*)sbox);
    }
#endif

#if defined(TARGET_BEARSSL)
    bearssl_ct64_ecb_ctx br_ecb;
    bearssl_ct64_ecb_init(&br_ecb, key, 16);
#endif

#if defined(TARGET_OPENSSL)
    AES_KEY aes_key;
    if (AES_set_encrypt_key(key, 128, &aes_key) != 0) {
        fprintf(stderr, "AES_set_encrypt_key failed\n");
        free(evict_buf);
        return 1;
    }
#endif

    /* Buffers */
    uint8_t pt[16], ct[16], tmp[16];
    volatile uint8_t sink = 0;

    /* Warm-up */
    memset(pt, 0, 16);
    for (int warm = 0; warm < 5000; warm++) {
#if defined(TARGET_TINYAES)
        memcpy(ct, pt, 16);
        AES_ECB_encrypt(&tiny_ctx, ct);
        sink ^= ct[0];
#elif defined(TARGET_BEARSSL)
        memcpy(ct, pt, 16);
        bearssl_ct64_ecb_encrypt_1block(&br_ecb, ct);
        sink ^= ct[0];
#elif defined(TARGET_OPENSSL)
        uint8_t out[16];
        AES_encrypt(pt, out, &aes_key);
        sink ^= out[0];
#endif
    }

    /* Mode-1 permutation state (Change #1) */
    uint8_t perm[256];
    uint32_t perm_state = (uint32_t)seed ^ 0x9e3779b9u ^ 0xA5A5A5A5u;
    shuffle_perm_u8(perm, &perm_state);

    /* mode: 0=random plaintext, 1=pt[0] shuffled, 2=all-zero */
    for (int mode = 0; mode < 3; mode++) {
        if (mode == 0) printf("Mode 0: random plaintext\n");
        if (mode == 1) printf("Mode 1: pt[0] uses shuffled 0..255 (reshuffled per 256)\n");
        if (mode == 2) printf("Mode 2: all-zero plaintext\n");

        char filename[128];
        snprintf(filename, sizeof(filename), "timing_%s_mode%d.csv", LIBNAME, mode);

        FILE *f = fopen(filename, "w");
        if (!f) {
            perror("fopen");
            free(evict_buf);
            return 1;
        }

        fprintf(f, "# %s aes timing data\n", LIBNAME);
        fprintf(f, "# mode=%d, N=%d, K=%d, seed=%u, core=%d, evict_mb=%zu, cache_probe=%d\n",
                mode, N, K, seed, core, evict_mb, cache_probe);
        fprintf(f, "# fixed_key=");
        for (int i = 0; i < 16; i++) fprintf(f, "%02x", key[i]);
        fprintf(f, "\n");

        /* IMPORTANT: keep columns expected by Encryption.py */
        fprintf(f, "run_id,mode,first_byte,hw_first,hw_plain,xor_key0,bucket16_xor_key0,cycles\n");

        FILE *fcache = NULL;
#if defined(TARGET_TINYAES)
        if (cache_probe) {
            char cfn[128];
            snprintf(cfn, sizeof(cfn), "cache_%s_mode%d.csv", LIBNAME, mode);
            fcache = fopen(cfn, "w");
            if (!fcache) {
                perror("fopen cache");
                fclose(f);
                free(evict_buf);
                return 1;
            }
            fprintf(fcache, "# Flush+Reload probe on TinyAES S-box cache lines (0,64,128,192)\n");
            fprintf(fcache, "# mode=%d, N=%d, seed=%u, core=%d\n", mode, N, seed, core);
            fprintf(fcache, "run_id,mode,first_byte,xor_key0,line0_t,line1_t,line2_t,line3_t,chosen_line\n");
        }
#endif

        uint64_t min_cycles = UINT64_MAX, max_cycles = 0;
        long double sum_cycles = 0.0;

        for (int i = 0; i < N; i++) {
            /* Always generate random tmp[] so mode definitions differ only where intended */
            for (int j = 0; j < 16; j++) tmp[j] = (uint8_t)(rand() & 0xFF);

            if (mode == 0) {
                memcpy(pt, tmp, 16);
            } else if (mode == 1) {
                if ((i & 0xFF) == 0) shuffle_perm_u8(perm, &perm_state);
                pt[0] = perm[(uint8_t)(i & 0xFF)];
                memcpy(pt + 1, tmp + 1, 15);
            } else {
                memset(pt, 0x00, 16);
            }

            uint8_t first = pt[0];
            int hw_first = hw_byte(first);
            int hw_all   = hw_block16(pt);

            uint8_t xor_key0 = (uint8_t)(first ^ key0);
            uint8_t bucket16_xor_key0 = (uint8_t)(xor_key0 >> 4); /* 0..15 */

            /* Optional eviction OUTSIDE timing */
            if (evict_buf && evict_sz) {
                evict_cache_lines(evict_buf, evict_sz, &sink);
            }

#if defined(TARGET_TINYAES)
            if (cache_probe && fcache) {
                /* Flush 4 cache lines of the sbox, run one encrypt, then reload timing */
                clflush_line(sbox + 0);
                clflush_line(sbox + 64);
                clflush_line(sbox + 128);
                clflush_line(sbox + 192);
                asm volatile("mfence" ::: "memory");

                memcpy(ct, pt, 16);
                AES_ECB_encrypt(&tiny_ctx, ct);

                uint64_t t0 = reload_time_one(sbox + 0,   &sink);
                uint64_t t1 = reload_time_one(sbox + 64,  &sink);
                uint64_t t2 = reload_time_one(sbox + 128, &sink);
                uint64_t t3 = reload_time_one(sbox + 192, &sink);

                int chosen = 0;
                uint64_t best = t0;
                if (t1 < best) { best = t1; chosen = 1; }
                if (t2 < best) { best = t2; chosen = 2; }
                if (t3 < best) { best = t3; chosen = 3; }

                fprintf(fcache, "%d,%d,%u,%u,%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",%d\n",
                        i, mode, (unsigned)first, (unsigned)xor_key0, t0, t1, t2, t3, chosen);
            }
#endif

            /* Timing measurement (kept intact; K encryptions averaged) */
            uint64_t start = rdtsc_start();

            for (int rep = 0; rep < K; rep++) {
#if defined(TARGET_TINYAES)
                memcpy(ct, pt, 16);
                AES_ECB_encrypt(&tiny_ctx, ct);
                sink ^= ct[0];
#elif defined(TARGET_BEARSSL)
                memcpy(ct, pt, 16);
                bearssl_ct64_ecb_encrypt_1block(&br_ecb, ct);
                sink ^= ct[0];
#elif defined(TARGET_OPENSSL)
                uint8_t out[16];
                AES_encrypt(pt, out, &aes_key);
                sink ^= out[0];
#endif
            }

            uint64_t end = rdtsc_end();
            uint64_t cycles = (end - start) / (uint64_t)K;

            sum_cycles += (long double)cycles;
            if (cycles < min_cycles) min_cycles = cycles;
            if (cycles > max_cycles) max_cycles = cycles;

            fprintf(f, "%d,%d,%u,%d,%d,%u,%u,%" PRIu64 "\n",
                    i, mode,
                    (unsigned)first,
                    hw_first,
                    hw_all,
                    (unsigned)xor_key0,
                    (unsigned)bucket16_xor_key0,
                    cycles);
        }

        fclose(f);
#if defined(TARGET_TINYAES)
        if (fcache) fclose(fcache);
#endif

        printf("  wrote %s\n", filename);
        printf("  cycles per block: min=%" PRIu64 " max=%" PRIu64 " avg=%.2Lf\n\n",
               min_cycles, max_cycles, (sum_cycles / (long double)N));
    }

    (void)sink;
    free(evict_buf);
    printf("Done. CSV files created for %s.\n", LIBNAME);
    return 0;
}
