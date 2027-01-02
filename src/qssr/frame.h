/* What the three device units share about a frame. */
#pragma once
#include "qssr.h"
struct qs_frame {
    const uint32_t *texture[6];
    uint32_t constants[15];
    uint32_t sharpness;
};
_Static_assert(offsetof(struct qs_frame,sharpness)==108 && offsetof(struct qs_frame,constants)==48,"PSML frame constants");

#if __STDC_HOSTED__
extern uintptr_t *qs_commands(void);
#else
__attribute__((always_inline)) static inline uintptr_t *qs_commands(void) {
    uintptr_t ctx;
    __asm__ volatile("movq %%fs:0,%0\n\tmovq -40(%0),%0" : "=r"(ctx) :: "memory");
    return (uintptr_t *)(ctx+QS_AGC_COMMANDS);
}
#endif
