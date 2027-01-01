# Computing across power outages

The first useful test is a sensor job that takes **several powered
intervals** to finish. Let the MCU start promptly every time. After any
cut, including a cut during recovery, Sage must find either the old
completed step or the new completed step. It must never combine one
step's result with another step's position. No warning interrupt is
required for correctness.

**SPI flash is the only persistent storage.** The SoC contains volatile
staging registers. Sage uses the existing external boot flash through
the same CS, SCK, MOSI and MISO pins. The feature defaults to off.
Enable `withProgress=true` on [Managed](Managed.prp),
[Controller](Controller.prp) or [Service](../sage/Service.prp) only
with a flash image that reserves both task sectors below.

The [LiveHD test](../tests/Progress.prp) runs [two RV64 programs](../sage/firmware/Intermittent.prp)
against a [pin-level NOR model](../tests/SpiModel.prp). The prototype
covers restartable work, publication and recovery. The other design
targets below remain open.

```sh
make Progress
make formal
```

## Reading the survey

Sumanth Umesh and Sparsh Mittal, [A survey of techniques for intermittent
computing](https://doi.org/10.1016/j.sysarc.2020.101859), *Journal of
Systems Architecture* 112 (2021), article 101859, is the local
`intermitent.pdf`. Section 2.1 describes the problems. Table 9 on p. 19
compares very different solutions. Section 6 on pp. 34–35 treats larger
systems, accelerators and combining techniques as research questions.
The survey provides no vote or prescribed hardware interface.

| Recurring problem | Survey evidence | Fragrant design target |
| --- | --- | --- |
| A task restarts forever | §§4.2, 5.3, pp. 12 and 26–27 | Commit small steps. Shorten a restartable step or wait for more energy if it fails repeatedly. |
| An outage splits a state update | §§5.2, 5.5, Fig. 32, pp. 20–21 and 29–32 | Keep the previous version usable until all new data and its progress index are durable. |
| A physical operation must finish in one interval | §2.1 and Fig. 52, pp. 2 and 32 | Admit it only with enough energy for the operation and its completion record. Parts of two exposures cannot form one photograph. |
| An old reading looks current | §3.2 and Mayfly, pp. 5 and 12–13 | Timestamp inputs, record whether time survived the outage, and reacquire when freshness cannot be established. |
| Software waits for a lost completion or repeats a side effect | Fig. 2, §5.4 and Fig. 56, pp. 2, 27–29 and 34 | Reconcile each device after restart, bound waits and distinguish safe retries from uncertain outcomes. |
| The energy supply oscillates | Figs. 38–39, p. 24 | Sage firmware can use separate stop and restart thresholds when the board provides suitable measurements. |
| Failures are hard to reproduce | §5.6, pp. 32–35 | Replay power traces in LiveHD and inject cuts at every publication boundary. Compare committed results to a continuous run. |

This focus on progress, memory consistency, atomicity and time also
appears in CMU's [intermittent computing tutorial](https://cmuabstract.github.io/intermittence_tutorial/).
[Alpaca](https://arxiv.org/abs/1909.06951) and
[Camel](https://www.usenix.org/conference/atc24/presentation/williams)
illustrate why a task can publish a few shared values while discarding
temporary work. A processor with nonvolatile registers, a particular
memory technology, DVFS and approximate computation are all optional.

## Prototype interface

Sage has one uncached record. Firmware serializes callers, including
interrupt handlers. Use aligned 64-bit loads and stores. On reset
no record is loaded and there is no transfer until Sage requests one.
The MCU still starts before recovery. It communicates with Sage over the
[work mailbox](MANAGED.md#mcu-work-mailbox). Garden cores and the MCU have
no direct path to the record.

| Sage address | Load | Store |
| --- | --- | --- |
| `0x60000200` | Status | 1 recovers the most recent record, 2 commits a fully staged candidate |
| `0x60000208` | Committed word 0 | Stage word 0 |
| `0x60000210` | Committed word 1 | Stage word 1 |
| `0x60000218` | Committed word 2 | Stage word 2 |

Status bit 0 means loaded, bit 1 means a record exists, and bit 2
means error. Bits 63–32 give the generation. A recovered empty device
returns 1. A valid record has low bits 3. On error (4), issue recovery
before continuing. Payload reads return zero without a loaded record.
Use `fence iorw, iorw` after staging, and after issuing a command before
reading status. Each command discards the staging mask. A live or pending
power warning blocks a new commit. A serial frame already underway can
finish. The SPI engine inhibits subsequent program and erase commands.
Firmware must recover after an uncertain outcome. Recovery issues reads
only and can run with the warning pending.

### External flash layout

| Sage XIP address | Purpose | Required when |
| --- | --- | --- |
| `0x68ffd000–0x68ffdfff` | Task slot A | Task progress enabled |
| `0x68ffe000–0x68ffefff` | Task slot B | Task progress enabled |
| `0x68fff000–0x68ffffff` | [Shutdown record](MANAGED.md#optional-shutdown-record) | Firmware tracks shutdown |

Provision the selected sectors erased. Exclude them from boot code,
data and ordinary image updates. The [SPI engine](../sage/SpiNor.prp)
restricts the raw command register to the shutdown sector. Only the
[task adapter](../sage/SpiProgress.prp) can modify the two task sectors.
One command at a time owns SPI. The controller waits for flash readiness
with bounded status polling. Sage bus traffic, including XIP refills,
can stall for the duration of an erase. The MCU keeps running locally.

Each slot contains a logical 64-bit tag followed by three payload
doublewords. Each doubleword uses the first four bytes of two consecutive
256-byte pages, low half first, little-endian. All bits are inverted so
erased storage decodes to zero. The adapter reads both tags and extracts
the payload of the newest valid generation. It works on the other sector
for the next commit.

1. Check that all eight locations are erased. If any are occupied,
   erase the inactive 4 KiB sector and check all eight again.
2. Write the payload, skipping already erased halves that represent
   logical zeros. Read back and verify each half.
3. Publish the two tag halves last, also with readback. The low half
   is the next generation modulo 2³². The high half is its bitwise
   inverse. A successful reply means the operation has completed.

Each bit pair contains exactly one 1 in a valid logical tag. Changing
only some bits to or from zero cannot produce a different valid tag.
After an interrupted erase the old tag might still be intact, but the
untouched sector is newer. Inconsistent valid generations fail recovery.
A first interrupted publication with no prior record can restart from
empty. These guarantees assume torn changes are mixtures of the old and
intended bits in the target page or sector. The model excludes unstable
reads, unrelated corruption and damage to the other sector.

**Use for infrequent checkpoints.** Once both sectors have been used,
each normal commit costs a sector erase and up to eight page programs.
The model has no wear leveling. Measure latency, energy and endurance
on the chosen flash. Coalesce work into meaningful commits and ensure
the supply can support an entire step including erase time. A power
warning alone offers no such guarantee.

### Future separately powered storage

[Progress](Progress.prp) keeps the logical interface to the storage
adapter inside Sage. `Access` carries valid, write, a three-bit word
index and 64 bits of data. The reply carries ready, denied and read
data. Index bit 2 selects the slot. Writing zero to its tag discards
the inactive slot. Keep requests stable until ready. The SPI engine
bounds its own waits. For a backend without its own timeout, the
controller defaults to 4,096 cycles per transfer.

A future battery-backed SRAM could replace the adapter while preserving
the firmware ABI. Its rail supervisor would need to distinguish power
available now from contents retained throughout the outage. Deny access
when the rail is unavailable, and flag lost or unknown retention before
trusting any tag. Acknowledge writes only when the protected domain owns
the data. Add isolation and clock crossing at that boundary. The current
design assumes no backup supply, retention or extra chip pins.

### What the tests demonstrate

The example handles one fixed job across chip boots. The MCU samples
GPIO and asks Sage for service 2. Sage computes the sum of `sample + i`
for `i = 0..3`, committing the original sample, completed count and sum
after each step. It replies with the current mailbox token only after
all four steps. The MCU consumes the answer and writes an idempotent
GPIO output latch. Both polls are bounded. This is a cold-boot test
image with diagnostic stop loops. It does not implement a driver for
arbitrary sensors or a queue of jobs.

* Input 7 produces 34 in one boot with 20 programs and two erases. In another
  run, five outages interrupt work, recovery and three acknowledgements.
  Later GPIO samples of 99 cannot replace the committed input. The sixth
  boot replies with no further persistent writes.
* Six separate runs interrupt sector erase, the three payload programs
  and both tag programs while reusing an occupied slot. Each restarts
  at step 3 and reaches the same result. The model uses one alternating
  bit mask for those torn writes.
* Other runs exercise pending and mid-commit warnings, a protected
  flash, failed verification, malformed or nonadjacent tags,
  generation wrap, missing data, a stalled or refusing device and invalid
  MMIO. [Formal properties](../formal/Progress.verify.prp) check write
  isolation and generation tags including arbitrary publication masks.
  Mid-run resets and firmware behavior are tested in simulation.

The job has no deadline and its sample stays valid by construction. If
power disappears before the first publication, the next boot can choose
a different sample. An application that must preserve a particular input
must commit it before acting. Each step preserves 24 bytes of state.

## Boundaries in this SoC

* **Ordinary sleep.** [Suspend](Suspend.prp) can freeze, copy an image
  and gate a clock with power maintained. Chip reset invalidates the
  controller state. Neither the image SRAM nor either 64 KiB scratchpad
  provides persistence across complete power loss.
* **Loss of supply.** The [reset and warning path](MANAGED.md#reset-causes)
  identifies the latest reset and alerts Sage while power lasts. The
  [shutdown record](MANAGED.md#optional-shutdown-record) is optional
  history. It has no application result, completion index or sensor age.
  Keep this diagnostic separate from task progress. Never rely on time
  to erase a sector or flush every cache in a brownout handler.
* **Boot.** After loading and verifying the [MCU](MANAGED.md#application-mcu)
  image, Sage starts it immediately. Local control runs during recovery.
  Guard only actions that depend on recovered state. After a Sage-only
  reset, inspect live workers and outstanding commands before dispatch.
* **Garden.** Treat work on Lavender, Smol, Minions or future accelerators
  as recomputable until a result is durable. A [work grant](Work.prp)
  is permission to run. Its token can recur after chip reset. Use a
  persistent job identity for recovery. Keep Sage as the single writer
  of progress and reject late results from obsolete work.
* **Memory.** Collect a stable result before publishing progress. Require
  explicit Minion L1 maintenance and completion of any outstanding DMA.
  Coherent CPU and DMA visibility still leaves volatile data vulnerable
  to power loss. Under strict Lavender priority, an emergency cache
  drain has no guaranteed completion time. Keep the durable path
  independent of Garden arbitration.

## Operating policy and verification targets

Board-specific Sage firmware decides when to start a flash erase, run
a task or power up a Garden. It can use board measurements when available
or conservative limits based on the supply. Fragrant requires no energy
sensor, estimate input or validity bit. The existing
[`powerWarning`](MANAGED.md#reset-causes) signals a supply problem
without specifying how much time or energy remains.

1. **Choose work that fits.** Budget startup, reading prior state,
   computing, transferring results, committing and a margin for the MCU.
   A power cap alone gives no bound on energy available over time.
   On low energy, stop new expensive requests first. The external
   source must eventually offer enough energy for boot plus the smallest
   useful step. Track the longest run without a commit and energy per
   completed step. A cycle count alone measures no joules.
2. **Preserve input semantics.** For a job using one sensor sample, persist
   the sample or its stable identifier together with the next step.
   If a new sample is required, begin a new job. An on-chip cycle counter
   stops during a blackout. Use a separately powered time source with
   uncertainty bounds or report age unknown. Expire time-sensitive work
   when the upper bound on age exceeds its lifetime.
3. **Handle external effects separately.** Reinitialize GPIO direction and
   values in a device-safe order. For a radio send, save intent and an
   operation ID, send, then save a matching acknowledgement. After a
   cut between send and acknowledgement, query the device or retry with
   receiver-side duplicate suppression. A local record alone cannot prove
   exactly-once delivery. Report an unknown outcome for an irreversible
   action that the endpoint cannot reconcile. Never wait indefinitely
   for a pre-reset IRQ.
4. **Test failures as normal inputs.** Include cuts without warning,
   repeated cuts before the same commit, a lost reply after publication,
   changing sensor values, asynchronous completion during a reset, a
   stalled DMA, dirty write-back lines and a partial Minion flush.
   Count lost or duplicated effects, stale samples, restart latency,
   useful commits, bytes written and worst-case replay work. Keep these
   failure tests separate from a successful managed boot.
