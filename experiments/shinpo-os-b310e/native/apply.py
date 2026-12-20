#!/usr/bin/env python3
"""Apply the isolated Shinpo UI experiment to a clean B310E-OS checkout.

The script intentionally refuses unknown source revisions or fuzzy matches.
It only changes the native UI palette/status renderer and adds one C file.
It never changes boot code, radio code, battery sampling, or flash tooling.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import subprocess
import sys

UPSTREAM_COMMIT = "5d79556d08b27ebaeaf046016761a2a83e503151"
HERE = Path(__file__).resolve().parent

OLD_PALETTE = """/* ---- theme: dark and warm, a little retro; one amber accent ------------- */
#define C_BG       RGB(28, 26, 34)
#define C_BAR      RGB(22, 20, 27)      /* status and soft-key bars */
#define C_TITLE    RGB(28, 26, 34)
#define C_CARD     RGB(46, 43, 56)      /* list rows, panels, dialogs */
#define C_CARD_HI  RGB(70, 66, 82)      /* tracks, pressed */
#define C_TEXT     RGB(236, 228, 208)   /* cream */
#define C_DIM      RGB(156, 146, 126)   /* warm grey */
#define C_ACCENT   RGB(232, 163, 61)    /* amber */
#define C_SEL_TEXT RGB(28, 26, 34)      /* dark on the amber */
#define C_OK       RGB(143, 181, 115)   /* sage */
#define C_WARN     RGB(232, 163, 61)
#define C_BAD      RGB(208, 101, 79)    /* brick */"""

NEW_PALETTE = """/* ---- theme: Shinpo dark-violet ----------------------------------------- */
#define C_BG       RGB(10, 9, 18)
#define C_BAR      RGB(13, 12, 22)
#define C_TITLE    RGB(10, 9, 18)
#define C_CARD     RGB(25, 22, 39)
#define C_CARD_HI  RGB(45, 37, 70)
#define C_TEXT     RGB(244, 240, 255)
#define C_DIM      RGB(166, 157, 190)
#define C_ACCENT   RGB(151, 101, 255)
#define C_SEL_TEXT RGB(17, 13, 28)
#define C_OK       RGB(151, 101, 255)
#define C_WARN     RGB(239, 179, 75)
#define C_BAD      RGB(235, 75, 95)"""

OLD_BATTERY = """    /* battery: a rounded outline, its level, the cap */
    pct = battery_percent(bat_mv);
    gfx_rect(x, 2, 15, 7, C_DIM);
    gfx_fill(x + 15, 4, 2, 3, C_DIM);
    if (pct > 0 || charging)
        gfx_fill(x + 2, 4, charging ? 11 : (pct * 11 + 99) / 100, 3,
                 charging ? C_OK : pct <= 15 ? C_BAD : C_TEXT);"""

NEW_BATTERY = """    /* Native compact capsule; uses the cached ADC value and charger state. */
    pct = battery_percent(bat_mv);
    shinpo_draw_battery(x, 1, pct, charging);"""

def replace_once(path: Path, old: str, new: str) -> None:
    data = path.read_text(encoding="utf-8")
    count = data.count(old)
    if count != 1:
        raise SystemExit(f"Refusing unsafe patch: expected one anchor in {path}, found {count}")
    path.write_text(data.replace(old, new, 1), encoding="utf-8")

def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("upstream", type=Path, help="clean SM-B310E repository checkout")
    args = parser.parse_args()
    root = args.upstream.resolve()
    if not (root / ".git").exists():
        raise SystemExit("Not a Git checkout; refusing to patch an unknown source tree")
    commit = subprocess.check_output(
        ["git", "-C", str(root), "rev-parse", "HEAD"], text=True
    ).strip()
    if commit != UPSTREAM_COMMIT:
        raise SystemExit(
            f"Unsupported upstream revision {commit}; expected pinned {UPSTREAM_COMMIT}"
        )

    ui_c = root / "os/ui/ui.c"
    ui_h = root / "os/include/os/ui.h"
    if not ui_c.is_file() or not ui_h.is_file():
        raise SystemExit("Expected native B310E OS UI files are missing")

    # Refuse partial/repeated application rather than silently stacking edits.
    if "shinpo_draw_battery" in ui_c.read_text(encoding="utf-8"):
        raise SystemExit("Shinpo patch is already present; refusing duplicate application")

    for name in ("shinpo_battery.c", "shinpo_battery.h"):
        src = HERE / "os/ui" / name
        dst = root / "os/ui" / name
        if not src.is_file() or dst.exists():
            raise SystemExit(f"Missing patch input or destination already exists: {dst}")
        shutil.copy2(src, dst)

    replace_once(
        ui_c,
        '#include "os/usb.h"\n',
        '#include "os/usb.h"\n#include "shinpo_battery.h"\n',
    )
    replace_once(
        ui_c,
        "int x = LCD_WIDTH - UI_PAD - 17;",
        "int x = LCD_WIDTH - UI_PAD - 22;",
    )
    replace_once(ui_c, OLD_BATTERY, NEW_BATTERY)
    replace_once(ui_h, OLD_PALETTE, NEW_PALETTE)
    print("Applied Shinpo native UI and battery capsule to pinned B310E-OS source.")
    return 0

if __name__ == "__main__":
    sys.exit(main())
