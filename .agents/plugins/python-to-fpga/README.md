# Python-to-FPGA Bitstream Plugin (`python-to-fpga` v2.1.0)

This Antigravity plugin packages **Path 2 (Stage 0 `SPEC.md` Requirements -> Stage 1 Python Golden Reference -> Direct Synthesizable SystemVerilog -> WSL2 Verilator/`cocotb` Verification -> Vivado Bitstream & `INTEGRATION.md` Handoff)** with strict two-part workflow guardrails: Part A stays 100% Vivado-free in WSL2, while Part B runs headless Vivado (Linux build server or approved local Windows workstation) with scoped CDC, checkpointed P&R, and automated `--strict` sign-off.

## Two-Part Architecture
- **Stage 0 & Stage 1 (Pre-RTL Gates):** Collaborative `SPEC.md` sign-off (`Status: APPROVED`, `0` open questions), followed by float + bit-exact fixed-point Python golden reference (`python/<block>_golden.py`) and `$readmemh` `.mem` vectors (`python/generate_<block>_vectors.py`).
- **Part A — Local Laptop / PC via WSL2 (Zero Vivado):** Stage 2A dual-compatible SV authoring (`Verilator >= 5.020` & `5.054` + Vivado), Stage 2B `Verilator` static lint across RTL + Verilog-2001 IPI wrapper (+ optional `Yosys` + Slang `read_slang` early estimate), Stage 2C `cocotb` + `Verilator` + `pytest` unit co-simulation (retaining XSim `.bat`/`.sh` as optional fallback), and Stage 2D dual-clock E2E co-simulation + repo hygiene (`scripts/check_repo.py`) + static Tcl checks + Handover Pack.
- **Part B — Vivado Back-End (`Stage 2E -> 2F`):** Headless OOC budgets, IPI Block Design + top synthesis with scoped CDC (`USED_IN {implementation}`, `PROCESSING_ORDER LATE`, no blanket `set_clock_groups -asynchronous`), checkpointed P&R (`post_synth.dcp` -> `placed.dcp` -> `post_route.dcp`, selectable `default|aggressive|congestion` profiles, incremental `timing_closure.tcl`), strict fail-closed report sign-off (`parse_vivado_reports.py --strict`), `.bit`/fixed `.xsa`, Phase 1/2 bring-up (`.hwh` contract gate + `fsync()`'d `startup.jsonl`), `sw/` register headers, `INTEGRATION.md`, and closed-loop `reports/` return on failure.

## What Is Inside
- **[rules/AGENTS.md](rules/AGENTS.md)** — Always-on rules enforcing Stage 0/1 approval gates, **Zero Local Vivado** in Part A, WSL2 native-FS isolation (`~/fpga_wsl_work`), persistent out-of-tree Vivado build dirs, scoped CDC, fail-closed sign-off, and clean-repo hygiene.
- **[skills/python-to-bitstream/SKILL.md](skills/python-to-bitstream/SKILL.md)** — Execution runbook across Stages 0 through 2F, Handover Checklist, Linux/Windows Part B modes, and closed-loop `reports/` iteration.
- **[skills/python-to-bitstream/references/spec_template.md](skills/python-to-bitstream/references/spec_template.md)** — Collaborative Stage 0 `SPEC.md` requirements template & agreement checklist.
- **[skills/python-to-bitstream/references/integration_template.md](skills/python-to-bitstream/references/integration_template.md)** — Stage 2F Software & RTL integration handoff guide template (`INTEGRATION.md`).
- **[skills/python-to-bitstream/references/lessons_learned.md](skills/python-to-bitstream/references/lessons_learned.md)** — 24 real failure modes (`L1`–`L24`) from ZCU102, VCU118, Vivado 2026.1, and WSL2 Verilator/`cocotb` flows (`Trigger -> Failure -> Preventive Pattern -> Check`).
- **[skills/python-to-bitstream/references/vivado_recipes.md](skills/python-to-bitstream/references/vivado_recipes.md)** — Parameterized Tcl, Verilog-2001 IPI wrappers, `USED_IN implementation` + `PROCESSING_ORDER LATE` scoped CDC Tcl, `current_instance` scoping, post-opt/post-route sign-off gates, `timing_closure.tcl`, headless server runner, and XSDB JTAG sequences.
- **[skills/python-to-bitstream/scripts/scaffold_block.py](skills/python-to-bitstream/scripts/scaffold_block.py)** — Stdlib-only Python generator (run post-Stage 0) creating Stage 1 golden, `.mem` exporter, RTL starter, `sim/cocotb/test_<block>_cocotb.py`, `tb/tb_<block>.sv`, and optional XSim `.bat`/`.sh` fallbacks.

## Prerequisites
- **Part A (Local WSL2 Ubuntu):** `uv` (`pyproject.toml`, Python 3.10+), `Verilator >= 5.020` (`5.054` recommended), `cocotb`, `pytest` (optional: `cocotbext-axi`, `yosys` with Slang `read_slang` plugin, `Surfer` VS Code extension).
- **Part B (Linux Build Server or Approved Windows Workstation):** AMD Vivado / XSDB (`2024.x–2026.x`, invoked via `vivado/run_server_<board>.sh` or `vivado/run_<board>_win.ps1`; XSim fallback optional).

## Installation

### Antigravity (Per-Repository)
Place this folder at `<repo>/.agents/plugins/python-to-fpga/`. It loads automatically when opening the workspace.

### Antigravity (Global — All Projects)
Copy this folder to `~/.gemini/config/plugins/python-to-fpga/`:
- **PowerShell:** `Copy-Item -Recurse -Force ".agents\plugins\python-to-fpga" "$env:USERPROFILE\.gemini\config\plugins\python-to-fpga"`
- **Bash:** `cp -r .agents/plugins/python-to-fpga ~/.gemini/config/plugins/python-to-fpga`

### Other AI Coding CLIs (Skill Only)
Copy `skills/python-to-bitstream/` to `.claude/skills/`, `.agents/skills/`, `.gemini/skills/`, or `.opencode/skills/`.
