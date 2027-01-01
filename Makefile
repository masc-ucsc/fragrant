# The Pyrope tops are the common input to every flow.
LIVEHD ?= ../livehd
LHD ?= $(LIVEHD)/bazel-bin/lhd/lhd
OUT ?= build
SMOL ?= ../smolrv64
DESIGN ?= jasmine
TECH ?= lhdfake2n
MAPPER ?= bsyn
PERIOD_PS ?= 1000
ASAP7_LIB ?= ../lhdsuite/tech/asap7/asap7-rvt-ff.lib.gz
FAKE_LIB ?= $(LIVEHD)/bazel-bin/tech/lhdfake2n/sized/cells.lib

designs := jasmine cache performance minion mimosa sage mcu controller managed smolport l1fabric suspend garden chip2 chip4 chip16
jasmine := jasmine/Jasmine.prp
performance := lavender/performance/core/pyrope/WideCore.prp
minion := mimosa/pyrope/minion_top.prp
mimosa := mimosa/Mimosa.prp
sage := sage/pyrope/RocketTile.prp
mcu := mcu/MCU.prp
controller := soc/Controller.prp
managed := soc/Managed.prp
smolport := soc/SmolPort.prp
l1fabric := soc/L1Fabric.prp
suspend := soc/Suspend.prp
cache := jasmine/SharedCache.prp
garden := soc/Garden.prp
chip2 := soc/Chip2.prp
chip4 := soc/Chip4.prp
chip16 := soc/Chip16.prp
ifeq ($(filter $(DESIGN),$(designs)),)
$(error Select DESIGN from $(designs))
endif
src := $($(DESIGN))
top := $(basename $(notdir $(src)))
entity := $(top).$(top)
# Unroll the six-way dispatch rank loops before LiveHD's address check.
wide_flags := --set compile.unroll=true
compile_flags := $(if $(filter performance,$(DESIGN)),$(wide_flags))
synth_flags := $(if $(filter cache garden chip2 chip4 chip16 mimosa sage mcu controller managed suspend l1fabric,$(DESIGN)),--set synth.memory=sram)
run := $(OUT)/synth/$(DESIGN)/$(TECH)/$(MAPPER)/$(PERIOD_PS)ps
tests := Jasmine Network Performance Mimosa MinionISA Sage Service Shutdown Progress MCU Debug Power Smol Ownership Cache Bridge Shared
JOBS ?= 4
export LIVEHD

.PHONY: check test smol-core smol-caches smol-boot managed-boot garden-boot garden-boot-small chip-boot performance-suite formal lean compile compile-all rtl synth compare $(tests)
check: test formal
test: $(tests)
$(tests):
	"$(LHD)" sim tests/$@.prp --workdir $(OUT)/sim/$@ $(if $(filter Performance,$@),$(wide_flags)) --diag-fmt pretty

smol-core:
	python3 tools/smol.py --cpu --lhd "$(LHD)" --smol "$(SMOL)" --out "$(OUT)/smol"

smol-caches:
	python3 tools/smol.py --lhd "$(LHD)" --smol "$(SMOL)" --out "$(OUT)/smol"

smol-boot:
	python3 tools/smol.py --boot --lhd "$(LHD)" --smol "$(SMOL)" --out "$(OUT)/smol-boot"

managed-boot:
	"$(LHD)" sim tests/Managed.prp --workdir $(OUT)/sim/managed --diag-fmt pretty

garden-boot:
	"$(LHD)" sim tests/Kunminghu.prp --workdir $(OUT)/sim/garden --diag-fmt pretty

garden-boot-small:
	"$(LHD)" sim tests/Garden.prp --workdir $(OUT)/sim/garden-small --diag-fmt pretty

chip-boot:
	"$(LHD)" sim tests/Chip.prp --workdir $(OUT)/sim/chip --diag-fmt pretty

# Every native check of the performance core and its caches. It takes minutes.
performance-suite:
	LHD="$(abspath $(LHD))" WORK="$(abspath $(OUT))/performance" JOBS=$(JOBS) lavender/performance/sim/check.sh

formal:
	"$(LHD)" formal verify jasmine/Jasmine.prp formal/Jasmine.verify.prp \
	  --top Jasmine.Jasmine --workdir $(OUT)/formal/jasmine --diag-fmt pretty
	"$(LHD)" formal verify jasmine/SharedCache.prp formal/SharedCache.verify.prp \
	  --top SharedCache.SharedCache --workdir $(OUT)/formal/cache --diag-fmt pretty
	"$(LHD)" formal verify lavender/performance/cache/pyrope/L2Tap.prp lavender/performance/verif/L2Tap.verify.prp \
	  --top L2Tap.L2Tap --workdir $(OUT)/formal/l2tap --diag-fmt pretty
	"$(LHD)" formal verify soc/L1Directory.prp formal/L1Directory.verify.prp \
	  --top L1Directory.L1Directory --workdir $(OUT)/formal/directory --diag-fmt pretty
	"$(LHD)" formal verify soc/Work.prp formal/Work.verify.prp \
	  --top Work.Work --workdir $(OUT)/formal/work --diag-fmt pretty
	"$(LHD)" formal verify soc/Progress.prp formal/Progress.verify.prp \
	  --top Progress.Progress --workdir $(OUT)/formal/progress --diag-fmt pretty

lean:
	lean formal/Jasmine.lean

compile:
	"$(LHD)" compile $(src) --top $(entity) --workdir $(OUT)/compile/$(DESIGN) $(compile_flags) --diag-fmt pretty

compile-all:
	@set -e; for d in $(designs); do $(MAKE) compile DESIGN=$$d; done

rtl:
	@mkdir -p $(OUT)/rtl/$(DESIGN)
	"$(LHD)" compile $(src) --top $(entity) --workdir $(OUT)/rtl/$(DESIGN) \
	  --emit verilog:$(OUT)/rtl/$(DESIGN)/$(top).v $(compile_flags) --diag-fmt pretty

synth:
	python3 tools/synth.py --lhd "$(LHD)" --source $(src) --out "$(run)" \
	  --tech "$(TECH)" --fake-lib "$(FAKE_LIB)" --asap7-lib "$(ASAP7_LIB)" \
	  --mapper "$(MAPPER)" --period-ps "$(PERIOD_PS)" $(compile_flags) $(synth_flags)

compare:
	python3 tools/compare.py "$(LHD)" "$(DESIGN)"
