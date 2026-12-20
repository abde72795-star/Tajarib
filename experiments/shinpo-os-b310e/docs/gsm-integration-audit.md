# Shinpo OS — GSM / stock modem integration audit

Audit date: 2026-12-20
Upstream: https://github.com/Flee-Time/SM-B310E
Audited ref: `main` = `5d79556d08b27ebaeaf046016761a2a83e503151`
Scope: source/documentation review only. No RF transmit, NV write, modem flash,
bootloader change, or handset operation was performed.

## Executive result

The repository contains substantially more GSM work than a simple SIM reader:
it has a native ARM-side GSM Layer 1 driver using the phone's TeakLite DSP
firmware and RF calibration from the handset's own NOR, live receive-only
cell acquisition, System Information parsing, cell selection/camping, and
CCCH paging/access-grant reception. The SIM reader is also implemented and
documented as phone-tested.

It does **not** yet contain a completed Layer 2/3 mobile stack or a complete
phone service. The source's own handoff table says registration/idle paging,
OsmocomBB L2/3, calls, SMS and normal transmit are not complete. Therefore
this firmware must not be described as supporting calls/SMS today.

## What exists in source

| Layer / feature | Evidence in upstream | Audit conclusion |
|---|---|---|
| SIM electrical driver | `os/drivers/sim.c`, `os/sim.h`, `docs/sim.md` | ATR, T=0 APDUs, ICCID and IMSI read are documented phone-tested. This is direct SIM access, not the GSM call stack. |
| DSP / stock GSM PHY | `os/drivers/dsp.c`, `os/include/os/dsp.h`, `docs/gsm-plan.md` | Boots the original DSP image and supplies original NV/calibration records from handset NOR at runtime. |
| ARM-side Layer 1 | `os/drivers/l1cell.c`, `os/l1cell.h` | Receive path includes power scan, FCCH/SCH, BCCH, SI 1–4/13 parsing, CCCH and cell camping. |
| Radio status UI | `os/apps/gsmstatus.c` | Receive-only diagnostic app; not a phone dialer or telephony service. |
| L1CTL adaptation | `docs/l1-osmocom.md` | OsmocomBB-style adapter is the intended bridge; several primitives remain unfinished or hardware-gated. |
| Layer 2/3 | `docs/l1-osmocom.md`, `docs/gsm-plan.md` | RR/MM/CC/SMS/LAPDm stack is not yet integrated as a working service. |
| Voice / call audio | `docs/l1-osmocom.md` | TCH mode, traffic channel and codec path remain to be built. |
| Registration / uplink | `docs/gsm-plan.md` | Not complete; transmit and registration must remain gated. |

## Critical distinction: what "keep the original modem" means

The upstream design does not appear to expose a ready-made AT-command UART
service to the new OS. The stock firmware's AT interpreter and full protocol
stack live in its compressed NOR image and depend on the stock ThreadX/SCI
runtime, memory layout, task system and paging model.

The new OS instead pursues a different architecture:

1. Keep the handset's original DSP firmware and RF calibration data in NOR.
2. Read/use those original radio assets at runtime; do not replace or patch
   them.
3. Implement the ARM-side L1 driver in the new OS.
4. Port/adapt OsmocomBB L2/3 and provide phone services above it.

This preserves the original DSP/RF assets, but it is **not** equivalent to
reusing the stock phone's complete proprietary GSM protocol stack. The latter
would require a large ThreadX/SCI compatibility environment or a stock-hosted
injected task; the upstream plan estimates the full shim is blocked by RAM
and recommends an injected stock task as the most realistic way to reuse all
stock services. That option conflicts with the goal of a fully independent OS.

## What is safe to do next

- Keep all NV and production data read-only. In particular do not write the
  IMEI item, RF calibration item, production data, EFS, or modem/DSP images.
- Continue receive-only Layer 1 validation and API design.
- Build a clean L1CTL adapter boundary around the existing `l1_api_t`.
- Port Layer 2/3 as a separate service, with strict memory and real-time
  budgets; do not put protocol parsing in the DSP interrupt handler.
- Keep registration, RACH, normal-power transmission, call setup and SMS
  transmission disabled until the missing L1 primitives, RF power control,
  ciphering, dedicated-channel scheduler, SACCH and traffic path are complete
  and separately reviewed.
- Test first in QEMU only for software plumbing. QEMU does not run the real DSP
  program and cannot prove network registration, calls, or RF behavior.
- Any on-device radio transmit test requires an explicitly approved, lawful,
  controlled test procedure. Do not transmit arbitrary bursts on a public cell.

## Important unresolved engineering question

The owner wants to retain the original Samsung modem/communications. There are
two different meanings:

A. Preserve the original DSP firmware + RF calibration, while Shinpo supplies
   its own ARM-side L1 and later an open L2/3 stack. This is the current
   independent-OS architecture, but calls/SMS are not ready.

B. Reuse Samsung's complete original GSM protocol services (SIM manager,
   registration, call control, SMS and AT/MN APIs). This likely means running
   the stock firmware as the modem OS and communicating with it through a
   carefully designed injected task or a much larger ThreadX/SCI compatibility
   layer. It is not a simple driver/API import.

Do not silently treat A as B. Before implementing telephony UI, the project
must choose which compatibility boundary is actually feasible while preserving
the user's requirement not to modify the original radio assets.

## Files reviewed

- `docs/gsm-plan.md`
- `docs/l1-osmocom.md`
- `docs/sim.md`
- `docs/os-design.md`
- `os/drivers/l1cell.c`
- `os/drivers/sim.c`
- `os/include/os/drivers.h`
- `os/Makefile`

## Status

Source audit complete. No new telephony code has been added by this audit.
No claim of working calls, SMS, registration, or successful over-the-air
transmission is made.
