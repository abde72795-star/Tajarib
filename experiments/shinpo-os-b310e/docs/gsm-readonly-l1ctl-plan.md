# Shinpo OS — receive-only L1CTL adapter implementation plan

Date: 2026-12-20
Target upstream: `Flee-Time/SM-B310E`
Pinned source: `5d79556d08b27ebaeaf046016761a2a83e503151`
Project branch: `experiment/shinpo-os-b310e-ui`

## 1. Objective

Expose the existing SC6530C/TeakLite receive-side Layer 1 to an OsmocomBB
host client using the standard L1CTL message ABI. This is a receive-only
development bridge. It is not the modem service, does not perform network
registration, and must not transmit RF.

The adapter is a protocol boundary only. It must call the existing `l1_api`
and existing receive helpers; it must not duplicate FCCH/SCH, BCCH, CCCH,
power measurement, DSP rings, or GSM PHY code.

## 2. Existing source APIs

From `os/include/os/dsp.h`:

- `l1_api.dsp_boot()`, `l1_api.start()`, `l1_api.run()`,
  `l1_api.poll()`, `l1_api.dsp_stop()`.
- `l1_api.rx_read(l1_rx_t *)`: returns 1 block, 0 empty, negative DSP error.
- `l1_api.pm_read(l1_pm_t *, max)` and `l1_api.pm_post(...)`.
- `l1_api.fcch_post(...)`, `l1_api.sch_post(...)`,
  `l1_api.burst_post(...)`, `l1_api.arfcn_index(...)`.
- `l1_api.fi_free()`, `l1_api.idle_post()`, `l1_api.ask_more()`.

From `os/include/os/l1cell.h`:

- `l1_cell_sync()`, `l1_cell_read()`, `l1_cell_idle()`,
  `l1_rxlev_measure()`, `l1_cell_select()`, `l1_cch_read()`.
- `l1_cell_t` carries the verified sync result, BSIC, FN offset, SI fields,
  cell identity, RxLev and suitability.

The raw `l1_rx_t` carries `hdr[9]` and `data[54]`. Its documented header
fields include block type, BFI, raw frame number and DSP cell tag. Do not
reinterpret undocumented header words as channel number, SNR or BER without
further source evidence.

## 3. Standard wire ABI

Use OsmocomBB's standard `include/l1ctl_proto.h` ABI, not a Shinpo-specific
packet layout. The audited host header defines:

- `struct l1ctl_hdr`: message type, flags, two padding bytes.
- `struct l1ctl_info_dl`: channel number, link ID, band/ARFCN, frame number,
  RxLevel, SNR, bit errors, FIRE CRC.
- `struct l1ctl_fbsb_conf`, `struct l1ctl_data_ind`,
  `struct l1ctl_pm_conf`, `struct l1ctl_reset` and request structures.

All multi-byte L1CTL values are serialized in network byte order as the
OsmocomBB host implementation expects. Do not cast untrusted packet buffers
directly to packed structs before checking the full message-specific length.

Pinned reference used for protocol inspection:
`osmocom/osmocom-bb` commit
`71c2958f912681cbf45dcef930c9ac5d064ee231`, file
`include/l1ctl_proto.h`.

## 4. Receive-only command policy

### Allowed in milestone 1

| Request | Behavior |
|---|---|
| RESET_REQ | Bounded DSP/L1 lifecycle; return RESET_CONF/IND only after the state transition actually succeeds. |
| FBSB_REQ | Validate band/ARFCN, run existing sync helper and return FBSB_CONF with result/BSIC/frame metadata. |
| CCCH_MODE_REQ | Select only a supported receive schedule; no uplink activation. |
| PM_REQ | Schedule bounded receive power measurements and emit PM_CONF records. |
| NEIGH_PM_REQ | Validate count and each ARFCN, measure sequentially within a fixed budget, emit NEIGH_PM_IND. |
| ECHO_REQ | Echo a bounded payload for parser/transport testing. |

### Explicitly denied

Reject with a protocol error or close the session for:
`RACH_REQ`, `EXT_RACH_REQ`, `DATA_REQ`, `DM_EST_REQ`,
`DM_FREQ_REQ`, `PARAM_REQ`, `CRYPTO_REQ`, `TCH_MODE_REQ`,
`TRAFFIC_REQ`, all GPRS uplink/TBF requests, `SIM_REQ`, and unknown
message types. `SIM_REQ` is not a radio transmit command, but it is excluded
from this milestone to keep the L1CTL adapter strictly receive-only and avoid
exposing APDU/key operations through a diagnostic transport.

No code path in this adapter may call `reg_lu_run()`,
`l1_api.access_post()`, `l1_api.uplink_post()`,
`l1_api.dm_est()`, `l1_api.dm_sched()`, or any TX power control API.

## 5. Internal architecture

Keep four responsibilities separate:

1. **Transport framing** — byte stream to complete bounded L1CTL packets.
2. **L1CTL parser/dispatcher** — validates header, type, flags, payload size,
   field ranges and allowlist.
3. **Receive session** — owns the current sync/cell state and calls the
   existing receive-only L1 APIs.
4. **Serializer** — emits standard L1CTL indications and confirmations.

The DSP/L1 worker owns all timing-sensitive calls. The transport thread must
not block or execute L1 operations. It submits bounded requests to the worker
and receives bounded responses through a queue. No heap allocation is
permitted in the DSP interrupt handler.

## 6. Transport decision — source-verified

The pinned source has `os/drivers/usb.c`, `usb_msc.c` and
`usb_rndis.c`; no CDC-ACM driver or CDC endpoint was found. The existing
network stack exposes TCP server APIs through RNDIS:

- `net_start()`, `tcp_listen()`, `tcp_accept()`, `tcp_read()`,
  `tcp_write()`, `tcp_flush()`, `tcp_close()`.
- The current TCP shell uses ports 23 and 2323. Reserve a separate port for
  the L1CTL service (proposed 4242; confirm it is unused before implementation).

The inspected OsmocomBB host implementation
(`src/host/layer23/src/common/l1l2_interface.c`, commit
`71c2958f912681cbf45dcef930c9ac5d064ee231`) uses a Unix stream socket and
frames every L1CTL packet as a **16-bit network-byte-order length followed by
that many message bytes**. A small host-side TCP-to-Unix-socket bridge can
therefore connect OsmocomBB's expected local socket to the phone's RNDIS/TCP
service without changing the L1CTL ABI.

Implementation requirements:
- Treat TCP as a byte stream: implement `read_exact(2)` for the length and
  `read_exact(len)` for the packet body; handle partial reads and disconnects.
- Reject zero-length packets and lengths above the OsmocomBB 256-byte host
  limit before allocating or copying.
- Serialize replies with the same 16-bit network-byte-order length prefix.
- Use a dedicated listener, not the interactive shell port; one client at a
  time for the first milestone.
- Do not add a CDC-ACM implementation just for this bridge. RNDIS/TCP is the
  existing transport and requires less hardware/USB change.
- The TCP worker must submit validated requests to the high-priority L1 worker;
  it must not run time-critical DSP/L1 scheduling itself.

## 7. First implementation files (proposed)

- `os/net/l1ctl_rx.c`: parser, allowlist and dispatcher.
- `os/include/os/l1ctl_rx.h`: bounded request/response API.
- `os/net/l1ctl_wire.c`: L1CTL serialization helpers.
- `os/tests/test-l1ctl-rx.c`: host/QEMU parser and policy tests.
- transport glue only after CDC-ACM/RNDIS choice is confirmed from source.

Do not add these files until the USB transport and existing thread/queue
interfaces have been verified against the pinned source. This avoids a
speculative transport implementation or a fake adapter that compiles but
cannot talk to an OsmocomBB client.

## 8. Test matrix

- Short header, truncated message, oversized message and unknown type.
- Each allowed request at min/max valid length.
- Every denied request; assert no TX API invocation.
- Invalid band, ARFCN, count, flags, frame number and enum values.
- Endian round-trip for ARFCN, frame number, RxLevel and PM records.
- Ring pressure and request timeout: no deadlock, no unbounded queue growth.
- DSP error propagation: no false RESET/FBSB success.
- QEMU validates parser/transport plumbing only. Real DSP behavior requires
  receive-only testing on the handset.

## 9. Acceptance criteria

Milestone 1 is complete only when:

- parser and serializer tests pass;
- all TX-related requests are rejected and covered by tests;
- the adapter uses only verified receive APIs;
- transport framing is interoperable with the pinned OsmocomBB host;
- QEMU test passes;
- a handset test confirms sync/BCCH/CCCH/PM while a TX-call counter remains
  zero and the TX buffers remain untouched.

Until then, label the feature **L1CTL receive-only adapter — design stage**.
Do not expose a dialer, SMS UI, or a "registered" status based on this bridge.
