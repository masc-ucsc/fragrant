# Sources and acknowledgements

The [acknowledgements page](docs/acknowledgements.html) connects these
sources to the design, papers, manuals and interface specifications.

Fragrant builds on the hardware projects below and on MASC's Pyrope
ports, tests and mixed-SoC integration work. Please credit the corresponding
original projects when publishing results. Upstream revisions identify design
references. Changes of language, configuration and integration can affect
behavior and performance.

## Reproducing the Pyrope baseline

The 202 XiangShan files and the native checks under `lavender/performance/sim/`
come from `xs/` at MASC revision `c7d45d561dc8d542100767c1ad3ff287dc3c07c3`.
The six retained Chipyard files and 148 Minion files come from
`942d423208347a12df1ba9ff0a3652c42e2f61b1`. The source repository keeps these
files in `pyrope2/` directories. Here they are named `pyrope/`. Local changes
are described below. Keep the relative import paths when refreshing a family.
Run `make compile-all`, `make check`, `make garden-boot`, `make chip-boot` and the three replay tests after a refresh.

## Lavender

* **Performance** — The [OpenXiangShan project](https://github.com/OpenXiangShan/XiangShan)
  and [XSCache](https://github.com/OpenXiangShan/XSCache). We thank the Institute
  of Computing Technology, Chinese Academy of Sciences, Peng Cheng Laboratory,
  Beijing Institute of Open Source Chip and the XiangShan community.
  [This partial port](lavender/performance/) follows Kunminghu v3
  `d42c05513be1dc1dee9e1541bbcc8bbf85ed3dc2` and the coupled L2 sources at
  `823359466494eb56dce7d8ce1496d9f58c0c1da3`. It includes the wide model
  and a single-issue architectural integration.
  Fragrant adds the L2 tap and the link from remote L1s, listed under
  [local changes](lavender/performance/README.md#local-changes). See the
  [XiangShan license](lavender/performance/LICENSE) and the
  [Apache terms](licenses/Apache-2.0.txt) for SiFive portions of XSCache.
* **Shared CPU logic** — [Chipyard](https://github.com/ucb-bar/chipyard),
  [Rocket Chip](https://github.com/chipsalliance/rocket-chip) and
  [Berkeley HardFloat](https://github.com/ucb-bar/berkeley-hardfloat).
  We acknowledge the UC Berkeley and SiFive contributors to the generators,
  processor utilities and floating-point logic. The [shared Pyrope files](lavender/chipyard/)
  cover compressed instruction expansion, CSR addresses, atomics and floating-point
  operations. The local AMO helper keeps the unmasked
  operation used by the performance core and Sage. See the
  [Chipyard](licenses/Chipyard.txt), [Rocket Chip](licenses/Rocket-Chip.txt),
  [HardFloat](licenses/HardFloat.txt) and [Apache](licenses/Apache-2.0.txt) terms.

## Sage

[Sage](sage/README.md) uses MASC's configurable Pyrope port of
[Rocket Chip](https://github.com/chipsalliance/rocket-chip). The 45 files
under [sage/pyrope](sage/pyrope/) are the transitive imports of `RocketTile`
and the tile itself from `lhdsuite/rocket/pyrope2` at revision
`6ed11221c60eb3f5225ea9dcecd20ed80dc30598`. Local imports use the existing
[Chipyard helpers](lavender/chipyard/pyrope/). The default profile selects
RV64 and 64 KiB of data scratchpad. Sage uses the [Fragrant address
map](soc/AddressMap.prp) for reset, the private ROM and SRAM, and external
access to application DRAM. Fragrant adds a debug-mode PC and register
read path to the copied tile and supplies its own [service wrapper](sage/Service.prp),
[shared controller](soc/Controller.prp) and [SPI reader](sage/SpiRead.prp).
The [reset cause table](soc/ResetCause.prp) follows Espressif's
[ESP32-S31 hardware encodings](https://github.com/espressif/esp-idf/blob/master/components/soc/esp32s31/include/soc/reset_reasons.h)
with two local extensions.
The [application MCU](mcu/MCU.prp) uses another instance of this Rocket
tile with independent reset and scratchpad addresses. Its loader and
[two-core tests](tests/MCU.prp) are local to Fragrant.

The [simulation harness](sage/sim/BootROM.prp) comes from `rocket/sim/BootROM.prp`
at the same revision, with a relocated ROM and one uncached test word.
The [Sage tests](tests/Sage.prp) adapt `rocket/sim/scratchpad_geometry.prp`
and check the Fragrant memory map on the selected tile.
See the [Rocket Chip license](licenses/Rocket-Chip.txt) and the shared
CPU credits above.

## SmolRV64

[The optional integration runner](tools/smol.py) reads the separate
`../smolrv64` checkout, tested at `31f1ab40` with the local `hart_id`
input wired through to `src/csr_file.v`. It uses `core/smolrv64_core.v`,
`core/rv_icache.v`, `core/rv_dcache.v` and their dependencies under `core/`
and `src/`. No upstream RTL is vendored. The [line adapter](soc/SmolPort.prp),
[cache wrappers](soc/SmolPeers.prp.in), [L1 directory](soc/L1Directory.prp),
[load adapter](soc/SmolLSU.prp), [CPU adapter](soc/SmolCPU.prp.in) and
[Smol group](soc/SmolGroup.prp.in) are local to Fragrant, as are the
[cache](tests/SmolCaches.prp.in) and [boot](tests/SmolBoot.prp.in) tests.
For boot, the runner makes two width-preserving edits to a temporary copy
of the upstream reorder buffer and supplies a platform reset-cause port in
the temporary core and CSR file. See [the build notes](soc/MANAGED.md#external-smolrv64).
The performance cache hierarchy accepts a local peer invalidation without
forcing a data write to the L2.

## Mimosa

The [Minion implementation](mimosa/pyrope/) is a Pyrope adaptation of
Ainekko's [CORE-ET](https://github.com/openhwfoundation/core-et) Minion
and its vector unit. We acknowledge the original Esperanto Technologies
design and Ainekko's work on the translated SystemVerilog. See the
[original Erbium RTL and documentation](https://github.com/openhwgroup/core-et/tree/erbium).
The translated top is `hw/ip/minion/rtl/minion_top.sv`, introduced in
`40d9de263cecca90d223fff9ffc8c9c15e4b85aa`. Fragrant carries only the 148
Pyrope source files from the maintained Minion implementation. It includes
no upstream HDL testbench or SystemVerilog copy. The eight-tile wrapper,
instruction buffer and [ET-Link bridge](mimosa/Memory.prp) are Fragrant
additions. Thread 0 now exposes the saved debug PC from the CSR file
through the Minion hierarchy. The fetch timing and trace enable follow the MASC Minion program
harness and the original CORE-ET frontend pipeline.

Fragrant's [Minion instruction tests](tests/MinionISA.prp) exercise the
CSR encodings and behavior described in the [ET-SoC-1 manual and
ET-Platform references](soc/ET_SOC.md). These are local programs and
require no ET firmware, headers or toolchain.

The [instruction buffer](mimosa/pyrope/prim_rf_1r1w_diff_preview.prp)
samples its write-enable mask on the rising edge of the preview clock.
The original low-transparent latch races the falling-edge data capture in
Verilator 5.054. The [buffer test](tests/Bridge.prp) checks the first two
instructions of a fill. Account for the changed storage element when
comparing area and timing with the original port. In
[vpu_ctrl](mimosa/pyrope/vpu_ctrl.prp) one debug event bit has an explicit width,
which the current LiveHD requires. Its value does not change.

Copyright (c) 2026 Ainekko. See the [CORE-ET notice](licenses/CORE-ET-NOTICE.txt)
and [Apache License 2.0](licenses/Apache-2.0.txt).

## Jasmine and the system

The [packet record](jasmine/Link.prp) adapts MASC's mixed-SoC `mixed_packet`
and uses the TileLink conventions of [Rocket Chip](https://github.com/chipsalliance/rocket-chip)
and [Chipyard](https://github.com/ucb-bar/chipyard). The [Jasmine controller](jasmine/Jasmine.prp),
[chip network](jasmine/Network.prp), [Garden interconnect](jasmine/GardenBus.prp),
[shared cache](jasmine/SharedCache.prp), [performance wrapper](soc/Performance.prp),
[L2 home](soc/Home.prp), [tap](soc/Tap.prp), [remote L1 link](lavender/performance/cache/pyrope/L1Link.prp)
and [chip integration](soc/Chip.prp) were written for Fragrant, as were the
[Garden](tests/Garden.prp) and [two-Garden](tests/Chip.prp) workloads.
All chip sizes use external backing memory. Rosemary has no source IP yet.

## Research tools and technologies

* [MASC](https://github.com/masc-ucsc) develops [Pyrope](https://masc-ucsc.github.io/docs/)
  and [LiveHD](https://github.com/masc-ucsc/livehd). LiveHD supplies the compiler,
  simulator, verification flow, mapper and [synthetic lhdfake2n library](https://github.com/masc-ucsc/livehd/tree/master/tech/lhdfake2n).
  Fragrant adapts its Bazel settings and uses its C++ formatting and analysis
  configuration under the [LiveHD license](licenses/LiveHD.txt).
* [ASAP7](https://github.com/The-OpenROAD-Project/asap7) is the predictive
  technology from Arizona State University and Arm. The optional local library
  combines the AO, INVBUF, OA, SIMPLE and SEQ RVT FF NLDM files in the
  [OpenROAD flow platform](https://github.com/The-OpenROAD-Project/OpenROAD-flow-scripts/tree/master/flow/platforms/asap7)
  at revision `55a18b4`, with the platform's excluded cells marked by HighTide.
* Optional comparisons use [Berkeley ABC](https://github.com/berkeley-abc/abc)
  and [Verilator](https://verilator.org/). The executable arbitration
  specification uses [Lean 4](https://lean-lang.org/).

These notices preserve upstream attributions. No blanket license has been
selected for new Fragrant contributions.
