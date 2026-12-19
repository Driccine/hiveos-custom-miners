/* Test only, ABI 1. Three fake devices, no GPU access or mining operations. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

static char devices[3];

int pmc_abi(void) { return 1; }
int pmc_device_count(void) { return 3; }

int pmc_device_info(int i, char *name, int size, uint64_t *memory,
                    int *major, int *minor, int *sms, double *peak) {
    if (i < 0 || i >= pmc_device_count()) return -1;
    snprintf(name, size, "TEST-%d", i);
    *memory = 8ULL << 30;
    *major = 8;
    *minor = 6;
    *sms = 1;
    *peak = 0;
    return 0;
}

void *pmc_create(int i, char *error, int size) {
    if (i != 0 && i != 2) _Exit(90);
    return &devices[i];
}

void pmc_destroy(void *device) {}

/* The loader needs all symbols. Any attempt to process a job fails the test. */
int pmc_set_epoch(void *d, const uint32_t *c, uint32_t w, uint32_t items,
                  const uint8_t *ops, char *err, int len) { _Exit(91); }
int pmc_set_job(void *d, const uint8_t *h, const uint8_t *t, char *err, int len) { _Exit(92); }
int pmc_search(void *d, uint64_t start, uint64_t *out, uint32_t cap,
               uint32_t *found, uint64_t *hs, char *err, int len) { _Exit(93); }
int pmc_hash(void *d, const uint8_t *h, uint64_t n, uint8_t *out, char *err, int len) { _Exit(94); }
void pmc_config(void *d, int *threads, int *blocks, uint32_t *per_thread) { _Exit(95); }
