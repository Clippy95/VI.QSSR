/* Keep the picture steady at night (#33).
   GTA stores the scene divided by its own brightness A, which moves a few
   percent per frame with a headlight or a flickering lamp in view. PSML
   multiplies the scene by an exposure and keeps its history that way, so
   the exposure has to be the A of the same frame. Two things prevented it:
   - PSML measured the exposure itself and never saw A.
   - PSML moves every exposure, also a supplied one, only 7.7 % of the way
     per frame. One byte in its context turns that off.
   With either half missing the history has the wrong brightness and the
   picture pulses. */
#include "frame.h"
#define QS_GAME extern __attribute__((visibility("hidden")))
QS_GAME struct qs_state qs;
/* Share the reserved space with the shader upload helper. */
#include "cables.h"
QS_GAME uint32_t qs_light_index;
QS_GAME uintptr_t qs_light_buffers[2];
QS_GAME int qs_allocate(uint64_t bytes,uint64_t align,int kind,uint64_t *address);
QS_GAME int qs_free(uint64_t address,uint64_t bytes);
QS_GAME int qs_map(void **at,uint64_t bytes,int access,int flags,uint64_t address,uint64_t align);

/* The GPU copies both values of frame n into slot n. The start of a slot
   doubles as the exposure texture, which must be aligned to 256 bytes. */
enum { QS_PAGE=0x4000, QS_SLOTS=64 };
struct qs_slot { uint32_t scene[16], screen[48]; };
_Static_assert(sizeof(struct qs_slot)==256 && QS_SLOTS*sizeof(struct qs_slot)==QS_PAGE,"one page of exposure textures");

/* Called once, with a new context. lights stays 0 if anything is missing,
   and PSML then measures the scene as before. */
__attribute__((section(".entry"))) void qs_light_setup(void) {
    uint64_t address;
    void *page=NULL;
    if (!qs.smooth || qs.smooth>=qs.report.bytes || ((const uint8_t *)qs.context)[qs.smooth]!=1) return;
    /* 12 and 0x33: memory that the CPU and the GPU both read and write */
    if (qs_allocate(QS_PAGE,QS_PAGE,12,&address)) return;
    if (qs_map(&page,QS_PAGE,0x33,0,address,QS_PAGE) || !page) {
        qs_free(address,QS_PAGE);
        return;
    }
    for (unsigned i=0;i<QS_PAGE/8;i++) ((volatile uint64_t *)page)[i]=0;
    qs.lights=(uintptr_t)page;
}

/* A and 1/A are the first two floats of a small buffer. The index names
   the one this frame is stored with. The other one is for the next frame. */
static uintptr_t qs_scene_light(void) {
    uint32_t i=qs_light_index;
    const uintptr_t *b=i<2 ? (const uintptr_t *)qs_light_buffers[i] : NULL;
    if (!b) return 0;
    uint32_t bytes=(((const uint16_t *)b)[6]&4095)*((const uint32_t *)b)[2];
    return bytes<16 || bytes>4096 || b[3]&3 || b[3]>>44 ? 0 : b[3];
}
/* The exposure GTA applies for the screen, a texture of one RGBA32F pixel.
   Unlike the other inputs this is not a handle but the texture itself. */
static uintptr_t qs_screen_light(uintptr_t p) {
    for (int i=0;i<2;i++) {
        if (p<0x10000 || p>>47 || p&7) return 0;
        p=((const uintptr_t *)p)[i ? 3 : 5];
    }
    if (p<0x10000 || p>>47 || p&3) return 0;
    const uint32_t *t=(const uint32_t *)p;
    if (((t[1]>>20)&511)!=77 || t[1]>>30 || t[2]&0x0fffffff || t[3]>>28!=9 || (t[3]>>20)&31) return 0;
    return (uintptr_t)(((uint64_t)(t[1]&255)<<32 | t[0])<<8);
}
/* Copy 16 bytes on the GPU with the packet GTA uses for its own copies. */
static void qs_copy16(volatile uintptr_t *cb,uintptr_t from,uintptr_t to) {
    volatile uint32_t *p=(volatile uint32_t *)cb[2];
    p[0]=0xc0055000; p[1]=0xe0302000;
    p[2]=(uint32_t)from; p[3]=(uint32_t)((uint64_t)from>>32);
    p[4]=(uint32_t)to; p[5]=(uint32_t)((uint64_t)to>>32);
    p[6]=0x40000010;
    cb[2]+=28;
}
/* The screen exposure of an earlier frame, or 0 if the GPU has not written
   it yet or it is not what we expect. Floats are compared as integers. */
static uint32_t qs_seen(const volatile struct qs_slot *s) {
    uint32_t a=s->scene[0],b=s->scene[1],screen=s->screen[0];
    if (a-0x30000000u>=0x20000000u || a+b-0x7eea0000u>=23u<<16) return 0; /* a*b is 1 */
    return screen-0x33800000u>0x12000000u ? 0 : screen;
}

/* Record the copies for this frame ahead of PSML. Returns 1 if the history
   still fits. PSML also wants the scene near its final brightness, so
   qs.pre is about 1/screen. It is part of the history's brightness as well:
   keep it within a factor of 2, then follow by 1/256 a frame, and start
   over beyond a factor of 8. */
int qs_light(const uintptr_t *in) {
    enum { STOP=1<<23, STEP=STOP/178 };
    if (!qs.lights) return 1;
    volatile uintptr_t *cb=qs_commands();
    uintptr_t scene=qs_scene_light(),screen=qs_screen_light(in[6]);
    uint32_t n=qs.report.frames,seen=0,was=qs.lit;
    if (scene && screen && !(cb[2]&3) && cb[2]<=cb[3] && cb[3]-cb[2]>=0x1000) {
        volatile struct qs_slot *s=(volatile struct qs_slot *)(uintptr_t)qs.lights,*now=s+n%QS_SLOTS;
        for (uint32_t k=1;k<8 && !seen;k++) seen=qs_seen(s+(n-k)%QS_SLOTS);
        for (int i=0;i<4;i++) now->scene[i]=now->screen[i]=0;
        qs_copy16(cb,scene,(uintptr_t)now->scene);
        qs_copy16(cb,screen,(uintptr_t)now->screen);
    }
    qs.lit=seen!=0;
    if (!seen) return !was;
    uint32_t want=0x7ef311c7u-seen; /* close to 1/seen */
    int32_t off=(int32_t)(want-qs.pre);
    if (!was || off>3*STOP || off<-3*STOP) {
        qs.pre=want;
        return 0;
    }
    if (off>STOP) qs.pre+=STEP;
    if (off<-STOP) qs.pre-=STEP;
    return 1;
}

/* Give PSML this frame's exposure as it is. Otherwise leave its own
   measurement and the slow follower exactly as they were. */
void qs_light_frame(struct qs_frame *f,uint32_t *pixel) {
    if (!qs.lights) return;
    ((uint8_t *)qs.context)[qs.smooth]=!qs.lit;
    if (!qs.lit) return;
    uint64_t at=qs.lights+qs.report.frames%QS_SLOTS*sizeof(struct qs_slot);
    pixel[0]=(uint32_t)(at>>8);
    pixel[1]=0x04d00000u | (uint32_t)(at>>40); /* 1x1 RGBA32F, as GTA describes its own */
    pixel[2]=0;
    pixel[3]=0x90000fac;
    for (int i=4;i<8;i++) pixel[i]=0;
    f->texture[4]=pixel;
    f->constants[0]=qs.pre;
    f->constants[14]&=~2u;
}
