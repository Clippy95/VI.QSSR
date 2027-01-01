# Clean-room payloads

These are **our own** reimplementations of the firmware-newer functions that `libScePsmlMfsr2b.prx` imports but old firmwares don't export. Each was written from the function's behavioral spec only - **no Sony bytes copied** - then proven bit-identical to the firmware original on real x86-64 hardware. The compiled bytes are embedded in `qssr_patch.py`; you can rebuild and compare.

Every payload is a **position-independent leaf**: no calls, no relocations, no RIP-relative references, ends in `ret` - safe to copy into the module's code slack and reach by a near-`jmp`.

**Build (x86-64; an ARM/host IDE may lint these against the wrong arch - ignore):**
```sh
clang --target=x86_64-linux-gnu -O2 -mavx2 -fno-stack-protector \
      -fcf-protection=none -fno-asynchronous-unwind-tables \
      -fomit-frame-pointer -fno-plt -ffreestanding -c <file>.c -o <file>.o
# the .text of the .o is the embedded blob
```

## `max_u32.c` → `fxmF53LHALE` (libSceLibcInternal, FW12-new) · missing ≤ FW11.60
`uint32_t max_u32(const uint32_t *first, const uint32_t *last)` - AVX2 horizontal unsigned-32 maximum of `[first,last)`. 228 B. Proven == firmware across **300,302** differential vectors (arrays to 16 k, planted maxima, `0xFFFFFFFF`/0/collision values, edges) - 0 mismatches. 4 independent `vpmaxud` accumulators for perf parity with the firmware's 4×-unrolled loop. Also strictly safer than the firmware on an empty range (no unconditional first-element load).

## `find_u64.c` → `3sssb+7Wn9M` (libSceLibcInternal) · missing ≤ FW8.60
`const uint64_t *find_u64(const uint64_t *first, const uint64_t *last, uint64_t value)` - `std::find` for 8-byte elements: pointer to the first `== value`, else `last`. 105 B, AVX2 `vpcmpeqq` scanning 4 quadwords/iteration. Proven == firmware across **420,300** differential cases (planted matches at every position n=1..200, absent/empty ranges, misalignment, large arrays) - 0 mismatches.

## `tU5e3f9gSiU` → return-0 stub (libkernel) · missing ≤ FW6.50
Not a reimplementation - a deliberate substitution. The firmware function is a SoC-revision query that returns a `sysctl` value only when the SoC id matches one specific revision (`0x840fc0`) and **returns 0 otherwise**. The stub (`xor eax,eax; ret`, 3 bytes) is therefore behavior-identical on every console except that one SoC revision. This is the main reason sub-FW7 builds are flagged untested; a transitive clean-room graft (calling the two sysctl helpers, both exported from FW4.51) could make it exact if a sub-FW7 console confirms a need.
