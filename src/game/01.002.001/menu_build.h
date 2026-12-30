#pragma once
#define UI_TIME_FLAGS      0xE3BDD40u   /* +1 is renderer busy flag (0 when idle) */
#define OL_CAVE            0x8F6B800u   /* asm/ownload.asm */
#define OL_SITE            0x8412402u   /* CPad::Update after scePadReadState */
#define OL_S               0xE7C5E00u   /* {u64 mmap, u32 req, u32 prot, u64 result} */
#define OL_BACK            0x8412409u   /* the instruction after it */
static const char OL_HEX[] = "5051b801000000b903000000f00fb10df4a585055958755b50515256574150415141524153554889e54883e4f0488d3dcc478905be000004008b15cda58505b9125000004983c8ff4531c9ff15afa58505488905b8a58505c705a6a58505020000004889ec5d415b415a415941585f5e5a595883bbb005000000e98a6b4aff";
#define CF_MODS_N          0xB3D14D0u   /* renderer ready flag, stable once booted */
