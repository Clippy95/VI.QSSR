#!/usr/bin/env python3
"""qssr_patch.py - backport VI.QSSR's libScePsmlMfsr2b.prx to older PS5 firmware.

Self-contained: this folder carries everything it needs (the fake-sign engine,
ELF helpers, and the clean-room code). It does NOT depend on any outside repo,
and NO firmware files are required - you supply only your own QSSR module.

WHAT IT DOES
    decrypt -> SDK-downgrade -> inject clean-room code for the firmware-newer
    NID(s) your target FW lacks -> redirect the import thunk(s) -> fake-sign.

    The injected code is our OWN clean-room reimplementation (see cleanroom/).
    It contains ZERO bytes copied from any Sony binary and was proven bit-exact
    to the firmware functions across hundreds of thousands of differential test
    vectors on real x86-64 hardware.

WHAT YOU SUPPLY
    Your own, legally-obtained libScePsmlMfsr2b.prx, extracted from a disc copy
    you own of a game that ships the QSSR module. This tool redistributes no
    Sony code; it only transforms the file you already have.

USAGE
    python3 qssr_patch.py --in /path/to/libScePsmlMfsr2b.prx --target 10
    # --target is YOUR console's firmware (e.g. 10, 10.01, 9, 7, 4). The tool
    # picks the right SDK stamp + the exact set of clean-room grafts for it.
    # Optional: --out DIR (default ./QSSR_fw<target>)

NOTES
    Validated end-to-end on a FW10.01 console (target 10). Targets below 10 use
    the same proven mechanism but are community/untested (no sub-FW10 console on
    hand). See README.md and cleanroom/README.md.
"""
import argparse
import hashlib
import os
import shutil
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "engine"))

import elfkit as E                                              # noqa: E402
from engine.decrypt_fself import UnsignedELFConverter           # noqa: E402
from engine.make_fself import FakeSignedELFConverter            # noqa: E402
from engine.ps5_sdk_version_patcher import SDKVersionPatcher    # noqa: E402

EXPECTED_NAME = "libScePsmlMfsr2b.prx"
PAID, PTYPE = 0x3100000000000002, 1

# ---- Clean-room payloads (OUR code; compiled from cleanroom/*.c) -------------
# fxmF53LHALE :: uint32_t max_u32(const uint32_t*, const uint32_t*)
MAX_U32 = bytes.fromhex(
    "4829fe48c1fe024883fe207314c5f9efc031c0c5e9efd2c5e1efdbc5f1efc9eb"
    "4ac5f1efc931c9c5e1efdbc5e9efd2c5f9efc0666666662e0f1f840000000000"
    "c4e2753f0c8fc4e27d3f448f20c4e26d3f548f40c4e2653f5c8f60488d412048"
    "83c1404839f14889c176d5c4e26d3fd3c4e2753fc0c4e27d3fc24889c14883c9"
    "084839f1760a4889c1eb1b0f1f440000c4e27d3f0487488d48084883c0104839"
    "f04889c876eac4e37d39c101c4e2793fc1c5f970c84ec4e2793fc1c5f970c8b1"
    "c4e2793fc1c5f97ec04839f1731266908b148f39c20f47c248ffc14839ce75f0"
    "c5f877c3")
# 3sssb+7Wn9M :: const uint64_t* find_u64(const uint64_t*, const uint64_t*, uint64_t)
FIND_U64 = bytes.fromhex(
    "4889f0c4e1f96ec2c4e27d59c04889f14829f9666666662e0f1f840000000000"
    "4883f9187633c4e27d290fc5fd50f14883c7204883c1e085f674e5400fb6c6f3"
    "0fbcc0488d04c74883c0e0c5f877c390483917740d4883c7084839c775f2c5f8"
    "77c34889f8c5f877c3")
# tU5e3f9gSiU :: libkernel SoC query -> return 0 (xor eax,eax; ret). Behavior-
# identical on every console except one SoC revision; see cleanroom/README.md.
TU5_STUB = bytes.fromhex("31c0c3")

PAYLOADS = {
    "fxmF53LHALE": ("graft", MAX_U32),
    "3sssb+7Wn9M": ("graft", FIND_U64),
    "tU5e3f9gSiU": ("stub", TU5_STUB),
}
# A NID is MISSING on firmware <= its floor (verified against drakmor's per-FW
# NID database). libSceAgc imports are covered by the backport's universal
# fakelib at every FW, so they never appear here.
FLOORS = {"fxmF53LHALE": 11.60, "3sssb+7Wn9M": 8.60, "tU5e3f9gSiU": 6.50}


def recipe_for(fw):
    """(sdk_pair, {nid: (kind, blob)}) for a target firmware number."""
    pair = max(1, min(int(fw), 10))              # SDK stamp must be <= target FW
    nids = {nid: PAYLOADS[nid] for nid, floor in FLOORS.items() if fw <= floor}
    return pair, nids


def _graft_all(elf, recipe, verbose=True):
    phdrs = E.parse_phdrs(elf)
    tags, _ = E.dyn_tags(elf, phdrs)
    symo, strtab, nsyms = E.symtab_view(elf, phdrs, tags)
    phb, t_off, t_va, t_fsz, t_msz = E.text_phdr(elf)
    seg_end = min((p["offset"] for p in phdrs
                   if p["type"] == 1 and p["offset"] > t_off + t_fsz), default=len(elf))
    cur = t_off + t_fsz
    for nid, (kind, blob) in recipe.items():
        so, sv = E.find_import_thunk(elf, phdrs, tags, symo, strtab, nsyms, nid)
        h_off = (cur + 0xF) & ~0xF
        if h_off + len(blob) > seg_end or any(elf[h_off:h_off + len(blob)]):
            raise RuntimeError(f"insufficient zero slack for {nid} ({len(blob)}B)")
        h_va = t_va + (h_off - t_off)
        elf[h_off:h_off + len(blob)] = blob
        old = bytes(elf[so:so + 6])
        elf[so:so + 6] = b"\xe9" + struct.pack("<i", h_va - (sv + 5)) + b"\x90"
        cur = h_off + len(blob)
        if verbose:
            print(f"    {kind:5} {nid}: {len(blob)}B @va 0x{h_va:x}  "
                  f"thunk {old.hex()} -> {bytes(elf[so:so + 6]).hex()}")
    new_fsz = cur - t_off
    struct.pack_into("<Q", elf, phb + 0x20, max(t_fsz, new_fsz))
    struct.pack_into("<Q", elf, phb + 0x28, max(t_msz, new_fsz))
    return elf


def patch(in_prx, target, out_dir, verbose=True):
    fw = float(target)
    if fw >= 12:
        raise SystemExit(f"FW {target}: QSSR runs natively on FW12+, no backport needed.")
    pair, recipe = recipe_for(fw)
    in_prx = Path(in_prx)
    if in_prx.name != EXPECTED_NAME:
        print(f"[!] input named {in_prx.name!r}, expected {EXPECTED_NAME!r}; continuing.")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp = out_dir / "_tmp"
    tmp.mkdir(exist_ok=True)

    print(f"target FW {target}: SDK pair {pair}, {len(recipe)} graft(s): {', '.join(recipe)}")

    # 1) decrypt the user's SELF -> plaintext ELF
    print("[1/4] decrypt ...")
    dec = tmp / "decrypted.elf"
    UnsignedELFConverter(verbose=False).convert_file(str(in_prx), str(dec))

    # 2) SDK-downgrade the decrypted ELF in place
    print(f"[2/4] SDK-downgrade (pair {pair}) ...")
    sp = SDKVersionPatcher(create_backup=False, use_colors=False)
    sp.set_versions_by_pair(pair)
    ok, msg = sp.patch_file(str(dec))
    if not ok:
        raise RuntimeError(f"SDK downgrade failed: {msg}")

    # 3) graft clean-room payload(s) + redirect thunk(s)
    print(f"[3/4] inject clean-room code ...")
    patched = tmp / "patched.elf"
    patched.write_bytes(_graft_all(bytearray(dec.read_bytes()), recipe, verbose))

    # 4) fake-sign
    print("[4/4] fake-sign ...")
    final = out_dir / EXPECTED_NAME
    if not FakeSignedELFConverter(paid=PAID, ptype=PTYPE, app_version=0,
                                  fw_version=0, auth_info=None).sign_file(str(patched), str(final)):
        raise RuntimeError("fake-sign failed")

    # verify: round-trip decrypt is byte-exact for each injected payload
    rt = tmp / "roundtrip.elf"
    UnsignedELFConverter(verbose=False).convert_file(str(final), str(rt))
    rd = rt.read_bytes()
    for nid, (_k, blob) in recipe.items():
        if rd.count(blob) < 1:
            raise RuntimeError(f"verify: payload for {nid} not byte-exact after round-trip")
    shutil.rmtree(tmp, ignore_errors=True)

    sha = hashlib.sha256(final.read_bytes()).hexdigest()
    print(f"\n[OK] {final}")
    print(f"     firmware={target}  grafts={list(recipe)}  sha256={sha}")
    if fw < 10:
        print("     NOTE: targets below FW10 are community/untested (no sub-FW10 console on hand).")
    return final


def main():
    ap = argparse.ArgumentParser(description="Backport VI.QSSR libScePsmlMfsr2b.prx to older PS5 firmware.")
    ap.add_argument("--in", dest="inp", required=True, help="your libScePsmlMfsr2b.prx")
    ap.add_argument("--target", required=True, help="your console firmware, e.g. 10, 10.01, 9, 7, 4")
    ap.add_argument("--out", default=None, help="output dir (default ./QSSR_fw<target>)")
    a = ap.parse_args()
    out = a.out or (Path.cwd() / f"QSSR_fw{a.target}")
    patch(a.inp, a.target, out)


if __name__ == "__main__":
    main()
