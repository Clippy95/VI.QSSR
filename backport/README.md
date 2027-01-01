# QSSR backport - `libScePsmlMfsr2b.prx` for older PS5 firmware

[VI.QSSR](https://github.com/Clippy95/VI.QSSR) enables the **Quick Spectral Super Resolution** upscaler on GTA VI. Its runtime module, `libScePsmlMfsr2b.prx`, is built with the SDK 12 toolchain and imports firmware-12 library symbols that older firmwares don't export, so stock QSSR refuses to load below FW12. This tool backports the module so it loads and runs on older firmware.

## What you supply (important)

**Your own, legally-obtained `libScePsmlMfsr2b.prx`** - extract it from a disc copy *you own* of a game that ships the QSSR module. This tool **redistributes no copyrighted Sony code**; it only transforms the file you already have. The only code it *injects* is our own clean-room reimplementation (see [`cleanroom/`](cleanroom/README.md)) - zero Sony bytes - so **no firmware files are required.**

## Usage

```sh
python3 qssr_patch.py --in /path/to/libScePsmlMfsr2b.prx --target 10
```

`--target` is **your console's firmware** (e.g. `10`, `10.01`, `9`, `7`, `4`).
The tool picks the correct SDK stamp and the exact set of clean-room grafts for that firmware, writing `./QSSR_fw<target>/libScePsmlMfsr2b.prx`. Drop that into your QSSR install (replacing the stock module).

Requires **Python 3.8+** only. No pip installs, no firmware, no network.

## How it works

`decrypt → SDK-downgrade → inject clean-room code for the NID(s) your firmware lacks → redirect the import thunk(s) → fake-sign.`

Everything that looks "missing" in `libSceAgc` on old firmware is covered by the backport's universal fakelib, so the module itself only ever needs these three non-Agc grafts, accumulating as firmware descends:

| Your firmware | Clean-room grafts applied | status |
|---|---|---|
| **9.00 – 11.60** | `fxmF53LHALE` (max_u32) | ✅ validated on FW10.01 |
| **7.01 – 8.60** | + `3sssb+7Wn9M` (find_u64) | community / untested |
| **3.20 – 6.50** | + `tU5e3f9gSiU` (SoC-query → 0 stub) | community / untested |
| **12.00+** | none - QSSR runs natively | - |

Only the FW9–11 tier is console-validated (a FW10.01 boot). Lower tiers use the identical, proven mechanism but haven't been booted (no sub-FW10 console on hand) - treat them as community/untested. The `tU5e3f9gSiU` stub returns 0, which is behavior-identical to the firmware function on every console except one SoC revision; see [`cleanroom/README.md`](cleanroom/README.md).

## Clean-room guarantee

The injected functions were written from each firmware function's behavioral spec only - **no Sony bytes copied** - and proven bit-identical to the firmware originals across hundreds of thousands of differential vectors on real x86-64 hardware. Sources and the equivalence/provenance record are in [`cleanroom/`](cleanroom/README.md). You can recompile them yourself and confirm the embedded bytes.

## Folder contents

```
qssr_patch.py     the tool (self-contained)
elfkit.py         minimal ELF helpers (pure stdlib)
engine/           fake-sign / decrypt / SDK-patch (the standard PS5 toolchain, pure stdlib)
cleanroom/        our clean-room C sources + provenance & equivalence record
```

This folder is self-contained: copy it anywhere, no outside repository needed.
