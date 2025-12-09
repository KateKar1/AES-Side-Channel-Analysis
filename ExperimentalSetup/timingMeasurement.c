#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include <time.h>
#include <x86intrin.h>
#include <string.h>

/* If the Makefile doesn't define USE_BEARSSL, default to Tiny-AES-C */
#ifndef USE_BEARSSL
#define USE_BEARSSL 0   /* 0 = Tiny-AES-C, 1 = BearSSL */
#endif

#if USE_BEARSSL
  #include "BearSSL/inc/bearssl_block.h"
#else
  #include "tiny-AES-c/aes.h"
#endif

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

int main(void) {
    const int N = 10000;
    uint8_t key[16] = {0};
    uint8_t pt[16], ct[16];
    uint64_t start, end;
    srand(42);

#if USE_BEARSSL
    /* BearSSL constant-time AES-CTR (64-bit implementation) */
    br_aes_ct64_ctr_keys ctx;
    br_aes_ct64_ctr_init(&ctx, key, 16);
#else
    /* Tiny-AES-C (ECB for 1 block) */
    struct AES_ctx ctx;
    AES_init_ctx(&ctx, key);
#endif

    printf("run_id,cycles\n");

    for (int i = 0; i < N; i++) {
        for (int j = 0; j < 16; j++) pt[j] = rand() & 0xFF;

        start = rdtsc_start();

#if USE_BEARSSL
        uint8_t iv[16] = {0};
        memcpy(ct, pt, 16);
        br_aes_ct64_ctr_run(&ctx, iv, 0, ct, 16);
#else
        memcpy(ct, pt, 16);
        AES_ECB_encrypt(&ctx, ct);
#endif

        end = rdtsc_end();

        printf("%d,%llu\n", i, (unsigned long long)(end - start));
    }
    return 0;
}
