# Gardens and the shared L2

The [managed prototype](MANAGED.md) boots one Garden through Sage.
The direct-boot comparison tops below retain their original shared L2.
The multi-Garden target has one L2 and one clock domain per Garden,
with coherence through address-mapped directory slices.

Each [Garden](Garden.prp) has one performance Lavender and eight Mimosa
Minions. The [external CPU test](MANAGED.md#external-smolrv64) runs the
two planned SmolRV64 efficient cores on a separate Lavender cache hierarchy.
The Garden tops here still instantiate nine active clients.
The comparison tops share one clock, an active-high reset and a single L2.

```text
Garden 0 CPU + L1s ───────────────────────┐
Other CPUs + L1s ─ L1Link ──┐             ├─ L2 ─ Home ─┐
All Minions + L1s ─┬─ Tap ──┴─ Jasmine ───┘             ├─ GardenBus ─ LLC ─ memory
                   └─────── outside L2 window ──────────┘
```

[Chip](Chip.prp) accepts exactly 1, 2, 4 or 16 Gardens at elaboration.
Use a fixed top for a standalone compile, RTL export or synthesis.

| Make design | Pyrope top | Performance cores per chip | Minions per chip | L2s per chip |
| --- | --- | ---: | ---: | ---: |
| `garden` | [Garden](Garden.prp) | 1 | 8 | 1 |
| `chip2` | [Chip2](Chip2.prp) | 2 | 16 | 1 |
| `chip4` | [Chip4](Chip4.prp) | 4 | 32 | 1 |
| `chip16` | [Chip16](Chip16.prp) | 16 | 128 | 1 |

## IDs and ports

Each [cluster](Cluster.prp) uses the Garden index `g` as its performance
core's hart ID. Every [performance core](Performance.prp) starts at
`0x80000000`. The design default is the `standard` WideSystem profile.
Pass `C=cfg.small` explicitly for debug. See the
[configuration table](../docs/lavender-perf.html#pipeline).
[Minions](../mimosa/Mimosa.prp)
use shire `g + 1`, local IDs 0–7, thread 0. The common Minion reset
`vector` defaults to `0x80010000`. The [physical map](AddressMap.prp)
reserves `0x70000000–0x70010fff` for [Sage's private SRAM and boot ROM](../sage/README.md#boot-and-memory-map).

[SmolGroup](SmolGroup.prp.in) takes a stable four-bit `garden` index.
It assigns `mhartid` values `16 + 2*g` and `17 + 2*g`, reserving both
slots even when only one CPU is enabled. Across 16 Gardens, Lavender
uses IDs 0–15, Smol uses 16–47 and Minion IDs start at 64. Sage has
its own service address space and keeps its local hart ID of zero. The
optional [application MCU](MANAGED.md#application-mcu) uses ID 48.
Debug Module indices are [assigned separately](MANAGED.md#debug-coverage).
The [ET compatibility tests](ET_SOC.md#what-a-minion-program-can-use-today)
check both Minion hart ID CSRs for all 128 Garden and slot combinations.

Garden 0 occupies the low bits of each packed signal.

| Signal | Slice for Garden `g` | Meaning |
| --- | --- | --- |
| `pc` | 64 bits starting at `64*g` | Performance core PC |
| `commit`, `trap` | Bit `g` | Performance core events |
| `enable`, `retired`, `exception`, `tapped` | 8 bits starting at `8*g` | One bit per Minion, in local ID order |
| `grant` | 9 bits starting at `9*g` | Port 0 backs the L2 in Garden 0. Ports 1–8 carry local Minion traffic outside the L2 window. |

The other Gardens leave backing port 0 idle. Their performance cores reach
the sole L2 through the line network. `hit`, `miss` and `fault` are chip-wide.

## Shared L2

The default test address window covers 128 KiB starting at `0x80000000`.
Its length is `8*words` bytes, independent of the standard L2's 2 MiB
capacity. A performance core access outside the window traps.
Each Minion keeps its data L1 and a 32-byte instruction buffer. Inside
the window, its [Tap](Tap.prp) adapter rotates among the eight Minions,
converting Jasmine Get and Put requests into line accesses.

Garden 0 hosts the L2 beside its performance core. That core has strict
priority under the [L2 tap rules](../lavender/performance/README.md#sharing-the-l2).
Each other performance core keeps split private L1s. Its
[L1Link](../lavender/performance/cache/pyrope/L1Link.prp) forwards instruction
and data misses and write-through stores. A fence waits for the write slot
to drain. The [Jasmine network](../jasmine/Network.prp) rotates among
requesting Gardens and selects the local performance core first when it
and the local Minions are both waiting. It holds the chosen request until
completion. Sustained higher-priority traffic can delay a Minion indefinitely.

[Home](Home.prp) connects the L2 to the backing fabric. It issues one Get
per 64-byte fill and eight word Puts per dirty writeback. The standard
profile initializes 1,024 sets per bank in 1,027 cycles. The small debug
profile initializes 256 in 259 cycles.

## Address map and transfers

[GardenBus](../jasmine/GardenBus.prp) arbitrates first among Gardens, then
among local ports using [Jasmine](../jasmine/Jasmine.prp). Each arbiter
advances only after acceptance. One blocking [LLC](../jasmine/SharedCache.prp)
serves the entire chip. On multi-Garden chips `req.origin` identifies the
Garden. The fabric saves the local port until the last response beat.
On a single Garden `req.origin` is the local port. Both paths preserve
the five-bit `tl_source`. Endpoint 30 is the LLC and 31 is backing memory.

The LLC maps the half-open byte interval `[base, limit)`, by default
`[0x80000000, 0x100000000)`. Addresses outside the interval normally bypass it.
Both limits must be 64-byte aligned. The power-of-two `lines` parameter
defaults to 256, giving 16 KiB of data. Bits 5–3 select one of eight words
per line. The next `log2(lines)` bits select a set. Each line has a single
tag and eight valid bits. A miss fills the requested word. A conflicting
tag clears the other valid bits. A write goes to memory and invalidates
the matching word.

Sage's SRAM and ROM occupy `[0x70000000, 0x70011000)`. The MCU SRAM
occupies `[0x71000000, 0x71010000)`. Its local GPIO and [work mailbox](MANAGED.md#mcu-work-mailbox)
occupy `[0x61000000, 0x61002000)`. The L2 and LLC windows must exclude
all three ranges. Before lookup or bypass, the LLC checks
the whole transfer from every Garden port, regardless of privilege.
Any overlap sets the sticky `fault` flag and returns a denied response
without issuing a backing request. Reads and instruction fetches receive
the full number of zero data beats with `denied` and `corrupt` set.
Writes receive one denied acknowledgement.

[Managed](Managed.prp) has one [mailbox](Mailbox.prp) with a trusted
machine-mode client interface and a working Sage MMIO endpoint. See
[the current transport](MANAGED.md#mailbox-and-clock-gating). Regular
Jasmine packets cannot reach the mailbox, DMI or Sage control and
flash windows.

The planned SoC has **one RPMI mailbox per chip** for all 1, 2, 4 or 16
Gardens. It will carry [RISC-V Platform Management Interface (RPMI)](https://docs.riscv.org/reference/rpmi/_attachments/riscv-rpmi.pdf)
messages between machine-mode firmware and Sage. Its shared MMIO registers
will have the same physical addresses in every Garden, outside Sage's
private SRAM and ROM. The mailbox is independent of any individual
Garden's power state.

Every Lavender and Smol hart in every Garden may read and write the
mailbox in machine mode. The boot hart has no special role. Linux requests
Sage services through the Supervisor Binary Interface (SBI). Direct
supervisor-mode and user-mode accesses must fault. Minions and DMA engines
cannot access the mailbox. Sage's private SRAM and ROM remain inaccessible
to all Garden clients.

The current [Jasmine packet](../jasmine/Link.prp) carries no privilege
information. Mailbox integration must check both the requester and its
effective privilege at the source or carry both over a trusted hardware
path. On multi-Garden chips, the [bus](../jasmine/GardenBus.prp) sets
`origin` to the Garden index, which cannot identify the requesting hart.

The [packet](../jasmine/Link.prp) interface carries Get and Put requests.
Accept `req` when `reqValid && reqReady`. Each backing transfer carries at
most eight bytes. Honor the byte mask. Return a D beat in a later cycle
with `target=req.origin`, the same `tl_source` and size, and opcode 1 for a
read or 0 for a write. Hold the response while `rspReady` is low. The LLC
splits reads up to 64 bytes and routes each beat to the same requester.

## Planned power management

[Suspend](Suspend.prp) tests context save and clock gating in isolation.
Production core state and cache adapters remain to be connected.
The [application MCU](LOW_POWER.md) lives outside the Gardens. The
proposed fast wake path separates work requests from management messages.

Sage will control **five power domains per Garden**. Each Garden will
have one clock domain and one L2 shared by its cores.

| Domain | What powers down together |
| --- | --- |
| Lavender | The performance core and its private L1s |
| Smol 0 | The first efficient core and its private L1s |
| Smol 1 | The second efficient core and its private L1s |
| Mimosa | All eight Minions and their private L1s |
| L2 | The Garden's shared L2 cache |

### Suspend to SRAM

For deep suspend, save each affected hart's architectural state in SRAM
that stays powered outside the suspended domain. The image must support
resume without retention flops in the core. Include the resume PC,
privilege, integer registers, required CSRs and any live floating-point,
vector or core-specific state. Size the image for each core profile.
Sage's private 64 KiB boot SRAM remains inaccessible to application harts.

1. Linux requests suspend through [SBI Hart State Management](https://docs.riscv.org/reference/sbi/v3.0/ext-hsm.html).
   Machine-mode firmware coordinates with Sage through
   [RPMI HSM_HART_SUSPEND](https://docs.riscv.org/reference/rpmi/_attachments/riscv-rpmi.pdf#page=51).
   The message carries suspend and resume parameters. The SRAM image
   format is local to Fragrant.
2. Complete the state save while the hart still has a clock. After Sage
   acknowledges the request, the hart must reach a quiescent state.
   For Mimosa, software must flush all eight noncoherent L1s before the
   group stops. A flush leaves clean copies. Evict lines that another
   agent may modify while the domain is gated, or invalidate them before
   reuse. Wait for cache maintenance to complete.
3. Drain outstanding transfers and release private cache ownership.
   Sage waits for explicit save completion and quiescence before gating.
   Other domains can continue using the L2.
4. Stop the entire core clock. Keep wake detection and debug requests
   live outside the stopped domain. The first implementation targets
   clock gating. Physical power removal follows when LiveHD supports it.
5. On wake, restore the clock and recover the saved context before
   returning to the workload. Validate the restore path with a core reset
   while preserving the SRAM image, so surviving registers cannot hide
   an incomplete save. Observe the SBI resume contract for Linux harts.

### Garden shutdown

Keep the L2 powered while any client depends on it. Before shutting it
down, drain its transfers, write back dirty lines and release coherence
ownership. Directory homes for addresses used by other Gardens must remain
reachable even when the local L2 is off.

Sage can power down and restart any Garden, including Garden 0 and the
Garden that booted Linux. Sage and the chip-wide mailbox stay powered.
A shutdown must leave other Gardens able to use the mailbox without
waiting for a powered-down hart to collect a reply.

The current RTL shares one clock and places the only L2 in Garden 0.
Independent power-down requires removing that dependency. The current
Minion enable bits do not switch power.

## Planned bring-up debug

[Debug coverage](MANAGED.md#debug-coverage) lists the implemented
one-Garden subset and the available test commands. The system goal
is for Sage and external JTAG to share **one chip-wide [RISC-V Debug Module](https://docs.riscv.org/reference/debug/v1.0/debug_module.html)**.
Sage can select each Lavender, Smol and Minion individually. An external
debugger can also select Sage itself through the [JTAG Debug Transport
Module](https://docs.riscv.org/reference/debug/v1.0/dtm.html). Halting one
Minion leaves the other seven free to run in the same power domain. Hart
selection stays stable when a Garden powers down or restarts.

An always-on hardware arbiter gives **external JTAG priority over Sage**
when external debug is enabled and JTAG requests control. Only one
controller may drive the Debug Module Interface (DMI) at a time. Takeover
must work with Sage halted, in reset or unresponsive, without firmware
approval or an RPMI exchange. When external debug is disabled, JTAG
cannot interrupt Sage's access. Application harts and DMA engines cannot
drive the debug interface.

On takeover, block new Sage requests and capture any outstanding DMI
reply for Sage without waiting for Sage to consume it. Then grant JTAG
exclusive access. A command still running inside the Debug Module must
remain visible to the new owner. Changing owners must never replay a
command, deliver a reply to the wrong controller or resume a halted hart.

Sage must be able to request Debug Mode without target firmware, working
interrupts or an RPMI response. Support halt on reset for first-instruction
debugging, halt acknowledgement, inspection of the debug PC and registers,
and resume. A timeout must report failure if a wedged hart cannot
acknowledge a halt.

For a clock-gated hart, latch the request, restart its clock and deliver
the halt before normal execution continues. For a powered-off hart,
report it unavailable and allow Sage to arm halt on reset for the next
start. Debug halt alone does not establish that a hart is safe to power
down. A halted core may still need to answer coherence probes.

Sage now controls halt and resume on thread 0 of each [Minion](../mimosa/Tile.prp)
in the managed top. The direct-boot tops default these requests to zero. Lavender has
[triggers](../lavender/performance/backend/pyrope/Triggers.prp), but its
[CSR privilege check](../lavender/performance/backend/pyrope/Machine.prp)
sets the debug input to zero. The external SmolRV64 checkout at
`31f1ab40` has no apparent hart halt/resume interface in `src/`.

For bring-up, use JTAG to arm halt on reset for Sage, release reset and
check that its debug PC is `0x70010000` before any boot instruction retires.
Resume Sage and return control to its internal debug path. Test simultaneous
requests and takeover while Sage has an unread reply. With external debug
disabled, verify that JTAG cannot take ownership or halt any hart.

Test that Sage can halt a selected hart at reset, read its
debug PC, resume it and halt it again while interrupts are masked. Check
that another Minion in the same Garden keeps running when one Minion
halts. Repeat the selection across Gardens with the same local Minion
index. A missing acknowledgement must time out without blocking Sage.

## Sharing data

The [Smol cache subsystem](MANAGED.md#local-l1-coherence) exercises two
write-back D-caches in the same coherence domain as Lavender and DMA.
The sharing limits below describe the existing direct-boot comparison tops.

The shared L2 can serve data written by another Garden before it reaches
memory. A tap write drops the host L1 copies. Remote performance L1s and
Minion L1s receive no coherence probes and can retain stale or dirty data.
Use read-only images, disjoint writable lines, or explicit cache maintenance.
For a producer and a fresh reader, finish the producer's stores and fence
before enabling the reader. A fence alone cannot invalidate an existing
copy in another Garden.

The [Minion bridge](../mimosa/Memory.prp) waits for an instruction buffer
hit before accepting a fetch. It drives the F5 response four cycles after
the F1 handshake. The frontend captures it at F6. It supports aligned 32-
and 64-byte data fills and full-line writebacks in two 256-bit halves.
Unsupported ET-Link operations, out-of-range addresses, page walks and
neighbour barriers raise `fault`. The bare-metal bridge lacks cooperative
reads, uncached scalar data operations and atomics.

## Experiments

```sh
make Cache Bridge Shared Network
make compile DESIGN=chip4
make garden-boot
make garden-boot-small
make chip-boot
make compare DESIGN=chip2
make synth DESIGN=cache
make synth DESIGN=cache TECH=asap7
```

[Cache](../tests/Cache.prp) checks stalls, address boundaries, alias replacement,
write invalidation and Sage isolation across two Gardens.
[Bridge](../tests/Bridge.prp) checks instructions and data, including how
denied fetches and fills reach a Minion. [Shared](../tests/Shared.prp) sends random
traffic through a small L2, Tap, Home and a stalling memory.
[Network](../tests/Network.prp) tests both fabrics at all four sizes with
simultaneous requests, backpressure and repeated source IDs. It also checks
that a store arriving during a remote data miss can drain while the L1
holds off the returning fill.

The [Garden workload](../tests/GardenWorkload.prp) stores 42, reloads it and stores
a copy. All eight Minions load the copy after the fence. They jump outside
the L2 window to `0x80800000` only if they read 42. The
[two-Garden workload](../tests/Chip.prp) uses `mhartid` to select the
writer. Only hart 1 stores 42. The backing store holds 17 at that address
and rejects writes. All eight Minions in each Garden must make the jump. Both workloads
check that the cores make progress without faults, traps or exceptions.

Run the two boot replays to inspect the per-cycle traces in
`build/compare/<design>/native/sim/sim_debug.json`. The following milestones use the small debug profile and
include eight reset cycles. Tests allow the latency to vary.

| Milestone | One Garden (8 Minions) | Two Gardens (8 Minions each) |
| --- | ---: | ---: |
| First Minion used the L2 tap | 426 | 450 |
| All Minions used the L2 tap | 532 | 564 |
| All Minions retired instructions | 550 | 583 |
| All Minions read 42 and left the window | 818 | 946 |

### Standalone LLC synthesis

These BSYN results use the default 16 KiB cache, a 1 ns clock and 200 ps
input and output delays. Both reports had complete timing cell and
constraint coverage and zero unclocked flops.

| Library | Cells | Area (µm²) | Setup WNS (ps) | Interconnect estimate |
| --- | ---: | ---: | ---: | --- |
| lhdfake2n sized | 14,293 | 25,455.17 | +141.99 | Liberty wire loads |
| ASAP7 RVT FF | 15,709 | 68,568.13 | +154.79 | Pin loads only |

The SRAM areas and delays are estimates derived from each Liberty library.
Use each row as a baseline within that technology. Placement, routing and
the rest of the chip are outside the measurement. Both runs used LiveHD
executable SHA-256
`13a3dc95bff30c95c6a503becc3f14912cba803a828e04ed297eec09d1eb3db7`.
The [synthesis runner](../tools/synth.py) writes `inputs.sha256` and
`result.json` under `build/synth/cache/<tech>/bsyn/1000ps/`.
