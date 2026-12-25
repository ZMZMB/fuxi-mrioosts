#!/usr/bin/env python3
"""Narrow fuxiPkg's high DRAM rows to RAM present on both the 8 GB and 12 GB units.

Mrioosts/uefi-fuxi main (b5cd410e) declares a single 8 GiB + 32 MiB high window
(0x8C0000000..0xAC2000000) verified on a 12 GB Xiaomi 13. On the 8 GB unit the
high bank ends at 0xA00000000 (FdtBlob/sm8550-xiaomi-fuxi.dtb, ddr_size 8), so
DarwinBoot/DxeCore touching the tail raises "Synchronous external abort" on
SM8550. OddlyLabs/uefi-fuxi@c5793bc2 measured both units and listed only the
overlap:

  DRAM 0x880000000 : 0x880000000 + 0x39D00000
  DRAM 0x8c0000000 : 0x8C0000000 + 0x13FFF0000

The 8 GB unit was measured via /proc/iomem (device b918f893) on 2026-12-25:
  880000000-8bb2fffff : System RAM
  8bb500000-8bd2fffff : System RAM
  8c0000000-9ffffefff : System RAM
  9fffff000-9ffffffff : reserved   <-- 4 KiB hole at the very top

0x13FFF0000 stops exactly at 0x9FFFEFFF, before that reserved page. Using
0x140000000 (as on the 12 GB unit) claims the reserved page as free RAM and
DxeCore's clear faults with a synchronous external abort.

This script rewrites the DRAM bank row(s) to those two rows and is a no-op when
they are already in place. It keeps the rest of the map (PIL Reserved, keys,
DXE heap, ...) untouched.
"""
import pathlib
import re
import sys

_CANDIDATES = (
    pathlib.Path("uefi-fuxi/Platforms/Xiaomi/fuxiPkg/Library/MemoryMapLib/MemoryMapLib.c"),
    pathlib.Path("../uefi-fuxi/Platforms/Xiaomi/fuxiPkg/Library/MemoryMapLib/MemoryMapLib.c"),
    pathlib.Path(__file__).resolve().parents[2]
    / "uefi-fuxi/Platforms/Xiaomi/fuxiPkg/Library/MemoryMapLib/MemoryMapLib.c",
)
MAP = next((p for p in _CANDIDATES if p.is_file()), _CANDIDATES[0])

SAFE_ROWS = (
    '  // High DRAM: only RAM present on both the 8 GB and 12 GB Xiaomi 13 units.\n'
    '  // 8 GB unit high bank ends at 0xA00000000 (FdtBlob/sm8550-xiaomi-fuxi.dtb, ddr_size 8);\n'
    '  // claiming more makes DxeCore/DarwinBoot touch a hole and fault with a synchronous\n'
    '  // external abort on SM8550. See OddlyLabs/uefi-fuxi@c5793bc2 for the measurements.\n'
    '  {"DRAM 0x880000000",                0x880000000, 0x39D00000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv, WRITE_BACK_XN},\n'
  '  {"DRAM 0x8c0000000",                0x8C0000000, 0x13FFF0000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv, WRITE_BACK_XN},\n'
)


def main() -> int:
    if not MAP.is_file():
        print(f"missing {MAP}", file=sys.stderr)
        return 1
    text = MAP.read_text()

    if '{"DRAM 0x8c0000000",                0x8C0000000, 0x13FFF0000' in text:
        print("memory map already narrowed to the measured 8 GB rows; nothing to do")
        return 0

    # If a previous run wrote the 12 GB-sized 0x140000000 row, trim the trailing
    # reserved 4 KiB (0x9FFFFF000-0x9FFFFFFFF) that /proc/iomem reports on the 8 GB unit.
    if '{"DRAM 0x8c0000000"' in text:
        text2 = text.replace(
            '{"DRAM 0x8c0000000",                0x8C0000000, 0x140000000,',
            '{"DRAM 0x8c0000000",                0x8C0000000, 0x13FFF0000,',
        )
        if text2 != text:
            MAP.write_text(text2)
            print(f"trimmed {MAP}: 0x8C0000000 window 0x140000000 -> 0x13FFF0000 (skip reserved top page)")
            return 0
        print("memory map already narrowed; nothing to do")
        return 0

    # Drop the stale 12 GB-only comment block plus the single "DRAM bank 1" row.
    pattern = re.compile(
        r"  // High DRAM window verified on Xiaomi 13 \(fuxi\) 12 GB.*?\n"
        r"  \{\"DRAM bank 1\",\s+0x8C0000000, 0x[0-9A-Fa-f]+, AddMem, SYS_MEM, SYS_MEM_CAP, Conv, WRITE_BACK_XN\},\n",
        re.DOTALL,
    )
    updated, n = pattern.subn(SAFE_ROWS, text, count=1)
    if n != 1:
        print("DRAM bank 1 row not found; refusing to guess", file=sys.stderr)
        return 2

    MAP.write_text(updated)
    print(f"patched {MAP}: high DRAM narrowed to the 8 GB / 12 GB safe rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
