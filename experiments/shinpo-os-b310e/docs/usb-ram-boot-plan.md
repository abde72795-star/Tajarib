# Shinpo USB RAM boot — staged implementation

## Safety contract
This path is RAM-only. The Android host must never issue NOR erase, NOR write,
boot-vector update, repartition, modem/DSP, RF-calibration, NV or IMEI commands.
A normal power cycle must return the B310E to its original Samsung firmware.
The SD card is not part of this workflow.

## Findings from pinned upstream
- Target: `Flee-Time/SM-B310E@5d79556d08b27ebaeaf046016761a2a83e503151`.
- `docs/flashing.md` retains a historical RAM-load procedure but explicitly
  warns that the old RAM-test OS was removed; it must not be copied blindly.
- The historical host sequence uses `spd_dump fdl nor_fdl1.bin 0x40004000
  fdl IMAGE ram`; it loads an image into PSRAM at `0x34000000` and jumps.
- The current B310E OS linker script places `.vectors` at `0x04000000`.
  Its startup code assumes that address is the identity-mapped PSRAM window.
  Thus the current `b310e-os.bin` is not yet proven compatible with direct
  FDL RAM loading at `0x34000000`.
- The upstream stock-RAM shim demonstrates that PSRAM aliases depend on
  MEM_REMAP and that changing aliases while executing from PSRAM is unsafe
  unless a trampoline is resident in IRAM. It is not a drop-in Shinpo loader.
- The pinned upstream `tools/spd_dump` folder contains Windows executables
  and the FDL binary, not an Android-ready USB host implementation.

## Stages
1. **Android USB probe:** detect VID:PID `1782:4d00`, request Android USB
   permission, open the device and inspect bulk endpoints. It sends no USB
   bulk payloads.
2. **RAM image contract (not implemented):** create an ARM926 IRAM-resident
   trampoline or correctly linked RAM image for the PSRAM alias and CPU entry
   contract. Validate address map, stack, cache/MMU state and entry point in QEMU.
3. **Android FDL transport (not implemented):** port the pinned
   `spd_dump`/FDL protocol to Android USB Host, initially allowing only device
   identification and RAM download. Do not expose NOR-writing commands.
4. **Hardware test:** verify exact chip ID, transfer and entry logs, screen
   banner and keypad echo. Reboot and confirm stock Samsung firmware returns.

## Current status
The USB probe APK is a connection diagnostic, not yet a RAM loader. The
firmware artifact is not yet declared RAM-bootable. No NOR command is included
in the probe and no physical-device boot has been claimed.
