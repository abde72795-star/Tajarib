# Shinpo OS — SM-B310E UI experiment

This folder is an isolated design experiment. It does not modify the upstream
`Flee-Time/SM-B310E` repository or the existing Tajarib application.

## Hardware and upstream baseline

Target: Samsung SM-B310E / Guru Music 2, Spreadtrum SC6530C, ARM926EJ-S,
128×160 LCD (the upstream design's framebuffer budget is 40 KiB RGB565),
about 4 MiB PSRAM.

Upstream project: https://github.com/Flee-Time/SM-B310E

The upstream OS already has:
- a small preemptive kernel and a working LCD/keypad UI;
- its own drawing primitives and 12×12 4-bit-alpha icons (not Android/LVGL);
- battery voltage and charger-state drivers;
- `battery_percent()`, `charge_state()`, and status-bar redraw tracking;
- Home, Menu, Settings, Music/Rockbox integration and other screens.

Relevant upstream files:
- `os/ui/ui.c` — status bar and screen rendering;
- `os/ui/gfx.c` — lightweight drawing primitives;
- `os/ui/icons.c` — compact icon bitmaps;
- `os/apps/home.c` — home/menu screens and battery information;
- `os/drivers/battery.c` — voltage, charger and percentage calculation.

## Shinpo visual direction

- Keep the 128×160 layout and keypad-first navigation.
- Dark near-black background, restrained violet accent, readable white text.
- Small flat icons; no blur, gradients requiring runtime shaders, animations,
  large images, or heavyweight UI framework.
- Use a compact home screen, a simple vertical menu, and clear soft-key labels.
- The concept in `concept.svg` is a static design preview, not a firmware image.

## One UI 7-inspired battery indicator

Use an original, compact capsule treatment rather than copying Samsung assets:
- rounded horizontal capsule with a dark outline and an interior fill;
- show a tiny numeric percentage only when the available width permits;
- violet/neutral fill at normal levels, amber at low level, red at critical level;
- show a small lightning glyph while `charge_state() == CHARGE_CHARGING`;
- show a full/charged state for `CHARGE_DONE`;
- use the existing `battery_percent()` and `charge_state()` data. Do not
  introduce a second battery estimator or extra ADC polling from the renderer.

## Power and rendering rules

1. Read battery/charger values in the existing UI update path, not while
   drawing individual pixels.
2. Redraw the indicator only when percentage bucket or charging state changes.
3. Keep the shape static: no pulse, shimmer, or per-frame animation.
4. Preserve the upstream battery polling cadence and dark-idle behavior.
5. Validate on the exact LCD panel; B310E units can ship with different LCD IDs.

## Current status

- [x] Isolated experiment branch created in Tajarib.
- [x] Static 128×160 UI concept added.
- [x] Battery visual specification added.
- [ ] Port the design into the upstream OS drawing code.
- [ ] Build with the upstream ARM toolchain and run QEMU UI tests.
- [ ] Hardware validation on the owner's exact B310E revision.

No bootloader, NOR, firmware image, or flashing behavior is changed by this
experiment. Do not flash anything from this folder.
