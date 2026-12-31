"""elfkit - minimal PS5/ELF64 helpers for qssr_patch (pure stdlib, no deps).

These are verbatim-equivalent extracts of the validated sty/inject_handler
primitives: parse program headers, resolve a NID's import PLT thunk, and locate
the .text segment's trailing slack. Nothing here is repo- or path-specific.
"""
import struct

ELF_MAGIC = b"\x7fELF"

# dynamic tags (standard + Sony SCE variants)
DT_NEEDED, DT_HASH, DT_STRTAB, DT_SYMTAB, DT_STRSZ, DT_SYMENT = 1, 4, 5, 6, 0xA, 0xB
DT_PLTRELSZ, DT_JMPREL = 0x2, 0x17
DT_SCE_STRTAB, DT_SCE_STRSZ = 0x61000035, 0x61000037
DT_SCE_SYMTAB, DT_SCE_SYMTABSZ = 0x61000039, 0x6100003F
PT_SCE_DYNLIBDATA = 0x61000000
SYM_ENT = 0x18  # Elf64_Sym


def parse_phdrs(data):
    """Parse ELF64 header + program headers."""
    if len(data) < 0x40 or data[:4] != ELF_MAGIC:
        return []
    e_phoff = struct.unpack_from("<Q", data, 0x20)[0]
    e_phentsz = struct.unpack_from("<H", data, 0x36)[0]
    e_phnum = struct.unpack_from("<H", data, 0x38)[0]
    phdrs = []
    for i in range(e_phnum):
        base = e_phoff + i * e_phentsz
        if base + 0x38 > len(data):
            break
        p_type, p_flags = struct.unpack_from("<II", data, base)
        p_offset = struct.unpack_from("<Q", data, base + 0x08)[0]
        p_vaddr = struct.unpack_from("<Q", data, base + 0x10)[0]
        p_filesz = struct.unpack_from("<Q", data, base + 0x20)[0]
        phdrs.append({"type": p_type, "flags": p_flags, "offset": p_offset,
                      "vaddr": p_vaddr, "filesz": p_filesz})
    return phdrs


def vaddr_to_off(phdrs, v):
    for p in phdrs:
        if p["type"] == 0x1 and p["vaddr"] <= v < p["vaddr"] + p["filesz"]:
            return p["offset"] + (v - p["vaddr"])
    return None


def cstr(blob, off):
    end = blob.find(b"\x00", off)
    if end < 0:
        end = len(blob)
    try:
        return blob[off:end].decode("utf-8", "replace")
    except Exception:
        return ""


def dyn_tags(data, phdrs):
    dyn = next((p for p in phdrs if p["type"] == 0x2), None)
    tags, needed = {}, []
    if not dyn:
        return tags, needed
    for pos in range(dyn["offset"], min(dyn["offset"] + dyn["filesz"], len(data)) - 15, 16):
        t, v = struct.unpack_from("<QQ", data, pos)
        if t == 0:
            break
        if t == DT_NEEDED:
            needed.append(v)
        tags.setdefault(t, v)
    return tags, needed


def symtab_view(data, phdrs, tags):
    """Locate (symtab_off, strtab_bytes, nsyms) via standard or SCE tags."""
    if DT_SYMTAB in tags and DT_STRTAB in tags:
        symo = vaddr_to_off(phdrs, tags[DT_SYMTAB])
        stro = vaddr_to_off(phdrs, tags[DT_STRTAB])
        if symo is not None and stro is not None:
            nsyms = None
            if DT_HASH in tags:
                ho = vaddr_to_off(phdrs, tags[DT_HASH])
                if ho is not None:
                    nsyms = struct.unpack_from("<I", data, ho + 4)[0]  # nchain
            if nsyms is None:
                nsyms = (stro - symo) // SYM_ENT
            strtab = data[stro:stro + tags.get(DT_STRSZ, 0x8000)]
            return symo, strtab, nsyms
    dld = next((p for p in phdrs if p["type"] == PT_SCE_DYNLIBDATA), None)
    if dld and DT_SCE_SYMTAB in tags and DT_SCE_STRTAB in tags:
        symo = dld["offset"] + tags[DT_SCE_SYMTAB]
        stro = dld["offset"] + tags[DT_SCE_STRTAB]
        nsyms = tags.get(DT_SCE_SYMTABSZ, 0) // SYM_ENT
        strtab = data[stro:stro + tags.get(DT_SCE_STRSZ, 0x8000)]
        return symo, strtab, nsyms
    return None, None, None


def text_phdr(data):
    """Return (phdr_base, offset, vaddr, filesz, memsz) of the exec .text LOAD."""
    e_phoff = struct.unpack_from("<Q", data, 0x20)[0]
    e_phnum = struct.unpack_from("<H", data, 0x38)[0]
    for i in range(e_phnum):
        b = e_phoff + i * 56
        if struct.unpack_from("<I", data, b)[0] == 1 and struct.unpack_from("<Q", data, b + 16)[0] == 0:
            off, va, _pa, fsz, msz = struct.unpack_from("<QQQQQ", data, b + 8)
            return b, off, va, fsz, msz
    raise RuntimeError(".text LOAD (vaddr 0) not found")


def find_import_thunk(data, phdrs, tags, symo, strtab, nsyms, nid):
    """Return (thunk_file_off, thunk_va) of the `ff 25` PLT thunk importing nid."""
    idx = next((i for i in range(nsyms)
                if cstr(strtab, struct.unpack_from("<I", data, symo + i * 0x18)[0]).startswith(nid + "#")), None)
    if idx is None:
        raise RuntimeError(f"{nid} not imported by this module")
    jr = vaddr_to_off(phdrs, tags[DT_JMPREL])
    sz = tags[DT_PLTRELSZ]
    got_va = None
    for off in range(jr, jr + sz, 24):
        r_off, r_info, _ = struct.unpack_from("<QQq", data, off)
        if (r_info >> 32) == idx:
            got_va = r_off
            break
    if got_va is None:
        raise RuntimeError(f"{nid}: no JMP_SLOT relocation")
    for p in phdrs:
        if p["type"] != 1:
            continue
        seg = data[p["offset"]:p["offset"] + p["filesz"]]
        i = 0
        while True:
            j = seg.find(b"\xff\x25", i)
            if j < 0:
                break
            sv = p["vaddr"] + j
            if sv + 6 + struct.unpack_from("<i", seg, j + 2)[0] == got_va:
                return p["offset"] + j, sv
            i = j + 1
    raise RuntimeError(f"{nid}: GOT 0x{got_va:x} has no ff25 PLT thunk")
