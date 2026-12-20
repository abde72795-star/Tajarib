# Shinpo OS / SM-B310E — boot and memory-map audit

**Audit scope:** static source review of the pinned upstream revision
`Flee-Time/SM-B310E@5d79556d08b27ebaeaf046016761a2a83e503151` and the
isolated Shinpo experiment at
`abde72795-star/Tajarib@experiment/shinpo-os-b310e-ui`.

**Safety boundary:** this audit is read-only. It does not write NOR, alter the
boot vector, change modem/DSP firmware, touch RF calibration or NV/IMEI data,
or send radio transmissions.

## 1. What the current CI artifact actually is

The Shinpo workflow runs `bash build.sh os`, then publishes
`upstream/sdcard/payloads/b310e-os.bin`. The upstream
`scripts/targets/os.sh` builds `os/Makefile` and copies
`build/os/b310e-os.bin` into the SD-card payload directory.

The OS Makefile links with `os/link/os.ld` and uses
`arm-none-eabi-objcopy -O binary`. This is a **raw, position-dependent
PSRAM payload**, not a NOR image, not a bootloader, and not a complete
phone firmware package.

The prior successful CI artifact contained one file,
`b310e-os.bin`, 325,088 bytes. Its first little-endian word was
`0xe59ff018` (bytes `18 f0 9f e5`), consistent with the first ARM vector
instruction emitted by `os/arch/sc6530c/cpu.S`. This is a useful consistency
check, not proof of execution on the handset.

## 2. OS load address, entry point and memory map

Evidence: `os/link/os.ld`, `os/arch/sc6530c/cpu.S`,
`boot/boot.h`, `boot/main.c`, `boot/start.S`.

- The SD bootloader defines `LOAD_ADDR = 0x04000000` and
  `LOAD_MAX = 0x003f0000`.
- It reads the payload from `payloads/b310e-os.bin` (or the legacy
  `progs/` directory), copies it to `0x04000000`, checks that the first
  word has ARM instruction encoding, and calls `boot_enter(LOAD_ADDR)`.
- The OS linker script places its first section, `.vectors`, at PSRAM
  `0x04000000`; `.vectors` is explicitly kept first. The first vector
  loads the PC with `_start`.
- The linker reserves PSRAM through `0x043f2000` for the image region
  (length `0x3f2000`). The linker comments and boot constants identify:
  - fault record at `0x043f1f00`;
  - LCD framebuffer at `0x043f2000` (128 × 160 × RGB565);
  - MMU translation table at `0x043fc000`.
- The SD loader's `LOAD_MAX` is slightly smaller than the linker memory
  region, leaving the framebuffer and top-of-memory structures outside the
  payload file's allowed load range.
- `boot_enter` enters ARM/SVC mode with IRQ/FIQ masked, MMU and D-cache
  off, I-cache enabled and invalidated, high vectors selected, and the
  write buffer/TLBs handled. The OS startup in `cpu.S` is written to
  accept this boot contract; it masks interrupts, handles cache/MMU state,
  initializes stacks and BSS, configures the MMU, then calls `kmain`.

**Finding:** the existing payload's intended execution path is
SD-card bootloader → PSRAM at `0x04000000` → ARM entry. There is no evidence
that this payload is intended to be written directly to NOR.

## 3. Separate NOR bootloader layout

Evidence: `boot/boot.ld`, `boot/start.S`, `boot/boot.h`,
`boot/mkboot.py`, `docs/sdboot.md`.

- The bootloader is a separate image linked at `0x003fc000`.
- Its linker script limits the NOR region to 64 KiB and asserts that the
  early code stays below the 4 MiB boundary.
- The boot vector is the NOR word at offset `0x20`; the bootloader expects
  it to point to `0x003fc000`. The stock entry recorded in its header is
  `0x000046e4`.
- The image header contains the `B310BOOT` magic, image size, version,
  default mode, default program path and CRC-32 at offset `0x50`.
  `boot/mkboot.py` validates these fields and caps the image at 64 KiB.
- On its early no-key path, the loader chains to the stock entry. When it
  stays resident, it configures the NOR window, checks an end-of-image
  marker, initializes the menu and can load SD payloads.
- The upstream `docs/sdboot.md` records that this bootloader was flashed
  and tested by the upstream project author. That statement does **not**
  establish that this particular user's handset has that loader installed.

**Finding:** the NOR bootloader and the OS payload are two different images
with different addresses, formats and roles. Do not rename or pass
`b310e-os.bin` to a NOR-writing command.

## 4. Recovery and installation implications

The upstream source documents an SD-card boot path, but the loader itself
resides in NOR. If the handset already has the compatible loader installed,
the OS payload can be tested from a FAT32 SD card without replacing the
Samsung stock OS image. If it does not, the SD menu cannot be assumed to
exist; installing the loader would be a separate NOR modification.

The old `docs/flashing.md` contains historical instructions for the earlier
fpdoom `sdboot3.bin` loader. The current boot implementation is described
in `docs/sdboot.md`; the two procedures must not be mixed.

No NOR installation is authorized by this audit. Before any future NOR write,
the exact handset must have a verified full 8 MiB NOR backup (or validated
mirrored 16 MiB read), backup integrity checks, known boot-vector state,
and a tested restore path. The upstream `boot/mkboot.py backup-check`
implements checks for a full dump; it is not a substitute for possessing
and safely storing that dump.

## 5. DSP, modem, RF calibration and NV preservation

The Shinpo experiment's `native/apply.py` only patches UI palette and battery
rendering files in the OS source. The current workflow builds the OS target,
not the NOR bootloader. Neither the payload artifact nor the UI patch is
evidence that DSP firmware, modem firmware, RF calibration or NV data have
been backed up or validated.

Keep these areas out of scope:
- no writes to modem/DSP firmware;
- no writes to RF calibration, NV or IMEI-related storage;
- no experimental GSM transmission or registration code during boot tests;
- no NOR erase/write while the backup and restore process is unverified.

The OS startup currently calls `dsp_hold_reset()` and the DSP is documented
as unused by this OS path. That is not a guarantee that every later audio or
radio integration will preserve the original DSP behavior.

## 6. Validation still required

| Check | Current evidence | Status |
|---|---|---|
| CI builds OS payload | Successful Actions run #15, artifact inspected | Passed for compilation/package only |
| Payload address and entry contract | OS linker, vector/start assembly, bootloader source | Source-reviewed |
| Payload fits SD loader limit | Prior artifact 325,088 B vs limit 0x3f0000 | Fits by size |
| Bootloader image and CRC | Separate `boot/` build and `mkboot.py` path | Not built by Shinpo workflow |
| Bootloader QEMU end-to-end test | `boot/tests/test-boot.py` exists and requires a user's own NOR dump, QEMU and SD image | Not run |
| OS QEMU/self-tests | Upstream test infrastructure exists | Not run for this Shinpo artifact |
| Exact handset boot | No test evidence from the user's phone | Not verified |
| OTG Android transfer/flasher | No protocol or implementation in this experiment | Not implemented |

## 7. Safe next engineering step

Extend CI with non-destructive artifact checks: record the OS ELF/map,
verify the payload length against `LOAD_MAX`, verify its vector word, and
preserve the raw payload unchanged. Separately build the bootloader as a
CI-only artifact and run the available static/header/CRC checks. Run the full
boot QEMU test only when a verified, private NOR dump is available; never
commit or upload that dump.

Only after these checks should the project proceed to a RAM/SD boot test.
An Android OTG app must remain a transfer/diagnostic tool until a
device-specific, read-only identification and verified recovery protocol
exists.
