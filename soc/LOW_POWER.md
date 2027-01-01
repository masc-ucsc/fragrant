# A real-time MCU beside Sage

**Implemented today.** The optional [application MCU](MANAGED.md#application-mcu)
executes from its own SRAM while the Garden is held in reset. Sage loads
the image and controls release and debug. A [work mailbox](MANAGED.md#mcu-work-mailbox)
lets the MCU request a service. Sage firmware decides which cores to start
under a supplied power limit. The prototype uses one clock.

After power returns, Sage reloads and verifies the MCU image and starts
it immediately. The MCU can run its local control loop while Sage reads
the [optional shutdown record](MANAGED.md#optional-shutdown-record).
An interrupted session imposes no extra reset hold.
See [Computing across power outages](INTERMITTENT.md) for task progress,
data freshness and recovery of peripheral operations.

**Proposed extension.** Let the MCU run a control loop while every Garden
sleeps. Sage owns thermal limits and power policy. Neither processor should
need a running Garden, its L2 or application DRAM to respond to a wake event.

```text
                       Powered during Garden sleep
      ┌───────────────────────────────────────────────────────────┐
      │  Sage + private SRAM       Application MCU + local SRAM   │
      │       │ policy                    │ work       │          │
      │       ▼                           ▼            ▼          │
      │  Wake controller ◄── pending work queue   GPIO, timer, IO │
      │       ▲                    │  ▲                           │
      └───────┼────────────────────┼──┼───────────────────────────┘
              │ request / ready    │  │ requests / replies
              ▼                    ▼  │
         Garden power control    Application service on Smol or Lavender
                                      │
                              SoC MMIO, interrupts and coherent DMA
                                      │
                          Shared VirtIO, future radios and accelerators
```

## What carries over

* **Arduino UNO Q**, `unoq.pdf`, §§6–7, pp. 16–17. Linux runs on the
  application processor. The MCU handles timing-sensitive I/O. Bridge
  offers calls in both directions and asynchronous notifications. Reuse
  that software model for local sensors, PWM, and Linux services. A
  service request waking a gated CPU through on-chip logic is a proposed
  Fragrant extension. UNO Q describes board-level transports and optional
  wake signaling. It provides no timing guarantee for this design.
* **ESP32-S31**, `esp32s31.pdf`, pre-release v0.2, pp. 67–68, 89–92,
  315 and 322. Its LP processor can run while the HP processors sleep.
  It has access to 32 KiB of LP SRAM, local peripherals, event-driven
  wake and a way to reject sleep when an event arrives. The LP mailbox
  has sixteen 32-bit message registers and interrupts. It cannot identify
  its caller (pp. 431–434). In Fragrant, enforce ownership at the source.
  The power management chapter is incomplete in this edition (p. 3).
* **[ET-SoC-1](ET_SOC.md)** provides the service processor model.
  Keep management access private even when application software can
  ask for compute. Distinguish release, execution and service readiness.

## Separate application work from management

[MCU](../mcu/MCU.prp) and Sage use separate instances of the same Pyrope
RV64 Rocket design. The [physical decoder](../sage/pyrope/PhysicalMap.prp)
selects a different scratchpad base for each. Both SRAMs are currently
64 KiB. Revisit MCU capacity after measuring firmware size. Add an
independent watchdog and timer before relying on it for time-critical I/O.

The single [RPMI mailbox](MANAGED.md#mailbox-and-clock-gating) remains
reserved for machine-mode management. The MCU has a separate one-slot
[request and reply path](Work.prp). It sends a service ID, desired and
minimum performance levels and a small argument. Sage picks the highest
level it can provide within the requested range. If none qualifies, Sage
declines before releasing any cores. A minimum of zero allows best effort.
The MCU cannot address a hart or change the power policy. A level-sensitive
interrupt wakes Sage on submission and another wakes the MCU on reply.

The [managed.demand test](../tests/Managed.prp) uses a power limit
loaded into Sage's private SRAM. It models the maximum service level
allowed under the current budget. No live power sensor is attached.
Service 1 supports levels 1 and 2. These examples use the same service.

| Desired | Minimum | Power cap | Reply | Garden clients released |
| --- | --- | --- | --- | --- |
| 2 | 0 | 0 | Power limited | None |
| 2 | 1 | 1 | Level 1 | Lavender |
| 2 | 2 | 1 | Power limited | None |
| 2 | 2 | 2 | Level 2 | Lavender and Minion 0 |
| 1 | 1 | 2 | Level 1 | Lavender |
| 1 | 2 | 0 | Invalid range | None |
| 3 | 3 | 3 | Unsupported minimum | None |

The MCU checks the [reply reason](MANAGED.md#mcu-work-mailbox). Only a
power limit makes an unchanged request worth retrying. An unknown service,
invalid range or unsupported minimum requires a different request. The
prototype reports eligibility and leaves retry timing to the application.
It does not schedule a retry or promise that capacity will become available.

`make managed-boot` sweeps all 64 combinations of desired level, minimum
and cap from 0 through 3, then checks two level 15 cases and three
unknown-service requests. The MCU exposes its retry decision on GPIO
bit 16 for this test only. The test checks the tagged reply and retry
decision, watches for any release of denied work and verifies which Garden
clients retire instructions.

These choices belong to the test firmware. The current Garden release
bit starts Lavender, so a Smol-only wake requires independent Lavender
control. The grant confirms the admission decision. Workers in this test
execute a loop. A future service needs a separate readiness and completion
signal, a data path and a timeout. Sage must reconcile any existing work
after its own reset before acting on a still-pending request.

For example, the MCU samples a sensor and controls a motor locally. If a
sample needs classification, it posts a small request and continues the
control loop. The worker wakes, acknowledges that its service is ready,
processes the sample and posts a reply. The MCU can time out and keep a
local fallback. Linux can also call the MCU to change a sampling rate.
A future Arduino Bridge transport can implement this API. No Arduino,
Zephyr or ESP binary compatibility is assumed.

## Fast wake and deeper suspend

1. Sage selects which worker may wake, the permitted sources and any
   thermal limits. A suitable first candidate is one Smol running a
   resident worker. Linux-only work needs a hart with the requested
   service available. The MCU can request work without access to DMI,
   reset bits or power registers.
2. For a short idle period, keep the idle worker powered, freeze its
   pipeline safely and gate its clock. Keep the L2 and snoop path live
   or clean and relinquish private ownership before stopping the clock.
   A pending request should be able to reopen an authorized gate in
   hardware without waiting for a Sage firmware round trip. Avoid a reset,
   context copy or Linux boot on this path.
3. For longer idle periods, Sage coordinates [suspend to SRAM](GARDEN.md#suspend-to-sram).
   Complete cache maintenance and drain DMA before disabling a resource.
   A new event cancels entry or initiates restore. Release the worker
   only after its clock, memory and context are ready. Physical power
   switching and isolation need future LiveHD support.
4. Keep wake causes latched until acknowledged. Synchronize request and
   completion across independent clocks using a handshake that works
   with the destination clock stopped. Use a local timer, GPIO or UART
   as the first wake source. A powered-down peripheral needs a separate
   powered event detector to provide wake.

Measure request to first retirement, request to service-ready and request
to reply separately. Include contention and cold caches. Report active
cycles alongside latency. The [current controller](Suspend.prp) copies one
64-bit word per accepted cycle in each direction. Its default image takes
at least 256 transfers each way, before stalls and cache drain. That is
why short idle periods deserve a separate path.

## Devices and tests

[GPIO](MANAGED.md#mcu-device-map) is the first implemented MCU peripheral.
Timer, UART, I²C, SPI and PWM can use other pages. Keep the MCU's critical
local paths usable with the main interconnect stopped. A future radio or
[Rosemary](../rosemary/README.md) can expose control and status registers
on the SoC MMIO network, completion interrupts and an optional wake signal.
Use coherent DMA for bulk data, with per-device access limits and ordering
between buffer writes, MMIO notification and completion. Keep side-effecting
registers uncached. The [Minion L1 maintenance rules](ET_SOC.md#what-a-minion-program-can-use-today)
still apply. A radio also needs its own physical interface and power domain.

`make Power` runs [power.wake_race](../tests/Power.prp) against the existing
single-clock suspend controller. It checks wake on the initial suspend
request, the final drain edge, and the first sleeping edge. It uses a
four-word test image. The short-idle path, independent clocks and additional
devices remain proposals.

The next integration test should stop the worker, service a local timer
on the MCU, submit work, wake one worker and verify exactly one reply.
Repeat with wake during shutdown, a second request while the queue is
full, a stale reply after reset, a denied wake and a stalled DMA transfer.
Check that every unrelated core stays asleep.
