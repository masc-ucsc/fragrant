# Sage

Sage is Fragrant's RV64 service processor. [Service](Service.prp) wraps
the tile for [managed boot](../soc/MANAGED.md). The standalone entry point is
[RocketTile](pyrope/RocketTile.prp). Its [default profile](pyrope/RocketConfig.prp)
selects machine mode, a private 64 KiB data scratchpad and an instruction
cache. The build uses Fragrant's shared Chipyard primitives and requires
no sibling Rocket checkout.

Run from the Fragrant root with LiveHD available.

```sh
make Sage Service Shutdown Debug Power
make managed-boot
make compile DESIGN=sage
make rtl DESIGN=sage
make synth DESIGN=sage PERIOD_PS=2000
```

## Boot and memory map

Sage resets to **`0x70010000`**. The managed reset ROM jumps to SPI
flash or a scan-selected address in the 64 KiB SRAM. Link the payload
at its selected entry and reserve space for data and stack in SRAM.
See the [boot contract](../soc/MANAGED.md#boot-contract) for the scan
loader, service MMIO and reset behavior. Fragrant keeps
its existing application entry points for bootloaders and Linux.
The [address constants](../soc/AddressMap.prp) are shared by the
[Sage decoder](pyrope/PhysicalMap.prp) and the [Garden](../soc/Garden.prp).

| Physical address (inclusive) | Owner | Use |
| --- | --- | --- |
| `0x60000008` | Sage | Garden and CPU release bits |
| `0x60000010` | Sage | Read-only [Smol startup status](../soc/MANAGED.md#smol-startup-status) |
| `0x60000018` | Sage | Optional [application MCU](../soc/MANAGED.md#application-mcu) release bit |
| `0x60000020`, `0x60000028` | Sage | [MCU work status and message](../soc/MANAGED.md#mcu-work-mailbox) |
| `0x60000030` | Sage | [Chip reset cause](../soc/MANAGED.md#reset-causes) |
| `0x60000038` | Sage | Brownout warning status and acknowledgement |
| `0x60000040` | Sage | [SPI sector command and result](../soc/MANAGED.md#optional-shutdown-record) |
| `0x60000080–0x600000e7` | Sage | Per-slot reset history, one doubleword per debug slot |
| `0x60000200–0x6000021f` | Sage | Optional [task progress](../soc/INTERMITTENT.md#prototype-interface) backed by external SPI flash |
| `0x68000000–0x68ffffff` | Sage | SPI instruction fetches. Reserve the [selected sectors](../soc/INTERMITTENT.md#external-flash-layout) for task progress and shutdown tracking |
| `0x70000000–0x7000ffff` | Sage | Private 64 KiB data SRAM |
| `0x70010000–0x70010fff` | Sage | Read-only, executable 4 KiB ROM window with reset at its first byte |
| `0x71000000–0x7100ffff` | Application MCU | Local SRAM. Sage can load and inspect it when the MCU is held or halted |
| `0x80000000` | Fragrant | Application DRAM base and performance core reset PC |
| `0x80010000` | Fragrant | Default Minion reset PC in application DRAM |

The ROM leaves SPI flash untouched apart from instruction reads.
[Shutdown](firmware/Shutdown.prp) supplies two optional RV64 routines
for recording a session and closing it after an orderly shutdown.
The [test caller](../tests/Shutdown.prp) loads them directly into SRAM.

Sage excludes both private ranges from external I/O. Its former Rocket
reset address `0x00010040` is free for Fragrant. The SoC checks at
elaboration that its L2 and LLC windows exclude the private ranges.
The [Garden memory path](../jasmine/SharedCache.prp) also denies application
reads, writes and instruction fetches that overlap either range, including
in machine mode. All Gardens will share [one RPMI mailbox per chip](../soc/GARDEN.md#address-map-and-transfers)
in a separate MMIO range. Every Lavender and Smol hart will have direct
access in machine mode. Linux will use SBI calls. Minions and DMA engines
will have no mailbox access. Sage will control [five power domains per
Garden](../soc/GARDEN.md#planned-power-management). Sage and the mailbox
will stay powered even when an entire Garden shuts down.

The mailbox implements a [first RPMI suspend message](../soc/MANAGED.md#mailbox-and-clock-gating). Deep suspend saves
[architectural state in SRAM](../soc/GARDEN.md#suspend-to-sram) before
the core clock stops. Sage and external JTAG share a
[debug controller](../soc/MANAGED.md#debug-coverage). Sage can halt individual
Minions and the application MCU. Lavender and Smol still need debug integration. When enabled, external
JTAG has hardware priority and can take control even if Sage is
unresponsive. It can halt Sage at reset before its first instruction.

When bringing in SmolRV64, omit its standalone boot SRAM at `0x70000000`.

The [LiveHD tests](../tests/Sage.prp) check the first retired PC,
SRAM addressing, a store fault at the ROM boundary and the permissions
on both sides of each region. The [simulation harness](sim/BootROM.prp)
supplies a short ROM image and one external word at `0x80000000`.
Sage stores and reloads different values at that address and `0x70000000`
to check that uncached TileLink data traffic bypasses the scratchpad.

The standalone tile still uses 32-bit physical addresses. Connecting
Sage to the coherent fabric and widening the path to 48 bits remain
integration work. See the [source credits](../SOURCES.md#sage) for the
imported revision.
