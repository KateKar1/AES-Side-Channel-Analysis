


// #define _GNU_SOURCE
// #include <stdio.h>
// #include <stdint.h>
// #include <stdlib.h>
// #include <time.h>
// #include <string.h>
// #include <sched.h>
// #include <unistd.h>
// #include <inttypes.h>

// #include "tiny-AES-c/aes.h"

// /*
//  * IMPORTANT:
//  * We use BearSSL *internal* APIs to get raw AES-ECB block encryption for ct64,
//  * because this BearSSL version does not expose a public ECB/block-cipher API.
//  *
//  * You must compile with: -I BearSSL/src (so "inner.h" is found)
//  */
// #include "inner.h"

// /* read cycle counter (start) */
// static inline uint64_t rdtsc_start(void) {
//     unsigned int lo, hi;
//     asm volatile ("cpuid\n\t"
//                   "rdtsc\n\t"
//                   : "=a"(lo), "=d"(hi)
//                   :: "%rbx", "%rcx");
//     return ((uint64_t)hi << 32) | lo;
// }

// /* read cycle counter (end) */
// static inline uint64_t rdtsc_end(void) {
//     unsigned int lo, hi;
//     asm volatile ("rdtscp\n\t"
//                   "mov %%eax, %0\n\t"
//                   "mov %%edx, %1\n\t"
//                   "cpuid\n\t"
//                   : "=r"(lo), "=r"(hi)
//                   :: "%rax","%rbx","%rcx","%rdx");
//     return ((uint64_t)hi << 32) | lo;
// }

// /* hamming weight of a byte */
// static int hw_byte(uint8_t x) {
//     int c = 0;
//     for (int i = 0; i < 8; i++) c += (x >> i) & 1;
//     return c;
// }

// /* hamming weight of 16-byte block */
// static int hw_block16(const uint8_t b[16]) {
//     int c = 0;
//     for (int j = 0; j < 16; j++) c += hw_byte(b[j]);
//     return c;
// }

// static void print_hex16(const uint8_t x[16]) {
//     for (int i = 0; i < 16; i++) printf("%02x", x[i]);
// }

// /* ---- BearSSL ct64 ECB wrapper (internal) ----
//  * ct64 bitslice encrypt processes 4 blocks in parallel (64 bytes).
//  * For ECB(1 block), we replicate the same block 4 times and return block0.
//  */
// typedef struct {
//     unsigned num_rounds;
//     uint64_t sk_exp[120];   /* expanded key schedule (size used by BearSSL ct64 code) */
// } bearssl_ct64_ecb_ctx;

// static void bearssl_ct64_ecb_init(bearssl_ct64_ecb_ctx *ctx,
//                                  const uint8_t key[16], size_t key_len)
// {
//     uint64_t comp_skey[60]; /* compressed schedule (ct64 uses up to 60 u64 words) */
//     ctx->num_rounds = br_aes_ct64_keysched(comp_skey, key, key_len);
//     br_aes_ct64_skey_expand(ctx->sk_exp, ctx->num_rounds, comp_skey);
// }

// static inline void bearssl_ct64_ecb_encrypt_1block(const bearssl_ct64_ecb_ctx *ctx,
//                                                   uint8_t block[16])
// {
//     uint32_t w[16];
//     uint32_t a0 = br_dec32le(block + 0);
//     uint32_t a1 = br_dec32le(block + 4);
//     uint32_t a2 = br_dec32le(block + 8);
//     uint32_t a3 = br_dec32le(block + 12);

//     /* replicate block into 4 blocks */
//     for (int k = 0; k < 4; k++) {
//         w[k*4 + 0] = a0;
//         w[k*4 + 1] = a1;
//         w[k*4 + 2] = a2;
//         w[k*4 + 3] = a3;
//     }

//     uint64_t q[8];

//     /* pack 4 blocks -> bitsliced state */
//     br_aes_ct64_interleave_in(&q[0], &q[4], w);
//     br_aes_ct64_ortho(q);

//     /* encrypt */
//     br_aes_ct64_bitslice_encrypt(ctx->num_rounds, ctx->sk_exp, q);

//     /* unpack */
//     br_aes_ct64_ortho(q);
//     for (int i = 0; i < 4; i++) {
//         br_aes_ct64_interleave_out(w + (i << 2), q[i], q[i + 4]);
//     }

//     /* write back only block0 */
//     br_enc32le(block + 0,  w[0]);
//     br_enc32le(block + 4,  w[1]);
//     br_enc32le(block + 8,  w[2]);
//     br_enc32le(block + 12, w[3]);
// }

// int main(int argc, char *argv[]) {
//     int N = 10000;          /* number of samples */
//     const int K = 1;        /* encryptions per sample */
//     const int BYTES = 16;

//     if (argc >= 2) N = atoi(argv[1]);

//     /* pin process to core 0 */
//     cpu_set_t set;
//     CPU_ZERO(&set);
//     CPU_SET(0, &set);
//     if (sched_setaffinity(0, sizeof(set), &set) != 0) {
//         perror("sched_setaffinity");
//     }

//     srand(42); /* fixed seed for repeatability */

//     /* generate ONE fixed random key (used for all measurements) */
//     uint8_t key[16];
//     for (int i = 0; i < 16; i++) key[i] = (uint8_t)(rand() & 0xFF);

//     /* print metadata */
//     printf("=== AES Timing Experiment Metadata ===\n");
//     printf("N=%d, K=%d\n", N, K);
//     printf("CPU affinity: core 0 (requested)\n");
//     printf("Fixed AES key: ");
//     print_hex16(key);
//     printf("\n");
//     printf("AES operation: ECB encrypt 1 block for BOTH implementations\n");
//     printf("BearSSL ECB: implemented via internal ct64 bitslice (inner.h)\n");
//     printf("======================================\n\n");

//     uint8_t pt[16], ct[16];

//     /* init both aes contexts once with the fixed key */
//     struct AES_ctx tiny_ctx;
//     AES_init_ctx(&tiny_ctx, key);

//     bearssl_ct64_ecb_ctx br_ecb;
//     bearssl_ct64_ecb_init(&br_ecb, key, 16);

//     /* warm-up */
//     memset(pt, 0, BYTES);
//     memset(ct, 0, BYTES);
//     for (int warm = 0; warm < 2000; warm++) {
//         memcpy(ct, pt, BYTES);
//         AES_ECB_encrypt(&tiny_ctx, ct);

//         memcpy(ct, pt, BYTES);
//         bearssl_ct64_ecb_encrypt_1block(&br_ecb, ct);
//     }

//     /* lib loop: 0=TinyAES, 1=BearSSL */
//     for (int lib = 0; lib < 2; lib++) {
//         const char *libname = (lib == 0) ? "TinyAES" : "BearSSL";
//         printf("Library: %s\n", libname);

//         /* modes: 0=random, 1=pt[0] cycles 0..255 + others random, 2=all zero */
//         for (int mode = 0; mode < 3; mode++) {

//             if (mode == 0) printf("  Mode 0: random plaintext\n");
//             if (mode == 1) printf("  Mode 1: pt[0] cycles 0..255, others random\n");
//             if (mode == 2) printf("  Mode 2: all-zero plaintext\n");

//             char filename[128];
//             snprintf(filename, sizeof(filename),
//                      "timing_%s_mode%d.csv", libname, mode);

//             FILE *f = fopen(filename, "w");
//             if (!f) {
//                 perror("fopen");
//                 return 1;
//             }

//             fprintf(f, "# %s aes timing data\n", libname);
//             fprintf(f, "# mode=%d, N=%d, K=%d\n", mode, N, K);
//             fprintf(f, "# fixed_key=");
//             for (int i = 0; i < 16; i++) fprintf(f, "%02x", key[i]);
//             fprintf(f, "\n");
//             fprintf(f, "# AES operation: ECB encrypt 1 block\n");
//             fprintf(f, "run_id,mode,first_byte,hw_first,hw_plain,cycles\n");

//             uint64_t min_cycles = UINT64_MAX;
//             uint64_t max_cycles = 0;
//             uint64_t sum_cycles = 0;

//             for (int i = 0; i < N; i++) {

//                 if (mode == 0) {
//                     for (int j = 0; j < BYTES; j++)
//                         pt[j] = (uint8_t)(rand() & 0xFF);
//                 } else if (mode == 1) {
//                     pt[0] = (uint8_t)(i & 0xFF);
//                     for (int j = 1; j < BYTES; j++)
//                         pt[j] = (uint8_t)(rand() & 0xFF);
//                 } else {
//                     memset(pt, 0x00, BYTES);
//                 }

//                 uint8_t first = pt[0];
//                 int hw_first = hw_byte(first);
//                 int hw_all   = hw_block16(pt);

//                 memcpy(ct, pt, BYTES);

//                 uint64_t start = rdtsc_start();

//                 if (lib == 0) {
//                     AES_ECB_encrypt(&tiny_ctx, ct);
//                 } else {
//                     bearssl_ct64_ecb_encrypt_1block(&br_ecb, ct);
//                 }

//                 uint64_t end = rdtsc_end();
//                 uint64_t cycles = (end - start) / (uint64_t)K;

//                 sum_cycles += cycles;
//                 if (cycles < min_cycles) min_cycles = cycles;
//                 if (cycles > max_cycles) max_cycles = cycles;

//                 fprintf(f, "%d,%d,%u,%d,%d,%" PRIu64 "\n",
//                         i, mode, (unsigned)first, hw_first, hw_all, cycles);
//             }

//             fclose(f);

//             printf("    wrote %s\n", filename);
//             printf("    cycles: min=%" PRIu64 " max=%" PRIu64 " avg=%.2f\n\n",
//                    min_cycles, max_cycles, (double)sum_cycles / (double)N);
//         }
//     }

//     printf("Done. CSV files created for TinyAES and BearSSL.\n");
//     return 0;
// }


#define _GNU_SOURCE
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include <time.h>
#include <string.h>
#include <sched.h>
#include <unistd.h>
#include <inttypes.h>

#include "tiny-AES-c/aes.h"

/*
 * IMPORTANT:
 * We use BearSSL *internal* APIs to get raw AES-ECB block encryption for ct64,
 * because this BearSSL version does not expose a public ECB/block-cipher API.
 *
 * You must compile with: -I BearSSL/src (so "inner.h" is found)
 */
#include "inner.h"

/* read cycle counter (start) */
static inline uint64_t rdtsc_start(void) {
    unsigned int lo, hi;
    asm volatile ("cpuid\n\t"
                  "rdtsc\n\t"
                  : "=a"(lo), "=d"(hi)
                  :: "%rbx", "%rcx");
    return ((uint64_t)hi << 32) | lo;
}

/* read cycle counter (end) */
static inline uint64_t rdtsc_end(void) {
    unsigned int lo, hi;
    asm volatile ("rdtscp\n\t"
                  "mov %%eax, %0\n\t"
                  "mov %%edx, %1\n\t"
                  "cpuid\n\t"
                  : "=r"(lo), "=r"(hi)
                  :: "%rax","%rbx","%rcx","%rdx");
    return ((uint64_t)hi << 32) | lo;
}

/* hamming weight of a byte */
static int hw_byte(uint8_t x) {
    int c = 0;
    for (int i = 0; i < 8; i++) c += (x >> i) & 1;
    return c;
}

/* hamming weight of 16-byte block */
static int hw_block16(const uint8_t b[16]) {
    int c = 0;
    for (int j = 0; j < 16; j++) c += hw_byte(b[j]);
    return c;
}

static void print_hex16(const uint8_t x[16]) {
    for (int i = 0; i < 16; i++) printf("%02x", x[i]);
}

/* ---- BearSSL ct64 ECB wrapper (internal) ----
 * ct64 bitslice encrypt processes 4 blocks in parallel (64 bytes).
 * For ECB(1 block), we replicate the same block 4 times and return block0.
 */
typedef struct {
    unsigned num_rounds;
    uint64_t sk_exp[120];   /* expanded key schedule (size used by BearSSL ct64 code) */
} bearssl_ct64_ecb_ctx;

static void bearssl_ct64_ecb_init(bearssl_ct64_ecb_ctx *ctx,
                                 const uint8_t key[16], size_t key_len)
{
    uint64_t comp_skey[60]; /* compressed schedule (ct64 uses up to 60 u64 words) */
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

    /* replicate block into 4 blocks */
    for (int k = 0; k < 4; k++) {
        w[k*4 + 0] = a0;
        w[k*4 + 1] = a1;
        w[k*4 + 2] = a2;
        w[k*4 + 3] = a3;
    }

    uint64_t q[8];

    /* pack 4 blocks -> bitsliced state */
    br_aes_ct64_interleave_in(&q[0], &q[4], w);
    br_aes_ct64_ortho(q);

    /* encrypt */
    br_aes_ct64_bitslice_encrypt(ctx->num_rounds, ctx->sk_exp, q);

    /* unpack */
    br_aes_ct64_ortho(q);
    for (int i = 0; i < 4; i++) {
        br_aes_ct64_interleave_out(w + (i << 2), q[i], q[i + 4]);
    }

    /* write back only block0 */
    br_enc32le(block + 0,  w[0]);
    br_enc32le(block + 4,  w[1]);
    br_enc32le(block + 8,  w[2]);
    br_enc32le(block + 12, w[3]);
}

int main(int argc, char *argv[]) {
    int N = 20000;          /* number of samples */
    const int K = 1;        /* encryptions per sample */
    const int BYTES = 16;

    if (argc >= 2) N = atoi(argv[1]);

    /* pin process to core 0 */
    cpu_set_t set;
    CPU_ZERO(&set);
    CPU_SET(0, &set);
    if (sched_setaffinity(0, sizeof(set), &set) != 0) {
        perror("sched_setaffinity");
    }

    srand(42); /* fixed seed for repeatability */

    /* generate ONE fixed random key (used for all measurements) */
    uint8_t key[16];
    for (int i = 0; i < 16; i++) key[i] = (uint8_t)(rand() & 0xFF);

    /* print metadata */
    printf("=== AES Timing Experiment Metadata ===\n");
    printf("N=%d, K=%d\n", N, K);
    printf("CPU affinity: core 0 (requested)\n");
    printf("Fixed AES key: ");
    print_hex16(key);
    printf("\n");
    printf("AES operation: ECB encrypt 1 block for BOTH implementations\n");
    printf("BearSSL ECB: implemented via internal ct64 bitslice (inner.h)\n");
    printf("======================================\n\n");

    uint8_t pt[16], ct[16];

    /* init both aes contexts once with the fixed key */
    struct AES_ctx tiny_ctx;
    AES_init_ctx(&tiny_ctx, key);

    bearssl_ct64_ecb_ctx br_ecb;
    bearssl_ct64_ecb_init(&br_ecb, key, 16);

    /* warm-up */
    memset(pt, 0, BYTES);
    memset(ct, 0, BYTES);
    for (int warm = 0; warm < 2000; warm++) {
        memcpy(ct, pt, BYTES);
        AES_ECB_encrypt(&tiny_ctx, ct);

        memcpy(ct, pt, BYTES);
        bearssl_ct64_ecb_encrypt_1block(&br_ecb, ct);
    }

    /* lib loop: 0=TinyAES, 1=BearSSL */
    for (int lib = 0; lib < 2; lib++) {
        const char *libname = (lib == 0) ? "TinyAES" : "BearSSL";
        printf("Library: %s\n", libname);

        /* modes: 0=random, 1=pt[0] cycles 0..255 + others random, 2=all zero */
        for (int mode = 0; mode < 3; mode++) {

            if (mode == 0) printf("  Mode 0: random plaintext\n");
            if (mode == 1) printf("  Mode 1: pt[0] cycles 0..255, others random\n");
            if (mode == 2) printf("  Mode 2: all-zero plaintext\n");

            char filename[128];
            snprintf(filename, sizeof(filename),
                     "timing_%s_mode%d.csv", libname, mode);

            FILE *f = fopen(filename, "w");
            if (!f) {
                perror("fopen");
                return 1;
            }

            fprintf(f, "# %s aes timing data\n", libname);
            fprintf(f, "# mode=%d, N=%d, K=%d\n", mode, N, K);
            fprintf(f, "# fixed_key=");
            for (int i = 0; i < 16; i++) fprintf(f, "%02x", key[i]);
            fprintf(f, "\n");
            fprintf(f, "# AES operation: ECB encrypt 1 block\n");
            fprintf(f, "run_id,mode,first_byte,hw_first,hw_plain,cycles\n");

            uint64_t min_cycles = UINT64_MAX;
            uint64_t max_cycles = 0;
            uint64_t sum_cycles = 0;

            for (int i = 0; i < N; i++) {

                if (mode == 0) {
                    for (int j = 0; j < BYTES; j++)
                        pt[j] = (uint8_t)(rand() & 0xFF);
                } else if (mode == 1) {
                    pt[0] = (uint8_t)(i & 0xFF);
                    for (int j = 1; j < BYTES; j++)
                        pt[j] = (uint8_t)(rand() & 0xFF);
                } else {
                    memset(pt, 0x00, BYTES);
                }

                uint8_t first = pt[0];
                int hw_first = hw_byte(first);
                int hw_all   = hw_block16(pt);

                memcpy(ct, pt, BYTES);

                uint64_t start = rdtsc_start();

                if (lib == 0) {
                    AES_ECB_encrypt(&tiny_ctx, ct);
                } else {
                    bearssl_ct64_ecb_encrypt_1block(&br_ecb, ct);
                }

                uint64_t end = rdtsc_end();
                // uint64_t cycles = (end - start) / (uint64_t)K;
                uint64_t cycles = end - start;
                // CORRECT - loop K times between timestamps
                // for (int rep = 0; rep < K; rep++) {
                //     memcpy(ct, pt, BYTES);
                //     if (lib == 0) {
                //         AES_ECB_encrypt(&tiny_ctx, ct);
                //     } else {
                //         bearssl_ct64_ecb_encrypt_1block(&br_ecb, ct);
                //     }
                // }
                // uint64_t end = rdtsc_end();
                // uint64_t cycles = (end - start) / (uint64_t)K;
                
                // Prevent compiler optimization
                volatile uint8_t sink = 0;
                sink ^= ct[0];
                (void)sink;

                sum_cycles += cycles;
                if (cycles < min_cycles) min_cycles = cycles;
                if (cycles > max_cycles) max_cycles = cycles;

                fprintf(f, "%d,%d,%u,%d,%d,%" PRIu64 "\n",
                        i, mode, (unsigned)first, hw_first, hw_all, cycles);
            }

            fclose(f);

            printf("    wrote %s\n", filename);
            printf("    cycles: min=%" PRIu64 " max=%" PRIu64 " avg=%.2f\n\n",
                   min_cycles, max_cycles, (double)sum_cycles / (double)N);
        }
    }

    printf("Done. CSV files created for TinyAES and BearSSL.\n");
    return 0;
}