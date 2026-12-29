# Open-Source-First FPGA Workflow

This repository uses fast open-source gates in WSL2/Linux for day-to-day RTL work, then uses a remote Linux Vivado host for AMD/Xilinx physical implementation and release artifacts. This reduces workstation memory pressure and keeps the licensed tool out of normal edit/test loops.

It is a **verification and estimation path**, not a replacement for Vivado sign-off. Vivado remains required for the Zynq MPSoC Block Design, XDC interpretation, device-specific implementation, final timing/DRC checks, and `.bit`, `.pdi`, and `.xsa` generation.

## Gate Order

```mermaid
flowchart LR
    S0[Stage 0: approved SPEC.md] --> P[Python golden model and vectors]
    P --> V[Verilator lint]
    V --> C[Cocotb + Verilator regression]
    C --> Y[Yosys xcup resource estimate]
    Y --> R[Remote Vivado OOC / synth / P&R]
    R --> H[Bitstream, XSA, Phase 1 hardware smoke test]
```

Do not enter RTL generation until Stage 0 is approved, and do not rely on a green open-source path to skip the Vivado or board-validation gates.

## WSL2 Fast Gates

Keep the repository on the WSL2 Linux filesystem (for example, `~/projects/python-to-fpga-template`), not under `/mnt/c`, to avoid slow cross-filesystem metadata and build I/O.

Install and pin the following tools in an environment manifest, container image, or CI setup:

| Tool | Purpose | Required use |
| :--- | :--- | :--- |
| Python 3.10+ | Golden model/vector generation | Stage 1 |
| Verilator | Warning-fatal static lint and high-speed simulation | Stages 2B/2C |
| Cocotb | Python-driven AXI stream regression | Stage 2C |
| Yosys + Slang frontend | Early UltraScale+ cell/resource estimate | Pre-synthesis budget gate |
| GNU Make | Cocotb build driver | Stage 2C |

For the Python-side dependencies, create and activate a WSL virtual environment, then install [`requirements-open-source.txt`](../requirements-open-source.txt). The bundled canary test currently drives its AXI transactions directly; use `cocotbext-axi` for richer AXI4 and AXI4-Lite agents in future blocks.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-open-source.txt
```

Run the bundled canary gates from the repository root:

```bash
./sim/run_open_source_gates.sh
```

The runner:

1. checks the Python golden model and regenerates committed test vectors;
2. runs warning-fatal `verilator --lint-only -Wall` against the SystemVerilog top;
3. runs `make -C sim -f Makefile.cocotb SIM=verilator`, which checks reset defaults, AXI4-Lite `VERSION`, golden data, `TLAST`, randomized source bubbles, and randomized AXI4-Stream backpressure; and
4. runs `synth_xilinx -family xcup` and `stat` in Yosys for the target family.

Full raw output is saved in `build/open_source/logs/`; each gate has a filtered companion `*.summary.log`, which is the only tool output printed to the terminal. The script records and returns each tool's direct exit status, so log collection never turns a failed EDA command into a false pass.

### Lint policy

Lint warnings are failures unless they have a documented, local rationale. Avoid global `-Wno-*` suppressions: they make warnings disappear for unrelated logic. The Cocotb build uses `-Wno-fatal` only because lint is a separate, warning-fatal gate; this permits simulation compatibility warnings to remain visible without duplicating the lint policy.

### Yosys resource-budget policy

The supplied command targets `xcup`, the UltraScale+ family used by `xczu9eg-ffvb1156-2-e`. It deliberately invokes Yosys with the open-source Slang SystemVerilog frontend (`yosys -m slang`), which supports the canary's unpacked-array ports. A distribution-provided Yosys using only `read_verilog -sv` is insufficient: its native parser has limited SystemVerilog support and does not support these ports. Activate an OSS CAD Suite release containing the Slang plugin before running the estimate gate.

Record a per-block resource budget in `SPEC.md` and compare Yosys counts to it, with deliberate headroom for divergence from Vivado.

Do not use this result as proof of final LUT, FF, SRL, BRAM, URAM, or DSP packing. Yosys does not replace Vivado's implementation algorithms, IP, clocking, or constraints. Changes that depend on Xilinx primitive inference must still pass the Vivado OOC gate.

### Compatibility boundary

The current canary uses SystemVerilog unpacked arrays, variable declarations within procedural blocks, reset-free initialized datapath arrays, and a Verilog-2001 IPI wrapper. Test the exact RTL and the pinned Yosys/Verilator versions before adopting the path for a new block. Treat unsupported parsing or simulation behavior as a fast-gate failure to resolve—not as a reason to disable checks.

## Remote Vivado Sign-Off

After the local gates pass, submit an immutable source revision to the licensed Linux server. Use a clean server-side checkout or archive at the exact commit; do not copy a developer's build directory.

The sign-off request must record:

- repository URL and immutable Git commit;
- Vivado version, installation path, licensing configuration, and board repository version;
- `FPGA_PART`, `FPGA_BOARD_PART`, `FPGA_CLK_MHZ`, and a server-local `FPGA_BUILD_DIR`;
- server job/memory allocation and parallel-job cap;
- command and result for OOC synthesis, top synthesis, implementation, bitstream/XSA export, and Phase 1 hardware validation.

Example server sequence after checking out the reviewed commit:

```bash
export FPGA_BUILD_DIR=/scratch/fpga-builds/canary_fir/<commit>
vivado -mode batch -nojournal -nolog -source vivado/run_ooc_synth.tcl
vivado -mode batch -nojournal -nolog -source vivado/build_bitstream.tcl -tclargs synth
vivado -mode batch -nojournal -nolog -source vivado/build_bitstream.tcl -tclargs impl
vivado -mode batch -nojournal -nolog -source vivado/build_bitstream.tcl -tclargs bitstream
```

The implementation passes only when it reports `WNS >= 0`, `TNS = 0`, `WHS >= 0`, `THS = 0`, `WPWS >= 0`, fully routed nets, and zero DRC errors. If setup timing fails, save the three worst paths alongside the raw reports and return to RTL/pipeline planning; do not tune based solely on filtered terminal output.

Store raw Vivado logs, utilization/timing reports, checkpoints, and release binaries outside Git in tagged release storage. Keep the sources, `SPEC.md`, `INTEGRATION.md`, register headers, test vectors, and a concise release summary in Git.

## Cross-Simulator Confidence

Use the Cocotb/Verilator regression as the fast default path. Retain the existing XSim testbench and run it at milestones or whenever simulator-sensitive behavior, Xilinx IP, timing checks, or the IPI wrapper changes. A green Verilator regression and a green XSim regression should both precede remote P&R for material RTL changes.

Finally, run the existing Phase 1 JTAG/AXI4-Lite `VERSION` readback and DMA loopback after bitstream creation before external PHY, RF, or board-bench work.
