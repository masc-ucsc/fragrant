"""Use LiveHD to compile SmolRV64, exercise its L1s or boot it through Lavender L2."""

import argparse
import os
from pathlib import Path
import subprocess


def boot_sources(core: Path, out: Path, files: list[Path]):
    # Keep the retirement trace enabled. Only the PRF needs SYNTHESIS
    # to omit the optional +a1 seed, unsupported in LiveHD.
    prf = out / "prf.v"
    prf.write_text('`define SYNTHESIS\n`include "smolrv64_prf.v"\n`undef SYNTHESIS\n')
    files[files.index(core / "smolrv64_prf.v")] = prf

    def stage(source: Path, edits: list[tuple[str, str]]):
        text = source.read_text()
        for old, new in edits:
            if text.count(old) != 1:
                raise ValueError(f"Review the Fragrant boot adaptation for {source}: {old}")
            text = text.replace(old, new)
        staged = out / source.name
        staged.write_text(text)
        files[files.index(source)] = staged

    # The external CPU ties mcause to zero on reset. Add the platform
    # input only in the boot build, keeping standalone Smol unchanged.
    cause_port = ("hart_id,", "hart_id, input wire [4:0] reset_cause,")
    stage(core / "smolrv64_core.v", [
        cause_port,
        (".hart_id(hart_id),", ".hart_id(hart_id), .reset_cause(reset_cause),"),
    ])
    stage(core.parent / "src/csr_file.v", [
        cause_port,
        ("mcause<=0;", "mcause<={59'd0, reset_cause};"),
    ])

    # Preserve the widths of two ROB expressions across LiveHD's Pyrope
    # export. NCOL_S is [CB:0] and fw is a single bit. Apply only to the
    # staged copy, and fail visibly if the upstream idioms change.
    stage(core / "smolrv64_rob.v", [
        ("localparam [CB:0] NCOL_S = NCOL;", "localparam [CB:0] NCOL_S = NCOL[CB:0];"),
        ("& ~fw) | (rp_v", "& !fw) | (rp_v"),
    ])


def compile_cpu(lhd: str, src: Path, out: Path, boot: bool):
    core = src / "core"
    # The synthesis branch removes the optional +a1 testbench seed from
    # the register file. Only ts_store needs its portable RAM branch
    # instead of the FPGA-specific XPM instance. Scope the change to that
    # translation unit, leaving the external checkout untouched.
    store = out / "ts_inferred.v"
    store.write_text('`undef SYNTHESIS\n`include "ts_store.v"\n')
    pipeline = (
        "core pending bankq mwram frontend fring predictor exec lsu vu vmd vfp "
        "rename prf iq sq lq rob dslot gclass sdpram_be uram_be"
    ).split()
    helpers = (
        "fetch aligner rvc_expand decode_slot decode_operands decode_exec decode_fp "
        "exec_alu branch_unit mul3 divider csr_file mmu alu fp_divsqrt fp_fma smolrv64_sdpram"
    ).split()
    files = [core / f"smolrv64_{name}.v" for name in pipeline]
    files.extend(src / "src" / f"{name}.v" for name in helpers)
    files.extend([src / "src/fp_unit.sv", core / "ts_fill.v", core / "ts_pred.v", store])
    emit = []
    flags = ["+define+SYNTHESIS"]
    if boot:
        boot_sources(core, out, files)
        emit = ["--emit-dir", f"pyrope:{out / 'core'}/"]
        flags = ["-GRESET_PC=64'h80000000"]
    subprocess.run([
        lhd, "compile", "verilog", "--top", "smolrv64_core", "--workdir", out / "cpu",
        "--diag-fmt", "pretty", *emit, *files, "--", f"+incdir+{core}", f"+incdir+{src / 'src'}",
        "--allow-use-before-declare", *flags,
    ], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lhd", required=True)
    parser.add_argument("--smol", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--boot", action="store_true", help="Boot Smol through the Garden cache hierarchy")
    modes.add_argument("--cpu", action="store_true", help="Compile the standalone Verilog CPU")
    args = parser.parse_args()
    out = args.out.resolve()
    src = args.smol.resolve()
    if src == out or src in out.parents:
        parser.error("Choose an output directory outside the Smol checkout")
    out.mkdir(parents=True, exist_ok=True)
    if args.cpu or args.boot:
        compile_cpu(args.lhd, src, out, args.boot)
    if args.cpu:
        return
    core = src / "core"
    caches = [
        ("rv_icache", core / "rv_icache.v", src / "src/smolrv64_sdpram.v"),
        ("rv_dcache", core / "rv_dcache.v", core / "smolrv64_sdpram_be.v"),
    ]
    for name, rtl, ram in caches:
        # The CPU carries a 17-bit fetch tag. Match the physical tag
        # width to the upstream CPU's default PABITS.
        params = ["-GRTW=17", "-GPGW=33"] if name == "rv_icache" else []
        subprocess.run([
            args.lhd, "compile", rtl, ram, "--top", name, "--workdir", out / (name + "_work"),
            "--emit-dir", f"pyrope:{out / name}/", "--diag-fmt", "pretty",
            "--", "--allow-use-before-declare", *params,
        ], check=True)
    root = Path(__file__).resolve().parents[1]
    test = "SmolBoot.prp" if args.boot else "SmolCaches.prp"
    templates = ["soc/SmolData.prp.in", "soc/SmolPeers.prp.in", f"tests/{test}.in"]
    if args.boot:
        templates.extend(["soc/SmolCPU.prp.in", "soc/SmolGroup.prp.in"])
    for template in templates:
        source = root / template
        generated = out / source.stem
        generated.write_text(source.read_text().replace("@ROOT@", os.path.relpath(root, out)))
    subprocess.run([
        args.lhd, "sim", out / test, "--workdir", out / "work", "--diag-fmt", "pretty",
    ], check=True)


if __name__ == "__main__":
    main()
