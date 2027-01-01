# ET-SoC-1 and Fragrant

The useful compatibility boundary is the **Minion instruction interface**
and the **boot handoff to an RV64 program**. Keep Fragrant's address map,
Lavender ISA, coherent I/O design and [Sage management interface](MANAGED.md).
The observations below use the supplied `etdoc.pdf` (PDF page numbers) and
[ET-Platform at `5c71387`](https://github.com/aifoundry-org/et-platform/tree/5c71387d8f209ba42daa43a4d9f5ecbcd34409d0/). Neither is a build dependency.

## What a Minion program can use today

Run `make MinionISA` or `make check`. The [LiveHD tests](../tests/MinionISA.prp)
execute RV64 instructions on one [Mimosa tile](../mimosa/Tile.prp) with a
Jasmine responder. They cover a subset of the ISA in machine mode.

* **Identity.** ET groups eight Minions into a neighborhood, with four
  neighborhoods per shire (pp. 7–8). Mimosa fits one neighborhood.
  The [ET CSR map](https://github.com/aifoundry-org/et-platform/blob/5c71387d8f209ba42daa43a4d9f5ecbcd34409d0/etsoc-hal/include/etsoc_hal/inc/minion_csr.h#L662-L676)
  and [hart helpers](https://github.com/aifoundry-org/et-platform/blob/5c71387d8f209ba42daa43a4d9f5ecbcd34409d0/et-common-libs/include/etsoc/isa/hart.h#L32-L86) agree with the Minion's
  `hartid` (`0xcd0`) and `mhartid` (`0xf14`). The test compares both
  registers and uses the result to address a load, once per slot for
  each of the 16 possible Garden indices. For Garden `g` and slot `s`,
  the ID is `64*(g+1) + 2*s`. ET's helpers therefore see shire `g+1`,
  neighborhood 0 and thread 0. Their Minion index is global. Use
  `(hartid >> 1) & 7` for a local slot on these Minions. Discover the
  [active harts](GARDEN.md#ids-and-ports) before dispatching work.
  A dense loop over ET's full shire would target absent harts.
* **Buffer ownership.** The [ET cache operations](https://github.com/aifoundry-org/et-platform/blob/5c71387d8f209ba42daa43a4d9f5ecbcd34409d0/et-common-libs/include/etsoc/isa/cacheops.h#L83-L103)
  distinguish [flush](https://github.com/aifoundry-org/et-platform/blob/5c71387d8f209ba42daa43a4d9f5ecbcd34409d0/et-common-libs/include/etsoc/isa/cacheops.h#L137-L157) from eviction
  (pp. 244, 251, 255, 325–326). A fence orders earlier accesses. For
  one line targeting L2, `flush_va` (`0x8bf`) writes dirty data back and
  keeps a clean copy. `evict_va` (`0x89f`) also invalidates it. Wait for
  cache maintenance with `tensor_wait` (`0x830`) value 6 before reusing
  the line. When another agent will overwrite the buffer, evict before
  handing it over and wait for completion from that agent before reading.
  A flush alone can leave the Minion reading its old copy.

The maintenance test stores 42 in the upper half of a 64-byte line
initially filled with 17. The responder models a peer writing 43 after
writeback. A flush leaves the Minion reading 42. Eviction causes a refill
and the Minion reads 43. Both cases run with and without stalls. This test
exposed a refill between the two 32-byte halves of a writeback.
[Memory](../mimosa/Memory.prp) now holds new reads from that tile until
both halves finish. The transfers remain separate on Jasmine. Other
agents still need an ownership protocol. This test uses a modeled peer
and does not establish end-to-end DMA or MMIO coherence.

## Lessons for Sage

ET has a dedicated service processor plus a Master Minion running
management software. Its [SP firmware](https://github.com/aifoundry-org/et-platform/blob/5c71387d8f209ba42daa43a4d9f5ecbcd34409d0/device-bootloaders/src/ServiceProcessorBL2/interface/mm_iface.c#L605-L648)
sends the Master Minion a shire mask and waits for a matching completion
with a timeout. Keep all eight Minions available for workloads in the
first Garden. Sage can own boot, diagnostics and power coordination.

| ET evidence | Fragrant design implication |
| --- | --- |
| The SP has private ROM, RAM, SPI, clock/reset controls, timer, watchdog and monitoring hardware (p. 398). Agent-specific mailbox storage and interrupt triggers have separate permissions (pp. 391–397). | Preserve Sage's private 64 KiB and one chip-wide mailbox. Verify the requester and privilege before any side effect. Keep data publication ordered before notification, including over coherent I/O. |
| The [Maxion launch path](https://github.com/aifoundry-org/et-platform/blob/5c71387d8f209ba42daa43a4d9f5ecbcd34409d0/device-bootloaders/doc/Maxion/MaxionBringup.md#L30-L64) reports release first. A stub records progress, trap details and bytes read at the entry address. | Keep release, [hardware retirement](MANAGED.md#smol-startup-status), firmware readiness and payload progress separate. Tag future software reports by hart and boot attempt. Record a trap's PC, cause and value separately from bridge faults. |
| The [Master Minion reset path](https://github.com/aifoundry-org/et-platform/blob/5c71387d8f209ba42daa43a4d9f5ecbcd34409d0/device-bootloaders/src/ServiceProcessorBL2/driver/minion_configuration.c#L915-L942) waits for a heartbeat before arming a watchdog. [Initial boot](https://github.com/aifoundry-org/et-platform/blob/5c71387d8f209ba42daa43a4d9f5ecbcd34409d0/device-bootloaders/src/ServiceProcessorBL2/common/main.c#L494-L516) can warn and continue. | Give Sage finite startup waits. Record the hart, last stage, status and timeout in private SRAM before recovery. A stopped or suspended hart should not trigger a runtime heartbeat timeout. |
| ET performs a [warm stop and L2 writeback](https://github.com/aifoundry-org/et-platform/blob/5c71387d8f209ba42daa43a4d9f5ecbcd34409d0/device-bootloaders/doc/Maxion/MaxionBringup.md#L30-L41) before restaging code. Its [management services](https://github.com/aifoundry-org/et-platform/blob/5c71387d8f209ba42daa43a4d9f5ecbcd34409d0/device-bootloaders/doc/BL2/Overview.rst#L60-L69) expose temperature and error history. | Before resetting a live core, quiesce it, drain traffic and recall dirty Smol lines or finish Minion maintenance. Keep diagnostics available to Sage while the target clock is stopped. Physical power removal remains future work. |

## Proposed software compatibility

For an initial shared bare-metal payload, pass the real `mhartid` in
`a0` and a device tree pointer in `a1` at machine-mode entry. Use an
optional, versioned boot parameter block in `a2` for programs that need
it. ET's [handoff](https://github.com/aifoundry-org/et-platform/blob/5c71387d8f209ba42daa43a4d9f5ecbcd34409d0/device-bootloaders/src/Maxion/Bootrom/README.md#L20-L31) uses
these registers. Supply Fragrant's own device tree and build for the
ISA subset the target harts share. Keep Lavender's additional features
available through discovery.

For tools, translate a boot request's entry, device tree, and selected
harts in software. Map reported stages by meaning. Leave unsupported
stages unknown, including ET's debug entry and exit on a normal Fragrant
boot. The [ET stub layout](https://github.com/aifoundry-org/et-platform/blob/5c71387d8f209ba42daa43a4d9f5ecbcd34409d0/device-bootloaders/src/Maxion/Bootrom/maxion_stub_layout.h#L19-L39)
assumes four hart slots and fixed locations. Its [mailbox](https://github.com/aifoundry-org/et-platform/blob/5c71387d8f209ba42daa43a4d9f5ecbcd34409d0/device-bootloaders/src/Maxion/Bootrom/maxion_stub_layout.h#L69-L90)
uses 32-bit transfers. Sage uses aligned 64-bit accesses and different
permissions. The Maxion reset vector is 40 bits, while the Minion boot
register holds 48 bits (pp. 435, 493). Validate addresses at each core
and bridge before release. Reject unrepresentable addresses.

A shared handoff and a reporting adapter are proposals. No ET firmware,
host command transport or fixed MMIO aliases are installed. The current
[mailbox](MANAGED.md#mailbox-and-clock-gating) implements suspend only.
