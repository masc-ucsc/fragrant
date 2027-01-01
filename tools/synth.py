"""Map a Pyrope top with matched clock and IO constraints across libraries."""

import argparse
import gzip
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path


def checksum(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return f"{digest.hexdigest()}  {path}\n"


def liberty(path, out):
    if not path.is_file():
        raise SystemExit(f"Missing Liberty file {path}. See README.md for technology setup.")
    if path.suffix == ".gz":
        with gzip.open(path, "rb") as src, (out / "cells.lib").open("wb") as dest:
            shutil.copyfileobj(src, dest)
        path = out / "cells.lib"
    with path.open("rb") as stream:
        unit = re.search(rb'\btime_unit\s*:\s*"?1\s*(ns|ps)\b', stream.read(65536))
    if not unit:
        raise SystemExit(f"Expected a 1 ns or 1 ps Liberty time unit in {path}")
    return path.resolve(), 1000 if unit[1] == b"ns" else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lhd", required=True)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--tech", choices=["lhdfake2n", "asap7"], required=True)
    parser.add_argument("--fake-lib", type=Path, required=True)
    parser.add_argument("--asap7-lib", type=Path, required=True)
    parser.add_argument("--mapper", choices=["bsyn", "abc"], required=True)
    parser.add_argument("--period-ps", type=int, required=True)
    parser.add_argument("--set", action="append", default=[], metavar="KEY=VALUE")
    args = parser.parse_args()
    if args.period_ps <= 0:
        parser.error("--period-ps must be positive")
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    path = args.fake_lib if args.tech == "lhdfake2n" else args.asap7_lib
    cells, scale = liberty(path, out)
    period = args.period_ps / scale
    top = args.source.stem
    clock, resets = ("clk_i", "rst_c_ni rst_d_ni rst_w_ni") if top == "minion_top" else ("clock", "reset")
    sdc = out / "clock.sdc"
    sdc.write_text(
        f"create_clock -name {clock} -period {period} [get_ports {clock}]\n"
        f"set inputs [lsearch -inline -all -not -exact [all_inputs] [get_ports {clock}]]\n"
        f"set_input_delay {period / 5} -clock {clock} $inputs\n"
        f"set_output_delay {period / 5} -clock {clock} [all_outputs]\n"
        f"set_false_path -from [get_ports {{{resets}}}]\n"
    )
    report = out / "result.json"
    # A sibling LiveHD checkout can be rebuilt between benchmark runs.
    binary = shutil.which(args.lhd)
    if not binary:
        parser.error(f"LiveHD executable unavailable: {args.lhd}")
    hashes = [checksum(path) for path in (Path(binary), cells, sdc)]
    subprocess.run(
        [
            binary,
            "synth",
            args.source,
            "--top",
            f"{top}.{top}",
            "--workdir",
            out,
            *(item for setting in args.set for item in ("--set", setting)),
            "--set",
            f"synth.liberty={cells}",
            "--set",
            f"synth.sdc={sdc}",
            "--set",
            f"synth.mapper={args.mapper}",
            "--set",
            f"synth.delay={args.period_ps}",
            "--set",
            "lhd.incremental=false",
            "--stats",
            "--result-json",
            report,
            "--diag-fmt",
            "pretty",
        ],
        check=True,
    )
    result = json.loads(report.read_text())
    hashes.extend(checksum(Path(path)) for path in result["inputs"])
    (out / "inputs.sha256").write_text("".join(hashes))
    for design in result["qor"]["sta"]["designs"]:
        timing = design["setup_summary"]["clock_frequencies"][clock]
        if timing["period_ps"] != args.period_ps:
            raise SystemExit(f"Unexpected clock period in {report}")
        print(
            f"{design['module']}  {design['cells']} cells  area {design['area']:.3f}  "
            f"setup WNS {timing['wns_ps']:.2f} ps"
        )
        if not (design["constraints_complete"] and design["timing_cells_complete"]):
            print("Warning: incomplete timing coverage. Inspect the STA report before comparing.")
    print(report)


if __name__ == "__main__":
    main()
