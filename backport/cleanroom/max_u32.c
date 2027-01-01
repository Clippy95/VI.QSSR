/* Clean-room reimplementation of libSceLibcInternal "fxmF53LHALE":
 *   uint32_t max_u32(const uint32_t *first, const uint32_t *last);
 * Returns the maximum value in [first, last). Written from the spec
 * (unsigned-32 horizontal maximum), AVX2 vpmaxud for perf parity.
 * 4 independent accumulators in the hot loop so throughput is bound by
 * load ports, not the vpmaxud latency chain. No Sony code consulted.
 */
#include <immintrin.h>
#include <stdint.h>
#include <stddef.h>

uint32_t max_u32(const uint32_t *first, const uint32_t *last) {
    size_t n = (size_t)(last - first);
    __m256i a0 = _mm256_setzero_si256(), a1 = a0, a2 = a0, a3 = a0;  /* 0 = unsigned min */
    size_t i = 0;
    for (; i + 32 <= n; i += 32) {                 /* 4 independent chains, 32 u32/iter */
        a0 = _mm256_max_epu32(a0, _mm256_loadu_si256((const __m256i *)(first + i)));
        a1 = _mm256_max_epu32(a1, _mm256_loadu_si256((const __m256i *)(first + i + 8)));
        a2 = _mm256_max_epu32(a2, _mm256_loadu_si256((const __m256i *)(first + i + 16)));
        a3 = _mm256_max_epu32(a3, _mm256_loadu_si256((const __m256i *)(first + i + 24)));
    }
    __m256i acc = _mm256_max_epu32(_mm256_max_epu32(a0, a1), _mm256_max_epu32(a2, a3));
    for (; i + 8 <= n; i += 8)                      /* 8-wide cleanup for the 8..31 remainder */
        acc = _mm256_max_epu32(acc, _mm256_loadu_si256((const __m256i *)(first + i)));
    __m128i m = _mm_max_epu32(_mm256_castsi256_si128(acc),
                              _mm256_extracti128_si256(acc, 1));
    m = _mm_max_epu32(m, _mm_shuffle_epi32(m, 0x4E));   /* fold 128->64 */
    m = _mm_max_epu32(m, _mm_shuffle_epi32(m, 0xB1));   /* fold 64->32  */
    uint32_t best = (uint32_t)_mm_cvtsi128_si32(m);
    #pragma clang loop vectorize(disable) unroll(disable)
    for (; i < n; ++i)                                  /* scalar tail (< 8 left) */
        if (first[i] > best) best = first[i];
    return best;
}
