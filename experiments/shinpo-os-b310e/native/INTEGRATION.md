# Native integration notes — Shinpo OS / SM-B310E

Target is the non-Android Samsung SM-B310E (Spreadtrum SC6530C, ARM926EJ-S).
This is native C firmware code, not an APK, launcher, Android ROM, or Android
recovery package.

## Files

Copy these two files into the upstream repository:
- `os/ui/shinpo_battery.h`
- `os/ui/shinpo_battery.c`

The upstream `os/Makefile` already includes `ui/*.c`, so the new C file is
picked up by the normal firmware build without adding a build dependency.

## Minimal integration in upstream `os/ui/ui.c`

Add next to the other UI includes:

```c
#include "shinpo_battery.h"
```

In `draw_status()`, change the initial battery x coordinate from:

```c
int x = LCD_WIDTH - UI_PAD - 17;
```

to:

```c
int x = LCD_WIDTH - UI_PAD - 22;
```

Replace the existing battery drawing block (the rounded outline, fill and
terminal) with:

```c
shinpo_draw_battery(x, 1, pct, charging);
```

Keep the existing status text logic immediately after it (`full`, `chg`,
percentage, or `--`). This preserves the existing ADC sampling cadence,
charger detection, status invalidation key, and battery-percentage estimator.

## Shinpo palette

The current upstream palette is warm/amber. To match the concept, change only
the theme constants in `os/include/os/ui.h` as follows; no screen geometry,
fonts, key handling, battery driver, or power-management code needs changing:

```c
#define C_BG       RGB(10, 9, 18)
#define C_BAR      RGB(13, 12, 22)
#define C_TITLE    RGB(10, 9, 18)
#define C_CARD     RGB(25, 22, 39)
#define C_CARD_HI  RGB(45, 37, 70)
#define C_TEXT     RGB(244, 240, 255)
#define C_DIM      RGB(166, 157, 190)
#define C_ACCENT   RGB(151, 101, 255)
#define C_SEL_TEXT RGB(17, 13, 28)
#define C_OK       RGB(104, 220, 155)
#define C_WARN     RGB(239, 179, 75)
#define C_BAD      RGB(235, 75, 95)
```

## Engineering constraints

- The indicator is 22 x 9 pixels, fitting the existing 11-pixel status bar.
- It uses only existing `gfx_round()` and `gfx_fill()` RGB565 primitives.
- No heap allocation, bitmap asset, alpha effect, timer, animation, or extra
  battery/ADC read is introduced.
- The UI continues to read `battery_mv()` at the upstream 30-second cadence
  while lit and five-minute cadence while dark. The renderer only consumes
  the cached `bat_mv` and existing `charging` state.
- Percentage thresholds affect color only; they do not alter battery
  estimation or charging policy.
- Unknown battery percentage remains empty rather than inventing a value.

## Validation status

This integration has been source-reviewed against upstream `main` at the
time of authoring. It has **not** yet been compiled against the upstream
toolchain, run in QEMU, or tested on a physical B310E. Do not flash it yet.

## Reproducible CI build

`native/apply.py` applies the changes only to the pinned upstream commit
`5d79556d08b27ebaeaf046016761a2a83e503151`. It checks the Git revision and
requires every source anchor to occur exactly once. It refuses an unknown
revision, a partial application, or pre-existing destination files.

The GitHub Actions workflow
`.github/workflows/shinpo-b310e-firmware.yml` builds the native payload and
uploads `b310e-os.bin` as an experimental artifact. A successful build proves
compilation and packaging only; it does not prove the payload boots on the
owner's exact handset.
