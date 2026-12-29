# Python-to-FPGA Bitstream Template & Agent Plugin

A ready-to-use **GitHub Template Repository** + **Antigravity Plugin** (`python-to-fpga`) implementing **Path 2: SPEC.md Requirements -> Python Golden Reference -> Synthesizable SystemVerilog RTL -> FPGA Bitstream**. Its default workflow is **open-source-first**: run fast WSL2/Linux checks locally, then reserve licensed Vivado for physical implementation and final hardware handoff.

Originally battle-tested while delivering a timing-closed 5G NR O-RAN vDU bitstream on AMD Zynq UltraScale+ (`ZCU102 xczu9eg`, `245.761 MHz`, 10GBASE-R XGMII + 8-lane JESD204C TX), this template extracts the domain-agnostic engineering workflow, Vivado Tcl/XDC recipes, and pitfalls catalog into a clean starter kit with a **runnable 15-tap symmetric FIR canary block (`canary_fir`)**.

> **Human Playbook:** Read [docs/PLAYBOOK.md](docs/PLAYBOOK.md) for the full stage-by-stage workflow, architecture flowchart, and Phase 1 / Phase 2 bring-up methodology.  
> **Open-Source-First Flow:** Read [docs/OPEN_SOURCE_FIRST.md](docs/OPEN_SOURCE_FIRST.md) for WSL2 prerequisites, fast gates, resource-estimate limits, and the remote Vivado sign-off handoff.
> **Integration Guide:** Read [INTEGRATION.md](INTEGRATION.md) for deliverable storage rules plus Track A (SoC/SW) & Track B (RTL/IPI) integration steps.  
> **Lessons Learned Catalog:** Read [lessons_learned.md](.agents/plugins/python-to-fpga/skills/python-to-bitstream/references/lessons_learned.md) to avoid the 24 most expensive Python-to-Vivado traps (`L1`–`L24`) before writing RTL.

---

## Use This Template — Quick Start

### 1. Prerequisites
- **Python 3.10+** (verified on Python 3.15 — the canary uses Python's standard library only; zero `pip install` needed).
- **WSL2/Linux fast gates:** Verilator, Yosys, GNU Make, and a Python environment with Cocotb. Pin their versions in your project or CI environment; see [Open-Source-First Flow](docs/OPEN_SOURCE_FIRST.md).
- **AMD Vivado sign-off host** (`2024.x–2026.x`, verified with Vivado 2026.1 on `xczu9eg-ffvb1156-2-e`).
  - Windows batch scripts honor `VIVADO_BIN` (default `C:\AMDDesignTools\2026.1\Vivado\bin`).
  - Linux/macOS shell scripts use `VIVADO_BIN` or `vivado` on `PATH`.
- **Optional MCP Servers (recommended in Antigravity):** `vivado` and `vivado-doc-search` for live doc lookup and interactive Tcl execution.

### 2. Run the Canary Block End-to-End

On WSL2/Linux, run the inexpensive local gates first. All logs and simulation build artifacts stay out-of-tree under `~/fpga_wsl_work/python_to_fpga_template` (override via `OPEN_SOURCE_BUILD_DIR`), printing a short summary without masking failed commands:

```bash
./sim/run_open_source_gates.sh
```

This performs Python golden/vector checks, warning-fatal Verilator lint across both RTL and the Verilog-2001 IPI wrapper, UltraScale+ Yosys+Slang estimation, a Cocotb/Verilator golden-vector regression with randomized bubbles and backpressure, and static Tcl brace/bracket checks. Yosys utilization is an **estimate**, not Xilinx implementation sign-off.

After those gates pass, submit the same Git commit to the Linux host with the Enterprise Vivado license for OOC synthesis, P&R, and bitstream generation.

The Vivado commands below remain the compatibility and physical-sign-off flow:

```powershell
# Stage 1: Verify floating-point vs. bit-exact fixed-point Python model (~0.1 s)
py python/canary_fir_golden.py

# Stage 1: Generate $readmemh stimulus, coefficient, and golden expected .mem vectors
py python/generate_canary_vectors.py

# Stage 2B: Fast RTL + Verilog-2001 wrapper syntax & Vivado synth_design -lint (< 1 min)
sim\run_lint.bat                  # Linux/macOS: ./sim/run_lint.sh

# Stage 2C: Vivado XSim bit-exact co-simulation across 4 AXI-Lite/Stream scenarios (< 30 s)
sim\run_sim_canary.bat            # Linux/macOS: ./sim/run_sim_canary.sh

# Stage 2E-1: Out-of-Context (OOC) block synthesis budget at 245.761 MHz (~30-60 s)
C:\AMDDesignTools\2026.1\Vivado\bin\vivado.bat -mode batch -nojournal -nolog -source vivado/run_ooc_synth.tcl
```

To run the full Zynq MPSoC Block Design synthesis, P&R, and `.bit` + fixed `.xsa` generation (**Stage 2E-2 -> 2E-3 -> 2F**, builds into `C:\fpga_build\python_to_fpga_canary` on Windows, `/tmp/python_to_fpga_canary` on Linux, or `$env:FPGA_BUILD_DIR`):

```powershell
vivado -mode batch -nojournal -nolog -source vivado/build_bitstream.tcl -tclargs synth
vivado -mode batch -nojournal -nolog -source vivado/build_bitstream.tcl -tclargs impl
vivado -mode batch -nojournal -nolog -source vivado/build_bitstream.tcl -tclargs bitstream
```

### Canary Verification Baseline (Verified on Vivado 2026.1 / `xczu9eg-ffvb1156-2-e`)

| Stage | Target / Command | Verified Result |
| :--- | :--- | :--- |
| **Stage 0** | [SPEC.md](SPEC.md) (Requirements Specification) | `APPROVED` canary baseline (15-tap symmetric Q1.15 FIR, ZCU102 @ `245.761 MHz`, AXI4-Lite/Stream spec) |
| **Stage 1** | `python/canary_fir_golden.py` + `generate_canary_vectors.py` | PASS (`DC=-0.0003 dB`, `Stop=-56.93 dB`, `Nyq=-45.85 dB`, `Float-vs-Fixed MaxErr=0.5000 LSB`, 5 `.mem` files) |
| **Stage 2B** | `sim/run_lint.bat` (`xvlog -sv` + `synth_design -lint`) | PASS (`0` errors, `0` critical warnings, `0` linter violations across RTL + BD wrapper) |
| **Stage 2C** | `sim/run_sim_canary.bat` (4 scenarios, bubbles + backpressure) | `ALL TESTS PASSED (0 ERRORS)` (`VERSION=0x46495231`, 256 default, 256 custom AXI-Lite, 32 bypass) |
| **Stage 2E-1** | `vivado/run_ooc_synth.tcl` @ `245.761 MHz` (`T=4.069 ns`) | `WNS=+0.525 ns`, `WHS=+0.039 ns`, `WPWS=+1.502 ns` (`178` CLB LUTs = `162` logic + `16 SRL16E`, `447` FFs, `10 DSP48E2`, `0` latches) |

---

## Reusing the Bundled Agent Plugin

This template ships an Antigravity Plugin (`v2.1.0`) at [`.agents/plugins/python-to-fpga/`](.agents/plugins/python-to-fpga/) containing always-on Stage 0–2F guardrails (`rules/AGENTS.md`), the step-by-step skill (`SKILL.md`), references (`spec_template.md`, `integration_template.md`, `lessons_learned.md`, `vivado_recipes.md`), and a new-block generator (`scaffold_block.py`).

### Option A — Antigravity (Automatic Per-Repository)
Clone or instantiate this template and open it in Antigravity. Workspace plugins under `.agents/plugins/` are discovered automatically—no setup required.

### Option B — Antigravity (Install Globally for All Future Projects)
Copy the plugin directory into your global Antigravity config folder:
- **Windows (PowerShell):**
  ```powershell
  Copy-Item -Recurse -Force ".agents\plugins\python-to-fpga" "$env:USERPROFILE\.gemini\config\plugins\python-to-fpga"
  ```
- **Linux / macOS:**
  ```bash
  cp -r .agents/plugins/python-to-fpga ~/.gemini/config/plugins/python-to-fpga
  ```

### Option C — Other AI Coding CLIs (Portable Skill Only)
Copy `.agents/plugins/python-to-fpga/skills/python-to-bitstream/` into your tool's skill directory:
- **Claude Code:** `.claude/skills/python-to-bitstream/` (or `~/.claude/skills/`)
- **Codex:** `.agents/skills/python-to-bitstream/` (or `~/.agents/skills/`)
- **Gemini CLI:** `.gemini/skills/python-to-bitstream/` (or `~/.gemini/skills/`)
- **OpenCode:** `.opencode/skills/python-to-bitstream/` (or `~/.config/opencode/skills/`)

### Scaffolding Your Own DSP Block
First complete **Stage 0** by collaboratively writing and agreeing on all items in `SPEC.md` (starting from [`spec_template.md`](.agents/plugins/python-to-fpga/skills/python-to-bitstream/references/spec_template.md)). Once `SPEC.md` is approved, use the bundled CLI helper to generate Stage 1 golden, vector exporter, Stage 2A SV starter, Stage 2C testbench, and XSim scripts in one step:

```powershell
py .agents/plugins/python-to-fpga/skills/python-to-bitstream/scripts/scaffold_block.py --block my_dsp --repo . --magic MDSP
```

---

## Repository Structure

```text
python-to-fpga-template/
├── .agents/plugins/python-to-fpga/   # Turnkey Antigravity Plugin + portable skill & lessons learned
│   ├── plugin.json
│   ├── README.md
│   ├── assets/logo.svg
│   ├── rules/AGENTS.md               # Always-on Stage 0-2F fast-loop & hygiene rules
│   └── skills/python-to-bitstream/
│       ├── SKILL.md
│       ├── references/
│       │   ├── spec_template.md        # Stage 0 collaborative SPEC.md template & agreement checklist
│       │   ├── integration_template.md # Stage 2F Software & RTL integration handoff template
│       │   ├── lessons_learned.md      # 24 real Stage 1->2F failure modes & preventive checks (L1-L24)
│       │   └── vivado_recipes.md       # Copy-pasteable Tcl, IPI wrapper, XDC, XSDB recipes
│       └── scripts/scaffold_block.py   # Starter generator for new DSP blocks (post-Stage 0)
├── AGENTS.md                           # Repo defaults (part/clock) + pointer to plugin
├── README.md
├── SPEC.md                             # Stage 0 agreed requirements spec (pre-filled canary baseline)
├── INTEGRATION.md                      # Stage 2F deliverable policy + SW & RTL integration guide
├── .gitignore                          # Ignores Vivado/XSim logs, checkpoints, .bit, .xsa, figures
├── docs/
│   └── PLAYBOOK.md                     # Human Stage 0->2F playbook & board adaptation guide
├── python/
│   ├── canary_fir_golden.py            # Float + bit-exact fixed-point 15-tap symmetric FIR model
│   └── generate_canary_vectors.py      # 256-sample Q1.15 stimulus & golden .mem vector exporter
├── rtl/
│   ├── axis_skid.sv                    # Registered 2-entry AXI4-Stream skid buffer
│   ├── canary_fir_regs.sv              # AXI4-Lite slave (VERSION=0x46495231 "FIR1", CTRL, STATUS, COEFF[0..7])
│   ├── canary_fir_core.sv              # Reset-free SRL delay line + symmetric DSP48E2 FIR pipeline
│   └── canary_fir_top.sv               # Integrates regs + core
├── tb/
│   └── tb_canary_fir.sv                # Self-checking TB (VERSION, default, AXI-Lite custom coeffs, bypass)
├── test_vectors/                       # Committed $readmemh golden .mem files
├── sim/
│   ├── run_lint.bat / run_lint.sh      # Stage 2B xvlog + Vivado synth_design -lint
│   └── run_sim_canary.bat / .sh        # Stage 2C XSim bit-exact runner + artifact cleanup
├── vivado/
│   ├── board_config.tcl                # Centralized PART / BOARD_PART / TARGET_CLK_MHZ / BUILD_DIR
│   ├── canary_fir_bd_wrapper.v         # Verilog-2001 IPI wrapper with X_INTERFACE_INFO attributes
│   ├── run_lint.tcl                    # Stage 2B in-memory Vivado lint
│   ├── run_ooc_synth.tcl               # Stage 2E-1 OOC resource/timing budget
│   ├── constraints.xdc                 # Synthesis + implementation physical/clock constraints template
│   ├── impl_cdc.xdc                    # USED_IN {implementation} async CDC & reset fanout template
│   ├── create_bd.tcl                   # Parameterized Zynq MPSoC + ClkWiz + SmartConnect + AXI DMA BD
│   └── build_bitstream.tcl             # Stage 2E-2/2E-3/2F tiered checkpoint build (synth/impl/bitstream)
├── sw/
│   ├── canary_fir_regs.h               # C99/Vitis/Linux AXI4-Lite register definitions & MMIO helpers
│   └── canary_fir_regs.py              # Python/PYNQ AXI4-Lite register map & MMIO helper
└── bringup/
    ├── jtag_bringup.tcl                # XSDB JTAG XSA extraction, psu_init, isolation removal, VERSION check
    └── README_BRINGUP.md               # Phase 1 standalone vs. Phase 2 bench verification checklist
```
