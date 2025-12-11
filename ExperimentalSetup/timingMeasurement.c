#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include <time.h>
#include <string.h>

/* Include both AES libraries */
#include "tiny-AES-c/aes.h"
#include "BearSSL/inc/bearssl_block.h"

/* cycle counter helpers */
static inline uint64_t rdtsc_start(void) {
    unsigned int lo, hi;
    asm volatile ("cpuid\n\t"
                  "rdtsc\n\t"
                  : "=a"(lo), "=d"(hi)
                  :: "%rbx", "%rcx");
    return ((uint64_t)hi << 32) | lo;
}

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

/* simple Hamming weight for one byte */
static int hw_byte(uint8_t x) {
    int c = 0;
    for (int i = 0; i < 8; i++) {
        c += (x >> i) & 1;
    }
    return c;
}

/* Hamming weight for 16-byte plaintext */
static int hw_plaintext(const uint8_t pt[16]) {
    int c = 0;
    for (int j = 0; j < 16; j++) {
        c += hw_byte(pt[j]);
    }
    return c;
}

int main(int argc, char *argv[]) {
    int N = 10000;      /* default number of timing runs */
    const int K = 100;  /* fixed encryptions per run for averaging */
    const int BYTES = 16;

    if (argc >= 2)
        N = atoi(argv[1]);

    printf("Running AES timing tests for both libraries...\n");
    printf("N=%d (encryptions per mode), K=%d (averaging factor)\n\n", N, K);

    uint8_t key[16] = {0};
    uint8_t pt[16], ct[16];
    uint64_t start, end;

    srand(42); /* deterministic RNG */

    /* Initialize both AES contexts */
    struct AES_ctx tiny_ctx;
    AES_init_ctx(&tiny_ctx, key);

    br_aes_ct64_ctr_keys br_ctx;
    br_aes_ct64_ctr_init(&br_ctx, key, 16);

    /* Libraries: 0 = TinyAES, 1 = BearSSL */
    for (int lib = 0; lib < 2; lib++) {
        const char *libname = (lib == 0) ? "TinyAES" : "BearSSL";
        printf("### Running %s ###\n", libname);

        /* Modes: 0=random, 1=fixed-first, 2=all-zero */
        for (int mode = 0; mode < 3; mode++) {
            char filename[128];
            snprintf(filename, sizeof(filename),
                     "timing_%s_mode%d.csv", libname, mode);

            FILE *f = fopen(filename, "w");
            if (!f) {
                perror("Error creating CSV file");
                return 1;
            }

            fprintf(f, "# %s AES Timing Data\n", libname);
            fprintf(f, "# mode=%d, N=%d, K=%d\n", mode, N, K);
            fprintf(f, "run_id,mode,first_byte,hw_first,hw_plain,cycles\n");

            printf("  Mode %d → writing to %s\n", mode, filename);

            for (int i = 0; i < N; i++) {
                /* Generate plaintext depending on mode */
                switch (mode) {
                    case 0: /* Fully random */
                        for (int j = 0; j < BYTES; j++)
                            pt[j] = rand() & 0xFF;
                        break;
                    case 1: /* Fixed first byte */
                        pt[0] = 0x00;
                        for (int j = 1; j < BYTES; j++)
                            pt[j] = rand() & 0xFF;
                        break;
                    case 2: /* All zeros */
                        memset(pt, 0x00, BYTES);
                        break;
                }

                uint8_t first = pt[0];
                int hw_first = hw_byte(first);
                int hw_all = hw_plaintext(pt);

                start = rdtsc_start();

                if (lib == 0) {
                    /* Tiny-AES-C ECB */
                    for (int k = 0; k < K; k++) {
                        memcpy(ct, pt, 16);
                        AES_ECB_encrypt(&tiny_ctx, ct);
                    }
                } else {
                    /* BearSSL AES-CTR */
                    for (int k = 0; k < K; k++) {
                        uint8_t iv[16] = {0};
                        memcpy(ct, pt, 16);
                        br_aes_ct64_ctr_run(&br_ctx, iv, 0, ct, 16);
                    }
                }

                end = rdtsc_end();

                uint64_t total_cycles = end - start;
                uint64_t avg_cycles = total_cycles / K;

                fprintf(f, "%d,%d,%u,%d,%d,%llu\n",
                        i, mode, (unsigned)first, hw_first, hw_all,
                        (unsigned long long)avg_cycles);
            }

            fclose(f);
        }
    }

    printf("\n✅ All CSV files created successfully!\n");
    printf("Generated files:\n");
    printf("  timing_TinyAES_mode0.csv\n");
    printf("  timing_TinyAES_mode1.csv\n");
    printf("  timing_TinyAES_mode2.csv\n");
    printf("  timing_BearSSL_mode0.csv\n");
    printf("  timing_BearSSL_mode1.csv\n");
    printf("  timing_BearSSL_mode2.csv\n");
    return 0;
}
