# Performance Lavender

A Pyrope port of XiangShan Kunminghu v3 with its split L1s and an inclusive,
banked L2. [SOURCES.md](../../SOURCES.md) records the origin and revision.

| Directory | Contents |
| --- | --- |
| `frontend/`, `backend/`, `mem/`, `cache/`, `common/`, `core/` | The design, each under `pyrope/` |
| `sim/` | Native checks and guest programs. `check.sh` runs them |
| `verif/` | Formal properties |

`core/pyrope/WideSystem.prp` is the core with its caches. Garden uses it through
[soc/Performance.prp](../../soc/Performance.prp).

## Profiles

The standalone core, Garden, Managed and all chip sizes default to
`cfg.standard` from [XSConfig](common/pyrope/XSConfig.prp). This selects
the port's Kunminghu v3 settings, including eight-wide decode, rename
and commit, a 160-entry ROB, eight 4,096-entry TAGE tables and four
L2 banks. [Compare the main parameters](../../docs/lavender-perf.html#pipeline).
The SoC checks that the standalone reset vector agrees with the application
memory base. This leaves standalone predictor and core builds independent
of the platform address map.

Use `C=cfg.small` for a debug instance or `C=cfg.params(...)` to explore
individual settings. Run `make garden-boot` for the standard profile and
`make garden-boot-small` for the same program with the debug core.
The managed firmware sweep, two-Garden sharing test and RTL comparison
use small explicitly. The full performance suite runs both sizes.

## Sharing the L2

`WideSystem` has one line-wide port for requesters outside the core, `tap` and
`tapReply`. [L2Tap](cache/pyrope/L2Tap.prp) defines the protocol. Hold a request
until `ready`. A write updates the bytes selected by `mask`.

The core always wins:

* A tap read takes an L2 bank only when neither L1 nor the stride prefetcher has
  a request for that bank on the same edge. Other banks work in parallel.
* A tap write waits for an edge without a core store or a probe. It also waits
  while the core holds an LR/SC reservation on the line.
* The core acquires its own lines from the outer memory first.

The priority is strict. A core that never leaves a gap can hold the tap off
indefinitely. A request already accepted by a bank is not preempted.

The L1D writes through, so a tap read returns the latest committed store that has
left the store buffer. A tap write drops the L1D and L1I copies of its line. The
port covers the `8*words` bytes at the reset vector. Other addresses return `bad`.

## Multi-Garden chips

Garden 0 hosts the chip's only L2. Other Gardens instantiate `WideSystem`
with `externalL2=true`. [L1Link](cache/pyrope/L1Link.prp) sends instruction
and data misses and write-through stores from those private L1s to the
[Jasmine network](../../jasmine/Network.prp). A fence waits for the outstanding
write to drain. Every Garden's Minions also use the shared tap.
The L2 tap invalidates the host L1s on writes. Remote L1s and Minion L1s
receive no invalidations. Follow the [sharing rules](../../soc/GARDEN.md#sharing-data).

## Checks

The optional guest benchmarks (`run_*` and `ipc_*`) use RISC-V capable
`clang`, `ld.lld` and `llvm-objcopy` on `PATH`. The runner assembles the
[guest sources](sim/programs/) once in the work directory before starting
the parallel jobs. The expected `.sig` files are independent test inputs.
LiveHD runs the simulations. The other native checks and the SoC
`make check` target need no guest toolchain.

```sh
make performance-suite JOBS=8            # from the repository root
sim/check.sh sim_tap sim_coherence       # selected checks, from this directory
make formal
```

`sim/tap.prp` runs random traffic on shared lines and measures the bank priority.
`verif/L2Tap.verify.prp` proves the write priority. The comparisons with the stock
XiangShan RTL stay in the source repository because they need that RTL.

## Local changes

* `WideSystem` and `Hierarchy` support an external L2 via the new `L1Link`.
  The default configuration retains the locally coupled L2.

* `cache/pyrope/L2Tap.prp` is new. `Hierarchy`, `SharedL2`, `L2Slice`, `GrantBuffer`
  and `WideSystem` carry the tap as a third L2 client.
* `L2Slice` no longer lets a cancelled miss take a line from the internal LLC. The
  miss discarded its data, so a dirty line could be lost when the internal
  memory backs the L2.
* Two coherent cores no longer read stale data or stop. This takes four changes:
  * `L2Slice` takes refill and snoop data from the home, not from the copy that
    the internal LLC keeps after an eviction. That copy only sets the latency.
  * The L1s take one invalidation per cycle, and `SharedL2` lost one when two came
    together. A slice now waits to refill during a probe or a lower slice's refill.
  * `ChiNode` stops protecting a granted line once the L2 evicts it. Its release and
    a snoop of the same line could wait for each other.
  * `ChiNetwork` does not deliver a dataless completion on the cycle that a data
    block completes. The home ignored a writeback that arrived at that moment.

`sim/ownership.prp` fails if any one of these fixes is removed. `sim/tap.prp` runs
the same check with the tap active. The same fixes and `ownership.prp` are in the
MASC tree. The coherence changes do not affect a build with `coherent=false`.
