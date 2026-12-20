# Shinpo OS — corrected GSM / modem integration audit

Audit date: 2026-12-20
Upstream repository: https://github.com/Flee-Time/SM-B310E
Audited commit: `5d79556d08b27ebaeaf046016761a2a83e503151`
Scope: source and documentation inspection only. No radio transmission, NV write,
modem flash, bootloader modification, or handset test was performed.

## Executive result

The pinned upstream contains more GSM implementation than the previous audit
recorded. In addition to the SIM and receive-side Layer 1 drivers, it already
contains a partial native GSM Layer 2/3 implementation and an on-air location
update integration path:

- LAPDm framing/link state machine: `os/net/lapdm.c`.
- Partial RR and MM message encoding/decoding: `os/net/rr.c`, `os/net/mm.c`.
- A location-update registration FSM: `os/net/gsm_reg.c`.
- An L1/SIM integration path for RACH, Immediate Assignment, SDCCH exchange,
  SIM authentication and cipher-mode handling: `os/net/gsm_lu.c`.
- A stock-DSP-backed Layer 1 API and SDCCH scheduler: `os/drivers/dsp.c`,
  `os/drivers/l1cell.c`, `os/include/os/dsp.h`, `os/include/os/l1cell.h`.

This is meaningful implementation, not a completed phone service. The upstream
L1CTL table still marks key functions incomplete or gated, and the on-air
location-update path explicitly requires a controlled hardware test. The
source does not establish that ordinary network registration, calls, SMS, or
voice traffic work reliably on the owner's handset.

## Corrected implementation inventory

| Component | Source evidence | Actual status |
|---|---|---|
| SIM electrical access | `os/drivers/sim.c`, `os/include/os/sim.h`, `docs/sim.md` | ATR, T=0 APDUs, ICCID and IMSI are documented as tested on phone. SIM GSM authentication primitive is implemented. |
| Original DSP / RF data | `os/drivers/dsp.c`, `os/include/os/dsp.h`, `docs/gsm-plan.md` | Driver reads the DSP image and calibration/NV from the handset at runtime. Do not replace, patch, or write these assets. |
| Receive Layer 1 | `os/drivers/l1cell.c`, `os/include/os/l1cell.h` | FCCH/SCH, BCCH, SI 1–4/13 parsing, RxLev, cell selection/camping and CCCH reception are implemented. The public cell helper API is explicitly receive-only. |
| Raw RX API | `l1_rx_read()`, `l1_pm_read()`, `l1_api` in `os/include/os/dsp.h` | Existing receive blocks and measurements can be consumed without introducing a second PHY implementation. |
| LAPDm | `os/net/lapdm.c` | Implemented link framing, establishment, sequence/ack handling, fill and self-tests. |
| RR / MM | `os/net/rr.c`, `os/net/mm.c` | Partial message support exists: Immediate Assignment parsing, selected RR messages, LU request, authentication and identity messages. This is not full GSM RR/MM coverage. |
| Registration FSM | `os/net/gsm_reg.c` | A pure state machine exists for LU request/accept/reject, identity, authentication and cipher-mode transitions. Unit-testable logic is not proof of network interoperability. |
| On-air LU integration | `os/net/gsm_lu.c`, `os/include/os/gsm_lu.h` | RACH → Immediate Assignment → SDCCH → LAPDm/MM → SIM authentication/cipher path is wired. It transmits and is explicitly gated for controlled hardware validation; do not invoke as part of a receive-only adapter. |
| L1CTL bridge | `docs/l1-osmocom.md` | Architecture and primitive mapping are documented, but no completed L1CTL transport/adapter implementation was found in the audited source tree. |
| Voice / TCH | `docs/l1-osmocom.md` | TCH traffic and audio path remain to be built. No working call/voice service is established. |
| SMS | Partial MM/RR/LAPDm pieces only | No complete SMS service/CP-RP-SM transaction path was verified. |

## Important correction to the previous audit

The previous version incorrectly stated that RR/MM/LAPDm and registration were
not present. That was too broad. The files above exist and contain substantial
code. The accurate statement is that **partial protocol components and a
registration integration path exist, but they are not a complete, verified
telephony stack**.

The upstream documents also distinguish source/compile/SDR verification from
real-phone network verification. In particular, `l1_uplink_post` and parts
of dedicated-channel operation are described as reverse-engineered or
compile-verified but hardware-gated. The L1CTL mapping table lists DM_EST,
SACCH, ciphering, power-control integration, TCH and handover as unfinished
or gated.

## Meaning of retaining the original modem

The independent-OS design retains the original DSP firmware and handset RF
calibration as runtime inputs, while Shinpo owns the ARM-side L1 and later
protocol/service layers. This is not the same as running Samsung's complete
proprietary ThreadX/SCI modem stack.

For this project the non-negotiable preservation boundary is:

- Keep the original modem/DSP firmware and RF calibration unchanged.
- Keep NV, IMEI, production data and EFS read-only.
- Do not patch or flash radio/modem partitions.
- Do not add 3G/4G protocol claims: the SM-B310E radio hardware is a 2G GSM
  platform; software cannot turn it into a 3G/4G modem.

## Next safe implementation step: receive-only L1CTL

Build a transport-neutral, receive-only L1CTL adapter around the existing
`l1_api`, not a new PHY and not a second GSM stack. Its first milestone should
support only:
- `RESET_REQ` for bounded DSP/L1 initialization and matching reset response.
- `FBSB_REQ` for FCCH/SCH acquisition and `FBSB_CONF`.
- `CCCH_MODE_REQ` for selecting the existing receive schedule.
- `PM_REQ` / `NEIGH_PM_REQ` for bounded receive-level measurements.
- `DATA_IND` for good downlink blocks, with frame number, ARFCN/band,
  channel/link metadata and receive measurements populated only where the
  source provides verified values.
- `ECHO_REQ` as a transport/parser diagnostic.

Hard-deny every transmit or state-changing radio primitive in this first
milestone: `RACH_REQ`, `EXT_RACH_REQ`, `DATA_REQ`, `DM_EST_REQ`,
`PARAM_REQ`, `CRYPTO_REQ`, `TCH_MODE_REQ`, `TRAFFIC_REQ`, GPRS uplink
requests and unknown message types. Never call `reg_lu_run()` from the adapter.
The existing `l1_api.access_post`, `uplink_post` and TX power functions must
remain unreachable from this receive-only boundary.

The adapter must validate packet length before reading any packed fields,
bound all ARFCN/range/count values, use explicit network byte order for L1CTL
fields, keep the DSP frame-ring serviced from a high-priority L1 worker, and
move serialization/transport work out of interrupt context. The L1CTL header
and structures must match the upstream OsmocomBB `include/l1ctl_proto.h`
revision used by the host client; do not invent a private wire format.

## Validation gates

1. Host unit tests for malformed/short/oversized L1CTL packets and every
   allowlisted/denied message type.
2. Unit tests for L1CTL field serialization, byte order, and frame-number
   conversion.
3. QEMU tests for parser/transport plumbing only. QEMU does not execute the
   real TeakLite DSP program and cannot validate radio behavior.
4. On-device receive-only test: DSP start, FCCH/SCH, BCCH/SI, CCCH and PM
   results; confirm no TX buffer/radio transmit primitive is reached.
5. Only after the receive-only bridge is stable should registration work be
   reviewed separately. It must remain disabled by default and use a separately
   approved controlled test procedure.

## Files reviewed

- `docs/gsm-plan.md`
- `docs/l1-osmocom.md`
- `docs/sim.md`
- `docs/os-design.md`
- `os/drivers/dsp.c`
- `os/drivers/l1cell.c`
- `os/include/os/dsp.h`
- `os/include/os/l1cell.h`
- `os/drivers/sim.c`
- `os/include/os/sim.h`
- `os/net/lapdm.c`
- `os/net/rr.c`
- `os/net/mm.c`
- `os/net/gsm_reg.c`
- `os/net/gsm_lu.c`
- `os/include/os/gsm_lu.h`
- `os/Makefile`

## Verification status

This is a source audit and corrected implementation plan. No new GSM adapter
code has been compiled or tested, and no radio operation was performed.
