# Shinpo OS — SM-B310E native firmware experiment

This is an isolated experiment in Tajarib. It targets the **Samsung SM-B310E
feature phone**, not Android.

## Architecture

- Target SoC: Spreadtrum SC6530C, ARM926EJ-S (ARMv5TE).
- Native implementation: freestanding C firmware, built with
  `arm-none-eabi-gcc`.
- Display: 128×160 RGB565 framebuffer.
- UI: upstream OS drawing primitives and keypad-driven screen stack.
- No Android runtime, APK, launcher, ART, Android recovery, or Android ROM.

The upstream project is:
https://github.com/Flee-Time/SM-B310E

It already provides the kernel, LCD/keypad/SD/battery/charger drivers, native
UI, storage, apps, and QEMU machine model. We are reusing those hardware-
specific foundations rather than inventing drivers or polling the hardware
again from the UI.

## Current experiment

- [x] Isolated branch: `experiment/shinpo-os-b310e-ui`.
- [x] Static 128×160 visual concept: `concept.svg`.
- [x] Native C battery capsule implementation:
  `native/os/ui/shinpo_battery.c` and `shinpo_battery.h`.
- [x] Exact upstream integration notes and pinned patcher:
  `native/INTEGRATION.md` and `native/apply.py`.
- [x] GitHub Actions firmware build workflow added.
- [ ] Confirm CI build succeeds and inspect its firmware artifact.
- [ ] Run the upstream UI/QEMU tests.
- [ ] Validate on the exact physical phone and LCD revision.
- [ ] Validate on the exact physical phone and LCD revision.

## Boot and installation safety

The upstream project documents an SD-card boot/menu path that can launch
payloads while retaining a route to the stock firmware. That is the preferred
first hardware test. This experiment does not replace the Samsung bootloader,
write NOR, or produce a flashable image. The Android phone is only a later
development/transfer host over OTG; it does not execute Shinpo OS.
