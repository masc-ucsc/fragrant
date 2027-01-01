"""Replay a native Pyrope simulation on the RTL emitted from the same source."""

import argparse
import json
import os
import re
import subprocess
from pathlib import Path


def capture(command, path):
    with path.open("w") as log:
        status = subprocess.run(command, check=False, stdout=log, stderr=subprocess.STDOUT)
    if status.returncode:
        raise SystemExit(f"{command[0]} failed. See {path}")


def phase_latches(rtl):
    """Open each latch one nonblocking update after its clock edge.

    Verilator evaluates `<=` in always_latch as `=`, so a flop that samples a
    latch on the edge that opens it reads the new value. The Verilog standard
    gives it the old one. An edge-triggered copy of the clock restores that order
    and leaves the standard behavior unchanged. Clock-gate latches keep the clock.
    """
    zero = r"\(\((\w+)\) == \(\('sb0\)\)\)"
    latch = re.compile(r"^always_latch begin\n.*?^end$", re.MULTILINE | re.DOTALL)

    def module(match):
        text = match[0]
        if "always_latch" not in text:
            return text
        inputs = set(re.findall(r"^\s*,?input (\w+)\s*$", text, re.MULTILINE))
        clocks = {}

        def phase(clock):
            clocks.setdefault(clock, f"{clock}__phase")
            return clocks[clock]

        # A low-transparent enable can be a shared net: eq_N = ((clock) == 0)
        low = {}
        for net, clock in re.findall(rf"^\s*(\w+) = {zero};$", text, re.MULTILINE):
            if clock in inputs:
                low[net] = clock
        conditions = [c for body in latch.findall(text) for c in re.findall(r"if \((.*)\) \S+ <= ", body)]
        opened = {c for c in inputs for cond in conditions if re.search(rf"(^|& ){c}\)*$", cond)}

        def rewrite(body):
            body = body[0]
            if "__en_latched <= " in body:
                return body
            head, cond, tail = re.fullmatch(r"(.*if \()(.*?)(\) \S+ <= .*)", body, re.DOTALL).groups()
            out = re.sub(zero, lambda m: f"(({phase(m[1])}) == (('sb0)))" if m[1] in inputs else m[0], cond)
            for net, clock in low.items():
                out = re.sub(rf"\b{net}\b", lambda _, c=clock: f"(!{phase(c)})", out)
            if out == cond:
                for clock in opened:
                    out = re.sub(rf"\b{clock}\b", lambda _, c=clock: phase(c), out)
            if out == cond:
                raise SystemExit(f"Unrecognized latch enable in the emitted RTL: {cond}")
            return head + out + tail

        text = latch.sub(rewrite, text)
        copies = "".join(
            f"reg {p};\nalways @(posedge {c}) {p} <= 1'b1;\nalways @(negedge {c}) {p} <= 1'b0;\n"
            for c, p in clocks.items()
        )
        return text.replace("\n);\n", "\n);\n" + copies, 1)

    return re.sub(r"^module .*?^endmodule", module, rtl, flags=re.MULTILINE | re.DOTALL)


def sample_snapshot_checks(rtl):
    """Check the rename ring at the edge that consumes the dequeue.

    LiveHD emits an immediate combinational assertion. Verilator can
    evaluate it after head advances but before dequeue settles, reporting
    a spurious underflow on the final pop. Keep the predicate unchanged.
    """
    return re.sub(
        r"^always_comb begin(?=\n`endif\n  assert .*assert at lavender/performance/backend/pyrope/Snapshot\.prp:\d+)",
        "always @(posedge clock) begin",
        rtl,
        flags=re.MULTILINE,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lhd")
    parser.add_argument("design", choices=["jasmine", "garden", "chip2"])
    args = parser.parse_args()
    work = Path("build/compare", args.design).resolve()
    work.mkdir(parents=True, exist_ok=True)
    flags = []
    emit_flags = []
    if args.design in ("garden", "chip2"):
        inputs = ["reset", "stall"]
        if args.design == "garden":
            source = rtl_source = "tests/Garden.prp"
            test, top, cycles = "garden.boot", "BootGarden", 1200
            outputs = ["clients", "retired", "committed", "hit", "miss", "tapped", "fetched", "failed"]
            driver = Path("tools/boot.cpp")
        else:
            source = rtl_source = "tests/Chip.prp"
            test, top, cycles = "chip.sharing", "BootChip", 2400
            outputs = ["cores", "tapped", "retired", "escaped", "failed"]
            driver = Path("tools/chip.cpp")
        # Verilator 5.054 fails on the variable bank index in Minion's
        # rolled data-array loop. Unroll it when emitting the RTL.
        emit_flags = ["--set", "compile.unroll=true"]
        # Emit all warnings to the log. The imported cores have unused output
        # pins and Verilator reports combinational paths in the emitted RTL.
        # Building the large C++ model dominates a short boot replay.
        flags = ["-Wno-fatal", f"-I{os.environ['LIVEHD']}/tech/rtl", "-MAKEFLAGS", "OPT_FAST=-O0"]
    else:
        source, rtl_source = "tests/Jasmine.prp", "jasmine/Jasmine.prp"
        test, top, cycles = "jasmine.replay", "Jasmine", 512
        inputs = ["reset", "valid", "accept", "rspValid", "target", "ready"]
        outputs = ["grant", "reply", "receive"]
        driver = Path("tools/replay.cpp")

    probes = ",".join("dut." + k for k in inputs + outputs)
    capture(
        [
            args.lhd,
            "sim",
            source,
            test,
            "--workdir",
            work / "native",
            "--probe",
            probes,
            "--diag-fmt",
            "pretty",
        ],
        work / "native.log",
    )
    rows = json.loads((work / "native/sim/sim_debug.json").read_text())["probe"]["rows"]
    if [row["cycle"] for row in rows] != list(range(cycles)):
        raise SystemExit(f"Expected {cycles} consecutive cycles in the LiveHD trace")

    rtl = work / f"{top}.v"
    entity = f"{Path(rtl_source).stem}.{top}"
    capture(
        [
            args.lhd,
            "compile",
            rtl_source,
            "--top",
            entity,
            "--workdir",
            work / "emit",
            "--emit",
            f"verilog:{rtl}",
            *emit_flags,
            "--diag-fmt",
            "pretty",
        ],
        work / "emit.log",
    )
    replay = work / f"{top}.replay.v"
    replay.write_text(sample_snapshot_checks(phase_latches(rtl.read_text())))
    obj = work / "obj"
    capture(
        [
            "verilator",
            "--cc",
            "--exe",
            "--build",
            "-j",
            "4",
            "--top-module",
            top,
            "--Mdir",
            obj,
            *flags,
            replay,
            driver.resolve(),
        ],
        work / "verilator.log",
    )

    stimulus = "".join(" ".join(str(r["dut." + k]) for k in inputs) + "\n" for r in rows)
    run = subprocess.run([obj / f"V{top}"], input=stimulus, text=True, stdout=subprocess.PIPE, check=False)
    (work / "verilator.trace").write_text(run.stdout)
    if run.returncode:
        raise SystemExit(f"RTL replay failed. See {work / 'verilator.trace'}")
    for r, line in zip(rows, run.stdout.splitlines(), strict=True):
        for field, value in zip(outputs, map(int, line.split()), strict=True):
            expected = r["dut." + field]
            if value != expected:
                raise SystemExit(f"Cycle {r['cycle']} {field}: LiveHD {expected}, Verilator {value}")
    print(f"Matched {cycles} cycles of {test} on LiveHD and Verilator")
    print(f"Logs and traces: {work}")


if __name__ == "__main__":
    main()
