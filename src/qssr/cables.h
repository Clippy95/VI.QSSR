/* Smooth Power Cables, based on PengVIn's coverage and width adjustment.
   Both PS5 builds have identical deferred programs. Run at shader creation
   only. Read the CPU source, never the GPU destination or a live shader. */
QS_GAME void *qs_memcpy(void *dst,const void *src,size_t n);

static uint32_t qs_word(const uint8_t *src) {
    uint32_t word;
    __builtin_memcpy(&word,src,sizeof word);
    return word;
}

void *qs_cable_copy(void *dst,const uint8_t *src,size_t n) {
    uint8_t *out=qs_memcpy(dst,src,n);
    if (n!=0x810 && n!=0xca0) return out;
    uint32_t hash=2166136261u;
    for (size_t i=0;i<n;i++) hash=(hash^src[i])*16777619u;

    /* PS_Cable_Deferred_4d8f34cf: v6 (noise) > v5 (coverage) becomes
       v5 > v5, so the following mask no longer discards cable pixels. */
    if (n==0x810 && hash==0xbc234e28 && qs_word(src+0x6c)==0x7c080b06) {
        out[0x6c]=0x05;
        __atomic_store_n(&qs.report.cable_ps,1,__ATOMIC_RELAXED);
    }
    /* MSNC_VS_Cable_4d8f34cf: replace the 0.5 input of both v_mac_f32
       instructions with zero for consistent current and previous widths. */
    if (n==0xca0 && hash==0xe860c04f && qs_word(src+0x6d4)==0x3e3a34f0 &&
        qs_word(src+0x7f0)==0x3e1c3cf0) {
        out[0x6d4]=0x80;
        out[0x7f0]=0x80;
        __atomic_store_n(&qs.report.cable_vs,1,__ATOMIC_RELAXED);
    }
    return out;
}
