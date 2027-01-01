# Managed boot for one Garden

[Managed](Managed.prp) connects one [Sage controller](Controller.prp) to
one Lavender, eight Minions, one Lavender L2 and the Jasmine memory port.
The controller and mailbox stay live during Garden reset. This prototype
runs on one clock. The default Lavender profile is `cfg.standard`.
The firmware regression explicitly uses `C=cfg.small` to keep the
69 demand scenarios fast. The [direct boot top](Garden.prp) remains available
without the controller. `Managed<direct=true>` bypasses firmware release
for the nine built-in clients. The `smolRelease` output always follows
Sage's control register. The [Smol boot test](#external-smolrv64) connects
the same controller to both external CPUs.
See [ET-SoC-1 and Fragrant](ET_SOC.md) for the software interfaces that
can carry over and the startup failures to check.

```sh
make check
make MCU
make managed-boot
make compile DESIGN=managed
make synth DESIGN=controller PERIOD_PS=2000
make smol-core smol-caches smol-boot SMOL=../smolrv64
```

[The boot test](../tests/Managed.prp) loads a real RV64 program into
Sage SRAM. Sage loads a GPIO program into the optional MCU, releases it
and all nine Garden clients, then reads the first Minion instruction through debug
system bus access (SBA). It halts Minion 0,
polls for acknowledgement, reads its debug PC, checks the value and
resumes the hart. The test requires both a sibling and the MCU to retire
during the halt. Sage then answers a suspend message from a machine-mode
test source.
The backing store returns a loop instruction and stalls periodically.

## Boot contract

Assert `reset` for a cold start. `sageReset` resets the service tile and
its transaction sequencer while preserving scan settings and the entire
Garden control register, including both Smol release bits. During initial loading, leave `sageReset` low and
assert `hold` to stall the first refill. Present one 32-bit little-endian
`word` at a time with `load` and a 14-bit word `index`. Keep each
transfer stable until `loaded`. With `hold` asserted, pulse `scanSet`
with the desired `scanValid` and `scanPC`. Drop `hold` to boot.

The reset code at `0x70010000` loads the entry address and jumps to it.
The scan valid bit and address reset to zero. Without a valid override
the ROM selects the SPI flash window. The serial reader issues mode 0
command `03h`, a 24-bit byte address and eight data bytes per transaction.
Use `0x70000000` for an image loaded at SRAM word zero. The scan register
is 48 bits. The current Rocket tile rejects unaligned or above-32-bit
overrides with a sticky fault and selects flash. Executable firmware
currently has to reside in the SRAM or SPI window.

| Service address | Use |
| --- | --- |
| `0x60000000` | Read the selected entry PC |
| `0x60000008` | Garden control. Bit 0 releases the Garden, bits 1–8 enable Minions 0–7, and bits 9 and 10 release Smol 0 and 1 respectively |
| `0x60000010` | Read-only Smol status. Bits 0 and 1 record first retirement, bits 8 and 9 record faults, in slot order |
| `0x60000018` | Optional MCU control. Bit 0 releases only the MCU |
| `0x60000020`, `0x60000028` | Optional [MCU work mailbox](#mcu-work-mailbox), status and message |
| `0x60000030` | Read-only [chip reset cause](#reset-causes) |
| `0x60000038` | Power warning. Bit 0 pending (write 1 to clear), bit 1 current level |
| `0x60000040` | Sage-only [SPI sector command and result](#optional-shutdown-record) |
| `0x60000080 + 8 * slot` | Read-only start history for debug slots 0–12 |
| `0x60000200–0x6000021f` | Optional [persistent task record](INTERMITTENT.md#prototype-interface) with `withProgress=true` |
| `0x60001000 + 8 * n` | DMI register `n` in the low 32 bits |
| `0x60010000` | Chip-wide management mailbox |
| `0x68000000–0x68ffffff` | SPI instruction refills. Exclude any [reserved sectors](INTERMITTENT.md#external-flash-layout) from the firmware image |
| `0x70000000–0x7000ffff` | Private boot SRAM, data and instruction refills |
| `0x70010000` | Boot ROM entry, first 64-byte line implemented |
| `0x71000000–0x7100ffff` | Optional MCU SRAM, accessible by Sage before release or while halted |

Garden control resets to zero. A store replaces bits 10–0 together.
A load returns those bits with zeros above bit 10. While bit 0 is clear,
Sage can prepare either Smol bit and read it back, and both CPUs remain
in reset. After Garden release, `smolRelease[0]` and `smolRelease[1]`
drive the corresponding `SmolGroup.start` bits.

| Write | Lavender and all eight Minions | Smol CPUs released |
| --- | --- | --- |
| `0x1ff` | Enabled | Neither, preserving existing firmware |
| `0x3ff` | Enabled | Smol 0 |
| `0x5ff` | Enabled | Smol 1 |
| `0x7ff` | Enabled | Both |

To release another hart, read the register, OR in `0x200` or `0x400`
and write the result back. Keep the earlier release bits set while their
CPUs run. Clearing a bit does not drain outstanding requests or clean
dirty lines. Use these controls for startup only.

### Reset causes

Read `mcause` (CSR `0x342`) early in M-mode entry, before enabling
interrupts. A trap or CSR write can replace this value. The [RISC-V
privileged specification](https://docs.riscv.org/reference/isa/v20240411/priv/machine.html)
leaves the reset encoding to the implementation. [Fragrant](ResetCause.prp)
uses the [ESP32-S31 hardware codes](https://github.com/espressif/esp-idf/blob/master/components/soc/esp32s31/include/soc/reset_reasons.h)
for matching events. ESP-IDF's `esp_reset_reason()` [translates those
codes](https://github.com/espressif/esp-idf/blob/master/components/esp_system/port/soc/esp32s31/reset_reason.c)
into a separate application enum.

| Code | Meaning |
| --- | --- |
| `0x00` | No start recorded or unspecified cause |
| `0x01` | Power-on |
| `0x03`, `0x0c` | Software reset of system or CPU, respectively |
| `0x05`, `0x06` | System or CPU restart after PMU power-down |
| `0x07`, `0x08`, `0x09` | System reset from watchdog 0, watchdog 1 or RTC watchdog |
| `0x0b`, `0x0d` | CPU reset from main or RTC watchdog |
| `0x0f`, `0x13` | Brownout or power glitch |
| `0x10`, `0x12` | Chip RTC watchdog or super watchdog |
| `0x14`, `0x16`, `0x17` | eFuse CRC failure, USB JTAG or USB UART reset |
| `0x18`, `0x1a` | JTAG reset or CPU lockup |
| `0x1e` | Fragrant start under Sage control |
| `0x1f` | Fragrant reservation for future reset into SRAM restore firmware |

The reset controller supplies a five-bit `chipCause` throughout chip
reset, defaulting to power-on. A full outage followed by another power-on
starts a new history. Distinguishing a first start from a later outage
requires information that survives loss of supply. Firmware can keep
an [optional shutdown record](#optional-shutdown-record). For a Sage-only reset,
drive `sageCause` on the first asserted cycle of `sageReset` (default
`0x0c`). Chip reset takes priority. A continuing reset counts once.
The inputs model a platform reset controller. The prototype does not
contain the analog detectors or every reset source in the table.

In managed boot Sage sees the chip cause. Lavender, Minions, Smol and
the MCU see `0x1e` on a fresh Sage start. In direct boot the nine built-in
Garden clients see the chip cause, normally `0x01`. A clock ungate, debug
halt or resume without reset leaves the architectural cause alone.

Sage can read its original chip cause and a separate history word for
each [debug slot](#debug-coverage). Bits 7–0 give the latest cause,
15–8 the previous cause and 23–16 a start count that saturates at 255.
Higher bits read zero. For example, `0x020f18` in slot 0 means Sage started
twice, first from brownout and then from JTAG. A Sage-only reset preserves
the other slots. Chip reset clears all prior history. These records count
release events, including commands for optional Smol slots. Check
[first retirement](#smol-startup-status) separately. Re-enabling a Minion
without resetting its Garden resumes execution and does not count again.

Supply a synchronized, active-high `powerWarning` while the chip still
has power. Its sticky pending bit drives Sage's machine external interrupt
alongside the MCU mailbox. Check both sources before servicing either.
Write 1 to bit 0 at `0x60000038` after handling the warning. A live warning
wins over a simultaneous clear. Neither the interrupt nor its acknowledgement
changes the reset cause. Any time available to save state depends on the
external supply. [Service tests](../tests/Service.prp) cover the interrupt,
read-only history, reset priority and start accounting.

### Optional shutdown record

**Off by default.** Ordinary boot, reset, warning interrupts and CPU power
transitions never initiate a flash write. The ROM and release registers
have no dependency on the record. Firmware that opts in sets aside
`0x68fff000–0x68ffffff`, the last 4 KiB of a 16 MiB SPI NOR. Exclude
this sector from code, data and image updates. Provision it erased.
If any intervening firmware skips tracking, treat old records as stale.
The independent `withProgress` option uses the two preceding sectors
of this same external flash. It requires no on-chip nonvolatile memory.

The [RV64 example](../sage/firmware/Shutdown.prp) contains 70 consecutive
instructions. Copy them together to word-aligned Sage SRAM. Both entries
return through `ra`, use no stack and clobber `a0–a7` and `t0–t4`.

1. On chip boot, load and verify the [MCU image](#application-mcu) if
   present and release the MCU immediately. Then call `begin` at offset 0
   before starting tracked Garden work. It checks the previous session,
   verifies an open record and returns the previous state in `a0`. Save
   the address in `a1` for this session. If power fails before the record
   opens, early MCU activity can go unrecorded. A Sage-only reset can
   leave both the MCU and Garden running. Consult slot 0 and the release
   masks before deciding to start a new session.
2. On intentional chip shutdown, stop new work, drain outstanding I/O
   and complete any required cache flushes. Pass the saved address in
   `a1` to `finish` at offset 4. It returns zero after verifying the clean
   record or −1 on error. Do not resume work after closing the session.
   Do not call it on a power warning or an individual core suspend.

| `begin` result in `a0` | Interpretation |
| --- | --- |
| 0 | Blank sector. No previous session is known. |
| 1 | The last tracked session closed cleanly. |
| 2 | The previous session was still open. A crash or reset can produce the same evidence as a power loss. Check the reset cause as well. |
| −1 | Invalid record, I/O failure or power warning. No usable session address. Firmware decides how to recover. |

The example uses the first word of each 256-byte page. It programs
`0x13579bdf` on an even page and `0x2468ace0` on the following page
at shutdown. Separate pages keep each program away from the previous
record. It reads back each write and rejects gaps or partial words.
An already open session needs no new write. After eight complete pairs,
the next boot erases the sector and verifies every slot before reuse.
An interruption during rollover may lose prior history. A blank sector
always means unknown. Only the most recent tracked session matters.

#### SPI access from Sage

Issue an aligned 64-bit `sd` to `0x60000040`, then `fence iorw, iorw` and
`ld` the same register for the result. A load never replays a request.
For a 4-byte-aligned address `A` inside the reserved sector, use the
following command values.

| Operation | Value written | Successful result |
| --- | --- | --- |
| Read | `A` | Zero-extended little-endian word |
| Program | `(word << 32) \| A \| 1` | 0 |
| Erase sector | `0x68fff002` | 0 |

Bit 63 of the result indicates an error and starts set after reset.
The [controller](../sage/SpiNor.prp) rejects other encodings before
selecting the flash. It polls status (`05h`), issues write enable
(`06h`), checks the latch and sends page program (`02h`) or sector erase
(`20h`). It waits for BUSY to clear with a limit of 2,097,152 polls
per wait. Completion alone does not verify the contents. Always read
back. A pending or live power warning prevents starting a new program
or erase. A frame already underway can still commit. The shared port
blocks instruction refills and other Sage bus requests during a command.
Allow for erase latency before using this from time-sensitive firmware.

The platform must supply flash ready for instruction reads on chip
reset release. After a Sage-only reset that interrupted a write, the
controller checks BUSY before the next refill. SPI clock frequency is
the service clock divided by `2 * divider`. For example, at 500 MHz use
`Managed<divider=5>` or slower for the [W25Q128JV's 50 MHz standard
read limit](https://www.mouser.com/catalog/specsheets/Winbond-Electronics-Corporation_W25Q128JV_Series.pdf#page=66).
The single-clock prototype defaults to 4. Check timing, supply ramp,
endurance and protection settings on the selected part.

Run `make Shutdown` for the [pin-level tests](../tests/Shutdown.prp).
They simulate the Sage ROM, both firmware calls and NOR contents across
chip resets. They also exercise disabled tracking, interrupted program
and erase, protection, timeout, command bounds and XIP restart.

### Smol startup status

For slot `i`, [Sage](../sage/Service.prp) sets bit `i` on a retirement in
any lane and bit `8+i` on a fault from that CPU's fetch, load/store or
private cache path. Both flags can be set. A rejected first fetch can
set the fault bit alone. Shared errors without a CPU attribution stay on
the aggregate fabric fault output. The flags do not identify architectural
traps. Even an infinite loop can set the retirement bit.

The bits latch only during effective release. Dropping a slot's release
clears its history. Clearing Garden control bit 0 or cold reset clears
both histories. A Sage-only reset preserves them. Other bits read zero
and stores are denied. For example, `0x102` means Smol 1 retired, Smol 0
faulted and Smol 0 has yet to retire. The default nine-client top ties
both event inputs to zero unless an external group drives them.

Use aligned RV64 loads and stores for service MMIO. The debug ROM uses
the tile's debug page privately. [SharedCache](../jasmine/SharedCache.prp)
denies ordinary Garden transactions overlapping the control, DMI,
mailbox, SPI, either private SRAM or ROM ranges. The trusted mailbox source
has a separate interface. Drain clients before reasserting reset.

## Application MCU

`Managed<withMCU=true>` and `Controller<withMCU=true>` include one
[application MCU](../mcu/MCU.prp) per chip. The default is off. This
RV64 Rocket instance has its own firmware, instruction cache, 64 KiB
scratchpad and reset PC. Its provisional `mhartid` is 48. The MCU
occupies debug slot 12, after the existing Minions. It has no path to
Sage's control registers, DMI, RPMI or private SRAM.

1. At cold reset, the MCU waits for its first instruction refill. Its
   scratchpad slave stays accessible. Use aligned 64-bit Sage stores and
   loads at `0x71000000` to load and verify the image. Each operation
   completes two 32-bit scratchpad transfers.
2. Write 1 to `0x60000018` to begin execution at `0x71000000` as soon as
   the image is ready. After a power outage the MCU restarts from this
   entry even if the previous session ended unexpectedly. An absent,
   interrupted or damaged shutdown record adds no reset hold. Sage
   decides when to start Garden cores under the usual power and demand
   policy. Garden control and Sage tile reset leave MCU release unchanged.
3. For inspection, halt slot 12 and poll `dmstatus` before accessing the
   SRAM. Sage gets a denied response and a sticky service fault for a live
   access. Resume through DMI. The debug ROM executes `fence.i` before
   returning. To restart from the entry point, halt first, clear release,
   load the image and release again. Clearing release resets the tile.

[The MCU tests](../tests/MCU.prp) exercise two real Rocket instances
with independent images. The MCU uses ordinary RV64 stores and loads
at its last SRAM word, `0x7100fff8`. Sage checks the value independently.
The tests reject accesses just below and above the SRAM, an MCU write
to Garden control and a live read by Sage. They also check halt on
release before firmware runs. A second launch after an MCU-only reset
verifies that the SRAM image survives. Both cores currently share the
prototype clock.

The [`shutdown.mcu` example](../tests/Shutdown.prp) boots Sage and the MCU
three times. It checks that the MCU runs while Sage reads a blank,
interrupted or malformed shutdown record, with the Garden still off.

### MCU device map

The MCU can issue uncached, naturally aligned data loads and stores in
`[0x61000000, 0x62000000)`. Instruction refills cannot reach devices.
The [GPIO controller](MMIO.prp) owns the first 4 KiB page. Use 32-bit
`lw` or `sw` for these registers.

| MCU address | Access | Register |
| --- | --- | --- |
| `0x61000000` | Read | Synchronized input levels supplied on `pins` |
| `0x61000004` | Read/write | Output latch, exported as `gpioOut` |
| `0x61000008` | Read/write | Output enable, exported as `gpioEnable`. One bit per pin |

Both writable registers reset to zero on chip reset. The integrator
provides the pad drivers and synchronizers. Invalid widths, writes to
the input register and undefined offsets in the page are denied.

The second page holds the [work mailbox](#mcu-work-mailbox). Pages
starting at `0x61002000` reach `mcuDevice` on the controller and managed
tops. The MCU holds the byte address, write flag, eight byte enables
and lane-aligned 64-bit data until `mcuReply.ready`. Commit once on
`valid & ready`. Return read data on the selected lanes or assert
`denied`. The unconnected default denies the transfer. A denial sets
`mcuFault`, cleared on reset or withdrawing MCU release.

This local interface can host an I²C controller. SmolRV64's
`src/virtio_mmio.v` also uses a 4 KiB register page with byte strobes.
A future adapter must account for its 32-bit data path, configuration
accesses, IRQ and DMA.

### MCU work mailbox

With `withMCU=true`, [Work](Work.prp) holds one outstanding request.
The MCU names a service and specifies its desired and minimum acceptable
performance levels. **Sage chooses the workers** using its power limits
and the capabilities of the service. Only Sage can write the
Garden release register. The application interface is separate from RPMI.

| Operation | MCU address | Sage address |
| --- | --- | --- |
| Read status (0 idle, 1 pending, 2 answered) | `0x61001000` | `0x60000020` |
| Write a request / read the pending request | `0x61001008` | `0x60000028` |
| Read the answer / write an answer | `0x61001008` | `0x60000028` |
| Consume an answer by writing it back unchanged | `0x61001000` | — |

Use aligned 64-bit operations. Each side sees only its own addresses.

1. While idle, the MCU stores a request with the upper 32 bits clear.
   Hardware increments a 32-bit sequence number and places it in those
   bits for Sage. The pending request asserts Sage's machine external
   interrupt until Sage answers.
2. Sage reads the request, decides whether to grant work and returns the
   sequence in the upper word with its decision in the lower word. This
   raises the MCU's machine external interrupt. Firmware may also poll.
3. The MCU reads and consumes the answer. This clears its interrupt and
   frees the slot. Reads have no side effects. Early reads of the message,
   overwrites, partial transfers and stale replies or acknowledgements are
   denied. Check status before accessing a message.

Withdrawing MCU release discards any request or answer and preserves the
sequence counter. A Sage-only reset preserves the full slot and interrupt.
Restarting Sage firmware should check for pending work before changing
release bits. Sequence numbers wrap after 2³² posts. Cold reset clears both
processors and the counter.

The [managed.demand firmware](../tests/Managed.prp) uses this provisional
format for the low word of the request.

| Bits | Meaning |
| --- | --- |
| 7–0 | Service ID |
| 11–8 | Desired level, the highest level the MCU wants |
| 15–12 | Minimum acceptable level, with zero allowing any positive grant |
| 31–16 | Service argument |

The reply keeps the sequence in bits 63–32. Bits 31–16 are reserved and
zero. Bits 15–8 carry the reason and bits 7–0 carry the granted level.
**Check the reason before using the level.** A nonzero reply word alone
does not indicate success. Every rejection has level zero and leaves
Garden control unchanged.

| Reason | Meaning | MCU action |
| --- | --- | --- |
| 0 | Granted | Use the returned level |
| 1 | Power cap too low | May retry later if the budget changes |
| 2 | Unknown service | Select a supported service |
| 3 | Zero desired level or minimum above desired | Correct the range |
| 4 | Service cannot meet the minimum even at full power | Change service or requirements |

Sage checks the service ID, then the range, then the service's capability
before applying the power cap. A temporary power limit cannot mask a
permanent error. On success, Sage grants the highest supported level
within the requested range and budget. The MCU must consume the entire
tagged reply unchanged, including on failure. Any subsequent submission
receives a fresh sequence number.

For example, with a cap of 1, `0xa5cd1201` requests service 1 at level 2
and allows level 1. Sage returns `0x0001` in the low word. Raising the
minimum to 2 (`0xa5cd2201`) gives `0x0100`, eligible for a later retry.
Asking for service 2 (`0xa5cd2202`) gives `0x0200` even with a zero cap.
See the [low-power design](LOW_POWER.md) for the example worker assignments
and the scope of a grant.

## Debug coverage

[Debug](Debug.prp) implements a subset of the [RISC-V Debug Module](https://docs.riscv.org/reference/debug/v1.0/debug_module.html).
DM hart indices are stable and separate from architectural hart IDs.

| Index | Target | Current operations |
| --- | --- | --- |
| 0 | Sage | External halt, halt on reset, read DPC and integer registers, resume through the debug ROM |
| 1 | Lavender | Present, unavailable for debug |
| 2–3 | Smol | Reserved, reported nonexistent |
| 4–11 | Minion 0–7 | Thread 0 halt, reset-halt input, read DPC, resume |
| 12 | Application MCU | Halt, arm halt on release, read DPC, resume when configured |

Write `dmcontrol` with bit 0 set first. Select a hart with bits 25–16.
The implemented DMI registers include `dmcontrol`, `dmstatus`, `abstractcs`,
`command` and `data0/1`. Access Register supports 64-bit reads of
`0x7b1` and, on Sage, `0x1000–0x101f`. There is no program buffer,
abstract write or full debugger compatibility claim. Register `0x70`
reports timeout bits by hart. A fresh control request clears the selected
timeout. The default controller timeout is 4095 clocks.

The [JTAG transport](Jtag.prp) samples TCK, TMS and TDI on the service
clock. Allow at least four service clocks per TCK half-period. The IR
is five bits. DTMCS is `0x10`, DMI is `0x11` with a 41-bit DR. The
IDCODE is provisional. With `externalEnable` high, selecting DMI claims
the controller until Test-Logic-Reset or disable. A retained Sage reply
cannot block takeover. Resuming a hart takes an explicit request.
[Debug tests](../tests/Debug.prp) exercise the serial pins, takeover,
locked operation, timeout and SBA. [Service tests](../tests/Service.prp)
exercise SPI boot, SRAM boot, the debug return, all four Smol masks,
status retention, write denial and reset behavior.

`Managed` defaults to `sba=false`. The boot test opts in. The prototype
supports aligned 32- and 64-bit accesses in the running Garden's L2
window, `[0x80000000, 0x80020000)` by default. SBA and the Minion tap
alternate under contention and hold each selected transaction through
completion. Lavender keeps strict priority. This path does not flush
Minion L1s. Full coherent access from Sage and DMA is still pending.

## Mailbox and clock gating

[Mailbox](Mailbox.prp) implements a local register transport for the
[RPMI HSM_HART_SUSPEND message](https://docs.riscv.org/reference/rpmi/_attachments/riscv-rpmi.pdf#page=51).
The trusted source supplies effective privilege, physical address and
requester identity. Index 0 designates Lavender. Indices 1 and 2 are
reserved for Smol and disabled in this build. Other requesters and
non-machine modes are denied. Connecting this port to a real privileged
Lavender memory operation remains open. The test supplies that sideband.

| Offset | Application caller | Sage |
| --- | --- | --- |
| 0 | Write header with token in bits 63–48, low 48 bits `0x001000080005`. Read acknowledgement header when complete | Read request header |
| 8 | Write suspend type `0x80000000` in the high word and caller ID in the low word. Read status when complete | Read the two words |
| 16 | Write aligned resume address to submit | Read resume address |
| 24 | Read phase. Write zero to consume a reply or cancel a partial request | Read pending bit 0 and source at bit 8. Write token in bits 63–48 and status in bits 31–0 |

Phase 0 is empty, 1 and 2 collect the payload, 3 waits for Sage and 4
holds a private reply. A successful reply triggers a suspend pulse only
when consumed. Additional services, discovery, SBI software and the
standard shared-memory queue transport remain future work.

[Suspend](Suspend.prp) is a separate controller for one domain. The
adapter must freeze execution, serialize a complete context in index
order and confirm restore completion. The controller stores 64-bit
words in an always-on array. Its default 256 words are provisional.
It requires quiescence, drain and clean indications before gating.
The Mimosa configuration also requires all eight software flushes.
A wake during save cancels the operation. Debug wakes a stopped domain
and keeps the halt asserted through restore until acknowledged.

[Power tests](../tests/Power.prp) stop a real gated test counter,
clear the fixture's registers, then check restoration under backpressure.
They also race a wake against suspend entry, final drain and the first
sleeping cycle. See the [low-power proposal](LOW_POWER.md) for the
application MCU and wake policy.
The CPU context adapters, cache ownership interlocks and Garden-wide
L2 shutdown sequence still need implementation. The mailbox pulse is
exposed at the top. It cannot turn off a live CPU in this build. There
is no physical power removal.

## External SmolRV64

Set `SMOL` to the external checkout. Boot requires the 64-bit `hart_id`
input on `smolrv64_core` and `csr_file`. The tested checkout uses the
local hart ID changes on top of `31f1ab40`.
[The optional runner](../tools/smol.py) uses LiveHD for all HDL work.
Generated files stay in `$(OUT)/smol` and `$(OUT)/smol-boot`. LiveHD
currently accepts only one source language per invocation. The runner
exports the external Verilog to temporary Pyrope modules, then imports
them alongside Fragrant's Pyrope in the LiveHD simulator. The runner
only reads the external checkout. These tests exclude Smol's L2, FPGA memory
arbiter and SoC.

- `smol-core` compiles the Verilog CPU and its dependencies from `core/`
  and `src/`. The synthesis branch drops the simulation-only register
  seed. A generated include selects the generic trace-store RAM to avoid
  FPGA primitives.
- `smol-caches` connects the external instruction and data L1s to
  [SmolPort](SmolPort.prp) and a small Lavender cache hierarchy.
  The first [cache test](../tests/SmolCaches.prp.in) loads 42, dirties the
  line in one Smol D-cache and checks the new value through its I-cache.
  The second test adds a second Smol D-cache, host accesses and DMA.
  Both exercise bit 16 of the fetch tag because the upstream trace-store
  front end sends a zero tag during the boot tests.
  [Port tests](../tests/Smol.prp) cover synchronous half-rate advancement,
  stalls, address rejection, load tags and back-to-back requests.
- `smol-boot` runs five [tests](../tests/SmolBoot.prp.in). Three run RV64 data workloads at
  `0x80000000`. They check retiring instructions and PCs on all four
  lanes, load and store addresses and values, and dirty writebacks.
  Each CPU checks `mcause` against its boot mode, then executes
  `csrr t2,mhartid` and stores the result at `0x80000110`.
  The test checks the ID on each store, before a later CPU can replace it.
  An instruction-only test exercises startup diagnostics without a data
  store. The CSR test covers standalone zero and a value with bit 63 set.

| Test | Sequence | Required result |
| --- | --- | --- |
| `smol.boot` | The second D-cache stores 41 over a backing 17. One Smol CPU loads the word, increments it and stores to the adjacent word. | The peer reads 42 from the destination, 41 from the source and hart ID 46 for Garden 15. |
| `smol.pair` | CPU 0 increments 40 in place. CPU 1 starts after CPU 0's store is accepted and its program reaches the loop. It increments the same word. | The Garden 0 CPUs report 16 and 17. Coherent DMA reads 42, the original neighboring word and the final ID 17. |
| `smol.release` | Sage writes `0x1ff`, sets bit 10 and waits for status `0x002`. It waits for hart ID 17 at `0x80000110` via coherent SBA to order the data updates, then sets bit 9. | Status reaches `0x003`. Smol 0 sees Smol 1's update. DMA reads 42 and the final hart ID 16. |
| `smol.status` | Smol 1 loops. Reject Smol 0's first instruction fill. | Sage reads `0x002` then `0x102`. Neither CPU accesses data. |
| `smol.hartid` | Read `mhartid`, attempt a write, then read again. | Both 64-bit values survive unchanged and the write traps. |

[SmolGroup](SmolGroup.prp.in) connects one or two [CPUs](SmolCPU.prp.in)
to the two write-back D-caches. The L1s and CPUs advance every other
Garden cycle. Each I-cache uses the CPU's 17-bit fetch tag. Its requests
share the coherent line port with DMA. [SmolLSU](SmolLSU.prp) buffers
two read pulses because the LSU samples backpressure a cycle before
issuing. It announces each fast response tag one enabled edge early.
The store port waits for the D-cache to accept the store. Hold each
start bit high after release until the next cold reset.

The `retire` mask comes from the reorder buffer in both synthesis and
simulation. For the boot tests the runner also preserves the simulation-only
PC and instruction trace. It scopes `SYNTHESIS` to the register file to omit the optional
`+a1` seed. LiveHD loses the range of `NCOL_S` and the type of the
one-bit `fw` in the exported reorder buffer. The runner makes the
`[CB:0]` slice explicit and uses logical inversion for that bit in a
build-only copy. The runner also adds a `reset_cause` input to the staged
core and CSR file so the reset value of `mcause` follows the platform.
The standalone Smol build retains its original reset value. The runner
checks the upstream source patterns before editing.

These tests exercise bare machine mode in a 4 KiB window. The CPU
uses 33 physical address bits. The standalone Smol SoC ties `hart_id` to
zero. Fragrant supplies [one ID per CPU](GARDEN.md#ids-and-ports) from
the stable four-bit Garden index and the CPU slot. Both CPUs run the
same image under separate reset controls. Page walks,
uncached operations, cache-block operations and `fence.i` raise a test
fault. Interrupts and the speculative data port are disabled. The DMA
requester is a test driver. The release test connects the real Sage
controller and Smol CPUs to the small Lavender cache hierarchy. The
default managed Garden still has nine clients. Connect its `smolRelease`
to the group's `start` and return `smolRetired` and `smolFault` from the
group. The prototype samples both masks on the Garden clock. An
independent Sage clock will require a handshake to transfer the history.

The bridge serializes one active line transaction. It preserves each
D-cache slot through four 128-bit read beats or a write acknowledgement.
An out-of-window access latches a fault. Cache and CPU compiler warnings
remain visible, including ignored simulation tasks and shift-range
diagnostics.

### Local L1 coherence

Keep Smol's private data caches **write-back**. They participate in the
same coherent memory domain as Lavender's L1s and DMA. Lavender's L1D
writes through to the common L2. A Smol L1D can hold the only current
copy of a line. Minion L1s remain outside this protocol and still need
explicit software cache maintenance.

[SmolPeers](SmolPeers.prp.in) connects two unmodified external D-caches
through [SmolData](SmolData.prp.in) and [L1Fabric](L1Fabric.prp).
The [local directory](L1Directory.prp) tracks possible Smol copies and
a sole dirty owner per 64-byte line. The first request bit is Lavender,
bits 1 and 2 select the Smol ports and bit 3 selects a coherent uncached
requester. The prototype checks permission in front of each cache,
including on hits. Every requester holds its operation through completion.

| Operation | Ordering before grant |
| --- | --- |
| Read by the current owner or read of a clean line | Read locally or fill from L2 |
| Read by a different client of a dirty line | Clean the Smol owner with `ox_keep=1` and wait for writeback. The clean copy may stay shared |
| Smol store | Flush any peer copy, invalidate Lavender's L1D and L1I with `peerDrop`, and probe instruction copies. Only the writer may retain a dirty copy |
| Lavender or DMA store | Flush all Smol copies with `ox_keep=0` before the write. DMA uses the existing L2 tap to invalidate Lavender's L1s |

The controller releases flushed lines with `ox_rel` only after the writer
completes. A Smol store completes when accepted into its ordered store
queue. A following clean or flush queues behind that store. Evictions
can leave extra directory bits, which cause harmless additional probes.
Smol fills and writebacks can reach L2 while a conflicting requester
waits for a probe. The uncached port also orders instruction fills.
The integration fixture connects the instruction probe to `pb_v` and
`pb_pa` on a real Smol I-cache.

`make smol-caches` exercises 30 operations, including a silent store hit,
a byte-masked DMA update preserving dirty bytes, code invalidation, and
independent dirty lines owned by different caches. Smol D-caches advance
every other cycle. `make Ownership` checks delayed and split probe
acknowledgements, release timing, address rejection, Lavender priority,
failed writebacks and interference across packed directory rows.

The default directory covers 2,048 lines in a 128 KiB window. Each
of 128 SRAM rows packs 16 lines in three bit planes. The controller
registers the row before decoding it. Only the row-valid bitmap resets.
For a standalone timing check, run the following command.

```sh
make synth DESIGN=l1fabric TECH=lhdfake2n PERIOD_PS=250
```

With the packed rows, the fabric measured 6,896 cells and a 267.3 ps
estimated minimum period (−17.3 ps setup slack). The initial one-line
rows measured 16,840 cells and 337.2 ps. These are LiveHD pre-placement
estimates with Liberty wire loads. They exclude the CPUs and caches.
The 4 GHz target remains open.

This is a **serialized cache subsystem**. Lavender wins each new arbitration.
An operation already admitted completes first. Remaining work includes
connecting the external CPU group to managed boot, supporting speculative
loads, LR/SC and AMOs, recalling Smol owners on L2 evictions and external
probes, and connecting DMA devices. Multi-Garden coherence will need a
distributed directory in addition to this local directory.

## Remaining system work

- Start with one Garden. Keep the 4 GHz target for Lavender and Mimosa.
  Smol runs on synchronous alternate Garden cycles. Future Gardens each
  have a separate clock domain. The 2 GHz SoC and 500 MHz Sage require
  explicit clock crossings before these clocks become independent.
- Give each Garden its own coherent L2. Home each address at a directory
  slice and keep the home reachable during local shutdown. The old
  multi-Garden comparison tops still share the Garden 0 L2.
- Share coherent DMA and chip-wide VirtIO devices. Port the useful device
  logic and benchmark interfaces to Pyrope so workloads can run on either
  application core. Keep Minion L1 maintenance explicit.
- The production target is 48-bit physical addressing and Sv48 with a
  16 GiB memory model and 50 ns fixed latency. The current 32-bit Jasmine
  port and small test memories cannot represent the full target.
