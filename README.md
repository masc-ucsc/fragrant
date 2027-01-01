# Fragrant

Fragrant is a mobile SoC research platform from the [MASC group at UC Santa Cruz](https://github.com/masc-ucsc).
The SoC and native tests use [Pyrope](https://masc-ucsc.github.io/docs/).
The optional SmolRV64 CPUs and their L1s come from a separate Verilog checkout.
We use [LiveHD](https://github.com/masc-ucsc/livehd) to study how architectural changes affect verification,
simulation, synthesis, area and timing. The name is a nod to [XiangShan](https://github.com/OpenXiangShan/XiangShan)
(香山) and the Fragrant Hills near Beijing.

Read the [architecture guide](docs/architecture.html) for the system diagram,
[processor profiles](docs/lavender-perf.html), [verification coverage](docs/verification.html)
and [acknowledgements](docs/acknowledgements.html). The [open tasks](todo/index.html)
start with [booting all eleven Garden cores](todo/2t-smol.html). Open the HTML files locally.

A **[Garden](soc/GARDEN.md)** contains one performance Lavender and eight
Mimosa Minions. Start with [managed boot](soc/MANAGED.md) for one Garden
with its own L2 and the chip-wide Sage service processor. The separate
[Smol boot test](soc/MANAGED.md#external-smolrv64) runs one or two
SmolRV64 CPUs with private write-back D-caches and Lavender's L2.
The direct-boot [Jasmine](jasmine/Network.prp)
experiments below still use a single L2 across the chip. The target for
multiple Gardens is one L2 per Garden with an address-mapped directory.

| Gardens per chip | Performance cores per chip | Minions per chip | Planned efficient cores per chip | Make design |
| ---: | ---: | ---: | ---: | --- |
| 1 | 1 | 8 | 2 | [`garden`](soc/Garden.prp) |
| 2 | 2 | 16 | 4 | [`chip2`](soc/Chip2.prp) |
| 4 | 4 | 32 | 8 | [`chip4`](soc/Chip4.prp) |
| 16 | 16 | 128 | 32 | [`chip16`](soc/Chip16.prp) |

[Chip](soc/Chip.prp) instantiates the same [cluster](soc/Cluster.prp) in each
Garden. The performance cores use [WideSystem](lavender/performance/core/pyrope/WideSystem.prp)
in the `standard` Kunminghu v3 profile by default. The `small` profile is
for debugging. Garden 0 hosts the L2. The other performance cores
retain private L1s and forward their misses and stores to that L2.
Minions use it within the default 128 KiB window at `0x80000000`.
One address-mapped last-level cache backs the L2 and serves Minion traffic
outside the window. Private L1s require software-managed sharing. See the
[interface and coherence limits](soc/GARDEN.md) and [source credits](SOURCES.md).

[Sage](sage/README.md#boot-and-memory-map), the RV64 service processor,
resets at `0x70010000` just above its private 64 KiB SRAM. Application cores
cannot access Sage's SRAM or boot ROM, even in machine mode. The [address
map](soc/AddressMap.prp) keeps Fragrant's application DRAM and performance
core reset at `0x80000000`. The [ET-SoC-1 comparison](soc/ET_SOC.md)
describes Minion software compatibility and lessons for Sage firmware.
Each hart starts with a [reset cause](soc/MANAGED.md#reset-causes) in
`mcause`. Sage records the two latest starts per slot and can receive
an early power warning while the supply is still present. Firmware can
opt into a [shutdown record](soc/MANAGED.md#optional-shutdown-record)
in SPI flash to recognize an interrupted session after power returns.
An optional [task record](soc/INTERMITTENT.md) preserves useful work
across power losses using two other sectors of the same external flash.
An optional [RV64 application MCU](soc/MANAGED.md#application-mcu) runs
from separate SRAM beside Sage and controls [32 GPIOs](soc/MANAGED.md#mcu-device-map).
It can [request a service](soc/MANAGED.md#mcu-work-mailbox) while the Garden
is held in reset. [Sage firmware](soc/LOW_POWER.md) chooses which cores to
start based on the desired performance and power budget. The MCU can tell
from Sage's reply whether more power could make a rejected request feasible.

| Family | Standalone design | Entry point | Role |
| --- | --- | --- | --- |
| Fragrant-lavender | `performance` | [WideCore](lavender/performance/core/pyrope/WideCore.prp) | Wide XiangShan-derived CPU benchmark |
| Fragrant-sage | `sage` | [RocketTile](sage/pyrope/RocketTile.prp) | Standalone RV64 service processor with a 64 KiB data scratchpad |
| Fragrant-sage | `controller` | [Controller](soc/Controller.prp) | Firmware boot, SPI and shared Sage/JTAG debug |
| Fragrant | `mcu` | [MCU](mcu/MCU.prp) | Application controller with independent firmware and a local 64 KiB SRAM |
| Fragrant-sage | `suspend` | [Suspend](soc/Suspend.prp) | Per-domain context RAM and clock gate |
| Fragrant | `managed` | [Managed](soc/Managed.prp) | One Garden with service control and a mailbox |
| Fragrant | `l1fabric` | [L1Fabric](soc/L1Fabric.prp) | Local directory, coherent DMA and two write-back peers |
| Fragrant | `smolport` | [SmolPort](soc/SmolPort.prp) | Smol L1 line adapter for the Lavender tap |
| Fragrant-mimosa | `minion` | [minion_top](mimosa/pyrope/minion_top.prp) | Original single Minion benchmark |
| Fragrant-mimosa | `mimosa` | [Mimosa](mimosa/Mimosa.prp) | Eight Minions with their own L1s |
| Fragrant-jasmine | `jasmine` | [Jasmine](jasmine/Jasmine.prp) | Round-robin arbiter and response decoder, nine ports by default |
| Fragrant-jasmine | `cache` | [SharedCache](jasmine/SharedCache.prp) | Address-mapped LLC with a 16 KiB default |
| Fragrant-rosemary | — | [NPU plans](rosemary/README.md) | No implementation yet |

## Run the first experiment

Build the sibling LiveHD checkout once. The local Pyrope sources are
self-contained. Use GNU Make and Python 3.10 or newer.

```sh
(cd ../livehd && bazel build -c opt //lhd:lhd //lhd:lhd_simrt //tech/lhdfake2n:sized)
make check
make managed-boot
make garden-boot
make chip-boot
make synth
```

Set `LIVEHD=/path/to/livehd` to select another checkout. Override `LHD` for a
specific executable. The simulator needs its matching runtime. Generated
work directories, traces, RTL and reports stay under `build/`.

| Command | What it checks or produces |
| --- | --- |
| `make check` | Pyrope unit tests plus LiveHD verification of Jasmine arbitration, Sage isolation, L2 tap priority, L1 permissions, work mailbox ownership and task publication |
| `make managed-boot` | [Sage firmware](tests/Managed.prp) boots nine Garden clients, tests debug and suspend, and checks MCU performance requests under four power limits |
| `make MCU` | [Application MCU tests](tests/MCU.prp) for independent images, debug, SRAM bounds, warm reset, GPIO, delayed MMIO replies and stale work messages |
| `make Service Debug Power Smol` | Service boot, serial debug, privileged mailbox, context restore and Smol line and load handshakes |
| `make Shutdown` | Optional Sage firmware, cold restarts, SPI write protection, timeouts and interrupted flash operations |
| `make Progress` | [Intermittent computing](soc/INTERMITTENT.md) with Sage, the MCU, a pin-level SPI flash model and repeated power cuts |
| `make Ownership` | [Directory handshakes](tests/Ownership.prp) under backpressure without a Smol checkout |
| `make MinionISA` | [Minion software tests](tests/MinionISA.prp) for ET hart IDs, dirty line flush and eviction under stalls |
| `make smol-core smol-caches` | Optional [external Verilog checks](soc/MANAGED.md#external-smolrv64) using `SMOL=../smolrv64` and LiveHD |
| `make smol-boot` | [Smol boot tests](tests/SmolBoot.prp.in) with distinct hart IDs, Sage-controlled release, [startup diagnostics](soc/MANAGED.md#smol-startup-status), a competing cache and coherent DMA |
| `make garden-boot` | [Standard Kunminghu v3 Garden](tests/Kunminghu.prp) with all nine clients. The Minions read a value that the performance core stored in the shared L2 |
| `make garden-boot-small` | The [same workload](tests/GardenWorkload.prp) with the small debug profile used for fast managed, two-Garden and replay tests |
| `make chip-boot` | In the [two-Garden workload](tests/Chip.prp), eight Minions in each Garden read a store from the second performance core through the shared L2. |
| `make Network` | [Network test](tests/Network.prp) with contention, backpressure and repeated local IDs at every chip size |
| `make Sage` | [Sage tests](tests/Sage.prp) for reset, ROM protection and distinct SRAM and external DRAM accesses |
| `make performance-suite JOBS=8` | All [Lavender checks and guest benchmarks](lavender/performance/README.md#checks). The guest images require RISC-V Clang, LLD and llvm-objcopy. |
| `make compile-all` | Compile all local Pyrope tops sequentially. Use `make compile DESIGN=chip4` for a four-Garden chip. |
| `make rtl DESIGN=garden` | Emit Verilog from the selected Pyrope source under `build/rtl/garden/` |
| `make lean` | Check the [Lean 4 model](formal/Jasmine.lean) for eligibility, service, stall behavior and a full round of grants |
| `make compare` | Replay 512 LiveHD cycles on the same Jasmine controller in Verilator. Requires Verilator 5 and a C++ compiler. |
| `make compare DESIGN=garden` | Replay all 1,200 Garden cycles and compare the eight workload outputs at every cycle. |
| `make compare DESIGN=chip2` | Replay the 2,400-cycle cross-Garden test in Verilator. |

To lint the generated Garden RTL, give Verilator the LiveHD memory models.

```sh
make rtl DESIGN=garden
verilator --lint-only --top-module Garden -I../livehd/tech/rtl -Wno-fatal build/rtl/garden/Garden.v
```

This diagnostic run leaves warnings visible. The current generated RTL
triggers missing-pin, ascending-range, case-overlap, combinational-assignment
and possible combinational-loop warnings. Treat the result as an elaboration
check.

Run one unit group with `make Cache`, `make Bridge`, `make Performance`,
`make Network`, `make Mimosa`, `make Sage`, `make Shared` or `make Jasmine`. `Shared` runs random traffic from
the core and four tap clients through a small L2. Other tests cover dispatch ties,
age ordering, ALU opcode groups, a synchronous FIFO and packet routing.
Boot simulations run separately to keep the default test cycle short.

The Makefile passes `--set compile.unroll=true` to LiveHD for the WideCore
flows and the Performance tests. Without loop unrolling, the current compiler
reports a possible index of 6 or 7 in the six-way
[dispatch ranker](lavender/performance/backend/pyrope/DispatchRank.prp).
LiveHD still warns about unused position fields. The directed test checks
all six ranks on equal and increasing loads, plus reordering on arrivals.

[LiveHD Verify](formal/Jasmine.verify.prp) checks the actual switch using
induction after reset. Inspect `build/formal/jasmine/formal_report.json` for
each verdict and its assumptions. The [Sage isolation check](formal/SharedCache.verify.prp)
verifies that a Garden transfer overlapping Sage's memory cannot reach backing
memory or return data or success. See `build/formal/cache/formal_report.json`.
The [directory assertions](formal/L1Directory.verify.prp) check exclusive
ownership, probe and grant sequencing, error handling and bounds. See
`build/formal/directory/formal_report.json` for each property’s proof depth.
Lean checks a separate specification.
The Jasmine replay compares the grant and reply masks and the return handshake.
The Garden replay compares client admission, Minion retirement, performance core commit,
cache hits and misses, L2 tap grants, L2 fills and the workload error flag.
The two-Garden replay checks the two hart-specific loops, all Minion tap,
retirement and jump masks, and the error flag. All replays use the pre-edge
inputs from the LiveHD trace. The boot replays unroll loops when emitting RTL to avoid a Verilator
5.054 internal error on a variable bank index in the Minion data cache. See
`build/compare/<design>/` for logs and traces.

The Minion uses latches that open on the edge where a flop samples them. The
flop must read the old value. Verilator 5.054 evaluates `<=` in `always_latch` as
`=`, which it reports as `COMBDLY`, and the flop reads the new value. Before the
build, `compare.py` makes each of these latches use a copy of the clock that
changes one nonblocking update later. Apply the same rewrite before using
the emitted Minion RTL in Verilator for anything else.

The boot replays also sample the [rename queue](lavender/performance/backend/pyrope/Snapshot.prp)
underflow assertion on the rising clock edge. The immediate assertion can
see the advanced head with the previous dequeue signal while Verilator
settles the final pop. The predicate stays enabled. Both changes apply only
to `BootGarden.replay.v` and `BootChip.replay.v` in the replay directories.
None of these checks establishes whole-core equivalence
to the original Chisel or SystemVerilog designs.

## Bazel

Fragrant follows the sibling LiveHD Bazel version and compiler settings.
The default Bzlmod configuration builds the compiler and simulator runtime
from `../livehd`. To reuse the tools built in the quick start, run

```sh
bazel test --config=prebuilt //...
bazel test --config=prebuilt --config=all --local_test_jobs=2 //...
```

The first command selects the smoke tests. The second includes the boot tests
and local compilation targets. Each test writes to its own
Bazel temporary directory. Drop `--config=prebuilt` for a source build.
Use `--override_module=livehd=/path/to/livehd` to select another source
checkout. Local rc overrides belong in `.bazelrc.local`.

## Synthesis experiments

```sh
make synth DESIGN=jasmine                         # LiveHD BSYN, lhdfake2n sized
make synth DESIGN=jasmine MAPPER=abc              # ABC through LiveHD
make synth DESIGN=jasmine TECH=asap7              # ASAP7 RVT fast corner
make synth DESIGN=cache                           # standalone chip LLC
make synth DESIGN=performance PERIOD_PS=1250       # 800 MHz
make synth DESIGN=sage PERIOD_PS=2000              # 500 MHz
make synth DESIGN=garden                          # large experiment
```

`PERIOD_PS` is a positive integer clock period in picoseconds, default 1000
(1 GHz). The [runner](tools/synth.py) uses it for the region budget and
converts it to Liberty time units for the clock and 20% input and output
delays. It excludes reset ports and requests a cold run with
`lhd.incremental=false`. Check the `incremental` counters in the report
before comparing runtimes. The cache, Mimosa cluster, Sage and all chip sizes request
LiveHD's `synth.memory=sram` model for larger memories.

The default library is LiveHD's generated `lhdfake2n/sized/cells.lib`.
Override it with `FAKE_LIB`. For ASAP7, set `ASAP7_LIB` to a merged RVT FF
Liberty file, plain or gzipped. The local default is
`../lhdsuite/tech/asap7/asap7-rvt-ff.lib.gz`. Neither library is vendored.

Open `build/synth/<design>/<tech>/<mapper>/<period>ps/result.json` for
cell counts, area, timing coverage, setup slack, wall time and peak parent
memory. The adjacent `inputs.sha256` records the LiveHD executable, expanded
Liberty file, SDC and source files reported by LiveHD. Verify it from the
repository root with `shasum -a 256 -c path/to/inputs.sha256`. Runs with the
same settings reuse the output path. Archive the directory together with the
Git revisions before changing a baseline. Compare within one library, corner,
memory policy and clock target. These are pre-placement estimates. They
exclude measured power and routed parasitics. Large CPU and SoC runs can
require substantial memory.

## Extending Fragrant

Keep the CPU and GPU implementations in their family directories. Preserve
the original module names for comparisons. Add new bus adapters in `soc/`
and protocol changes in `jasmine/`. Shared CPU primitives live in
`lavender/chipyard/`. Add a top to the design list and source map in the
[Makefile](Makefile), then pair it with a directed test and record its
origin in [SOURCES.md](SOURCES.md).

Each family keeps its Pyrope under `pyrope/`. A core can add `sim/` for its own
native checks, `verif/` for formal properties and `synth/` for synthesis inputs.
Create only the ones that it needs.

Integrate the two SmolRV64 pipelines into managed boot and cover
speculative loads, atomic operations and directory recalls. Mimosa retains software-managed private L1s. See the
[bring-up plan](soc/MANAGED.md#remaining-system-work) for the remaining integration work. Match parameters, program images
and architectural checks on both sides of a Chisel comparison before
comparing simulation speed or PPA.
