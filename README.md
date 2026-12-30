# VI.QSSR

Adds **QSSR (Quick Spectral Super Resolution)** to Grand Theft Auto VI.

Requires a jailbroken base PS5. VI.QSSR supports GTA VI **01.003.001** and **01.002.001** (`PPSA01547` and `PPSA38500`).

> [!NOTE]
> VI.QSSR requires a dumped copy of the game. Unmodified PSN and retail copies are unsupported.

## Setup

1. Place `libScePsmlMfsr2b.prx` (not included) in `/data/VI-QSSR/` or `/data/QSSR/`.
2. Load `VI.QSSR.elf` before starting GTA VI.
3. Enable QSSR under **Settings → Display → Upscaling**.

VI.QSSR always saves settings and logs in `/data/VI-QSSR/`.

## Image quality

GTA VI renders the scene at the selected input resolution. QSSR then upscales it to the output resolution. Lower input resolutions can make fine details and ray-traced effects look softer.

| Native 1440p (TAA) | QSSR (1080p → 1440p) |
| :---: | :---: |
| [![Scooter and palm trees at native 1440p](images/native-1440p.png)](images/native-1440p.png) | [![Same scene upscaled from 1080p to 1440p with QSSR](images/qssr-1080p-to-1440p.png)](images/qssr-1080p-to-1440p.png) |

## Module compatibility

VI.QSSR was tested with version **1.1** of `libScePsmlMfsr2b.prx`.

**SHA-256** `3e038374368d196c9bc42cc0167e80a63f29d4413d7110e4233b3bfb3ae25a18`

VI.QSSR can load other builds if all eight required exports pass validation. If you use an untested build, you’ll see a warning once per game launch.

![QSSR settings showing 1112p input, 1440p output and sharpness 15](images/upscaling.png)

[GPL-3.0](LICENSE) · [Credits](THIRD_PARTY_NOTICES.md)
