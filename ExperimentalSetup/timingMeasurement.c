// #define _GNU_SOURCE
// #include <stdio.h>
// #include <stdint.h>
// #include <stdlib.h>
// #include <time.h>
// #include <string.h>
// #include <sched.h>
// #include <unistd.h>

// #include "tiny-AES-c/aes.h"
// #include "BearSSL/inc/bearssl_block.h"

// // get CPU cycle count before
// static inline uint64_t rdtsc_start(void) {
//     unsigned int lo, hi;
//     asm volatile ("cpuid\n\t"
//                   "rdtsc\n\t"
//                   : "=a"(lo), "=d"(hi)
//                   :: "%rbx", "%rcx");
//     return ((uint64_t)hi << 32) | lo;
// }

// // get CPU cycle count after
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

// // count number of 1 bits in a byte
// static int hw_byte(uint8_t x) {
//     int c = 0;
//     for (int i = 0; i < 8; i++) {
//         c += (x >> i) & 1;
//     }
//     return c;
// }

// // hamming weight of full 16-byte block
// static int hw_plaintext(const uint8_t pt[16]) {
//     int c = 0;
//     for (int j = 0; j < 16; j++) {
//         c += hw_byte(pt[j]);
//     }
//     return c;
// }

// int main(int argc, char *argv[]) {
//     int N = 500000;      // how many samples to run (more, since K=1)
//     const int K = 1;     // encryptions per run (no averaging)
//     const int BYTES = 16;

//     // allow user to change N from terminal (unchanged)
//     if (argc >= 2)
//         N = atoi(argv[1]);

//     // pin this process to CPU core 0 to reduce scheduling noise
//     cpu_set_t set;
//     CPU_ZERO(&set);
//     CPU_SET(0, &set);
//     if (sched_setaffinity(0, sizeof(set), &set) != 0) {
//         perror("sched_setaffinity");
//         // not fatal; continue even if pinning fails
//     }

//     printf("running aes timing tests for both libraries...\n");
//     printf("N=%d, K=%d\n\n", N, K);

//     uint8_t key[16] = {0};
//     uint8_t pt[16], ct[16];
//     uint64_t start, end;

//     srand(42); // fixed seed so results repeat

//     // init both aes contexts
//     struct AES_ctx tiny_ctx;
//     AES_init_ctx(&tiny_ctx, key);

//     br_aes_ct64_ctr_keys br_ctx;
//     br_aes_ct64_ctr_init(&br_ctx, key, 16);

//     // small warm-up to let caches and branch predictors settle
//     memset(pt, 0, 16);

//     for (int warm = 0; warm < 2000; warm++) {
//         memcpy(ct, pt, 16);
//         AES_ECB_encrypt(&tiny_ctx, ct);
//         uint8_t iv[16] = {0};
//         memcpy(ct, pt, 16);
//         br_aes_ct64_ctr_run(&br_ctx, iv, 0, ct, 16);
//     }

//     // 0 = TinyAES, 1 = BearSSL
//     for (int lib = 0; lib < 2; lib++) {
//         const char *libname = (lib == 0) ? "TinyAES" : "BearSSL";
//         printf("library: %s\n", libname);

//         // modes: 0=random, 1=only first byte varies, 2=all zero
//         for (int mode = 0; mode < 3; mode++) {
//             char filename[128];
//             snprintf(filename, sizeof(filename),
//                      "timing_%s_mode%d.csv", libname, mode);

//             FILE *f = fopen(filename, "w");
//             if (!f) {
//                 perror("error creating csv file");
//                 return 1;
//             }

//             fprintf(f, "# %s aes timing data\n", libname);
//             fprintf(f, "# mode=%d, N=%d, K=%d\n", mode, N, K);
//             fprintf(f, "run_id,mode,first_byte,hw_first,hw_plain,cycles\n");

//             printf("  mode %d -> writing %s\n", mode, filename);

//             for (int i = 0; i < N; i++) {
//                 // pick plaintext based on mode
//                 switch (mode) {
//                     case 0: // random plaintext (all bytes random)
//                         for (int j = 0; j < BYTES; j++)
//                             pt[j] = rand() & 0xFF;
//                         break;

//                                 case 1: { // fixed first byte, others random
//                     static uint8_t fixed_byte;
//                     static int initialized = 0;

//                     if (!initialized) {
//                         fixed_byte = (uint8_t)(rand() & 0xFF); // fixed random once
//                         initialized = 1;
//                     }

//                     pt[0] = fixed_byte;
//                     for (int j = 1; j < BYTES; j++) {
//                         pt[j] = (uint8_t)(rand() & 0xFF);
//                     }
//                     break;
// }


//                     case 2: // all zero block
//                         memset(pt, 0x00, BYTES);
//                         break;
//                 }

//                 uint8_t first = pt[0];
//                 int hw_first = hw_byte(first);
//                 int hw_all = hw_plaintext(pt);

//                 // measure time (single encryption per sample)
//                 start = rdtsc_start();

//                 if (lib == 0) {  // TinyAES
//                     for (int k = 0; k < K; k++) {
//                         memcpy(ct, pt, 16);
//                         AES_ECB_encrypt(&tiny_ctx, ct);
//                     }
//                 } else {         // BearSSL
//                     for (int k = 0; k < K; k++) {
//                         uint8_t iv[16] = {0};
//                         memcpy(ct, pt, 16);
//                         br_aes_ct64_ctr_run(&br_ctx, iv, 0, ct, 16);
//                     }
//                 }

//                 end = rdtsc_end();

//                 uint64_t total_cycles = end - start;
//                 uint64_t avg_cycles = total_cycles / K; // K=1, so just total

//                 fprintf(f, "%d,%d,%u,%d,%d,%llu\n",
//                         i, mode, (unsigned)first, hw_first, hw_all,
//                         (unsigned long long)avg_cycles);
//             }

//             fclose(f);
//         }
//     }

//     printf("\nall csv files created\n");
//     printf("timing_TinyAES_mode0.csv\n");
//     printf("timing_TinyAES_mode1.csv\n");
//     printf("timing_TinyAES_mode2.csv\n");
//     printf("timing_BearSSL_mode0.csv\n");
//     printf("timing_BearSSL_mode1.csv\n");
//     printf("timing_BearSSL_mode2.csv\n");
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


#include "tiny-AES-c/aes.h"
#include "BearSSL/inc/bearssl_block.h"


// get CPU cycle count before
static inline uint64_t rdtsc_start(void) {
    unsigned int lo, hi;
    asm volatile ("cpuid\n\t"
                  "rdtsc\n\t"
                  : "=a"(lo), "=d"(hi)
                  :: "%rbx", "%rcx");
    return ((uint64_t)hi << 32) | lo;
}


// get CPU cycle count after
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


// count number of 1 bits in a byte
static int hw_byte(uint8_t x) {
    int c = 0;
    for (int i = 0; i < 8; i++) {
        c += (x >> i) & 1;
    }
    return c;
}


// hamming weight of full 16-byte block
static int hw_plaintext(const uint8_t pt[16]) {
    int c = 0;
    for (int j = 0; j < 16; j++) {
        c += hw_byte(pt[j]);
    }
    return c;
}


int main(int argc, char *argv[]) {
    int N = 500000;      // how many samples to run (more, since K=1)
    const int K = 1;     // encryptions per run (no averaging)
    const int BYTES = 16;


    // allow user to change N from terminal (unchanged)
    if (argc >= 2)
        N = atoi(argv[1]);


    // pin this process to CPU core 0 to reduce scheduling noise
    cpu_set_t set;
    CPU_ZERO(&set);
    CPU_SET(0, &set);
    if (sched_setaffinity(0, sizeof(set), &set) != 0) {
        perror("sched_setaffinity");
        // not fatal; continue even if pinning fails
    }


    printf("running aes timing tests for both libraries...\n");
    printf("N=%d, K=%d\n\n", N, K);


    uint8_t key[16] = {0};
    uint8_t pt[16], ct[16];
    uint64_t start, end;


    srand(42); // fixed seed so results repeat


    // init both aes contexts
    struct AES_ctx tiny_ctx;
    AES_init_ctx(&tiny_ctx, key);


    br_aes_ct64_ctr_keys br_ctx;
    br_aes_ct64_ctr_init(&br_ctx, key, 16);


    // small warm-up to let caches and branch predictors settle
    for (int warm = 0; warm < 2000; warm++) {
        memcpy(ct, pt, 16);
        AES_ECB_encrypt(&tiny_ctx, ct);
        uint8_t iv[16] = {0};
        memcpy(ct, pt, 16);
        br_aes_ct64_ctr_run(&br_ctx, iv, 0, ct, 16);
    }


    // 0 = TinyAES, 1 = BearSSL
    for (int lib = 0; lib < 2; lib++) {
        const char *libname = (lib == 0) ? "TinyAES" : "BearSSL";
        printf("library: %s\n", libname);


        // modes: 0=random, 1=only first byte varies, 2=all zero
        for (int mode = 0; mode < 3; mode++) {
            char filename[128];
            snprintf(filename, sizeof(filename),
                     "timing_%s_mode%d.csv", libname, mode);


            FILE *f = fopen(filename, "w");
            if (!f) {
                perror("error creating csv file");
                return 1;
            }


            fprintf(f, "# %s aes timing data\n", libname);
            fprintf(f, "# mode=%d, N=%d, K=%d\n", mode, N, K);
            fprintf(f, "run_id,mode,first_byte,hw_first,hw_plain,cycles\n");


            printf("  mode %d -> writing %s\n", mode, filename);


            for (int i = 0; i < N; i++) {
                // pick plaintext based on mode
                switch (mode) {
                    case 0: // random plaintext (all bytes random)
                        for (int j = 0; j < BYTES; j++)
                            pt[j] = rand() & 0xFF;
                        break;


                   

                  case 1: // first byte varies, others random
                   pt[0] = (uint8_t)(i & 0xFF);
                   for (int j = 1; j < BYTES; j++)
                    pt[j] = rand() & 0xFF; 
                    break;


                    case 2: // all zero block
                        memset(pt, 0x00, BYTES);
                        break;
                }


                uint8_t first = pt[0];
                int hw_first = hw_byte(first);
                int hw_all = hw_plaintext(pt);


                // measure time (single encryption per sample)
                start = rdtsc_start();


                if (lib == 0) {  // TinyAES
                    for (int k = 0; k < K; k++) {
                        memcpy(ct, pt, 16);
                        AES_ECB_encrypt(&tiny_ctx, ct);
                    }
                } else {         // BearSSL
                    for (int k = 0; k < K; k++) {
                        uint8_t iv[16] = {0};
                        memcpy(ct, pt, 16);
                        br_aes_ct64_ctr_run(&br_ctx, iv, 0, ct, 16);
                    }
                }


                end = rdtsc_end();


                uint64_t total_cycles = end - start;
                uint64_t avg_cycles = total_cycles / K; // K=1, so just total


                fprintf(f, "%d,%d,%u,%d,%d,%llu\n",
                        i, mode, (unsigned)first, hw_first, hw_all,
                        (unsigned long long)avg_cycles);
            }


            fclose(f);
        }
    }


    printf("\nall csv files created\n");
    printf("timing_TinyAES_mode0.csv\n");
    printf("timing_TinyAES_mode1.csv\n");
    printf("timing_TinyAES_mode2.csv\n");
    printf("timing_BearSSL_mode0.csv\n");
    printf("timing_BearSSL_mode1.csv\n");
    printf("timing_BearSSL_mode2.csv\n");
    return 0;
}


