/* Clean-room reimplementation of libSceLibcInternal "3sssb+7Wn9M":
 *   const uint64_t *find_u64(const uint64_t *first, const uint64_t *last, uint64_t value);
 * Returns a pointer to the first element in [first,last) equal to `value`, or
 * `last` if none (std::find semantics for 8-byte elements). Written from that
 * spec; AVX2 vpcmpeqq scans 4 quadwords per iteration for perf parity. No Sony
 * code consulted.
 */
#include <immintrin.h>
#include <stdint.h>
#include <stddef.h>

const uint64_t *find_u64(const uint64_t *first, const uint64_t *last, uint64_t value) {
    __m256i want = _mm256_set1_epi64x((long long)value);
    while ((size_t)(last - first) >= 4) {                 /* 4 qwords/iter */
        __m256i v  = _mm256_loadu_si256((const __m256i *)first);
        __m256i eq = _mm256_cmpeq_epi64(v, want);
        int m = _mm256_movemask_pd(_mm256_castsi256_pd(eq));   /* 1 bit per qword */
        if (m) return first + __builtin_ctz((unsigned)m);      /* first set lane */
        first += 4;
    }
    for (; first != last; ++first)                        /* scalar tail (< 4 left) */
        if (*first == value) return first;
    return last;                                          /* not found */
}
