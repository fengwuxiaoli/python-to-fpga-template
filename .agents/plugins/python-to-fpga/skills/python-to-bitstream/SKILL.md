---
name: python-to-bitstream
description: >-
  Guides an end-to-end two-part FPGA hardware design workflow: Stage 0
  collaborative SPEC.md requirements sign-off and Stage 1 Python golden-reference
  modeling; Part A open-source WSL2 verification (uv, Verilator, cocotb, pytest,
  optional Yosys+Slang, static Tcl lint) through a clean handover checkpoint;
  Part B headless Linux server or approved local Windows Vivado 2026.1 OOC
  synthesis, IPI Block Design, scoped CDC, checkpointed P&R timing closure,
  strict fail-closed report parsing, bitstream/XSA bring-up, and INTEGRATION.md
  handoff.
---

# Python-to-Bitstream Two-Part Workflow Runbook

## Overview
Follow this staged **Path 2 (Stage 0 `SPEC.md` -> Stage 1 Python Golden -> Direct SystemVerilog RTL -> WSL2 Co-Sim -> Vivado Bitstream & `INTEGRATION.md`)** runbook whenever creating or modifying FPGA DSP/hardware modules.

The workflow enforces mandatory pre-RTL sign-off gates and splits execution into **two parts**:
- **Part A — Local WSL2 Open-Source Frontend (`Stage 0 -> Stage 2D + Handover`):** Runs 100% Vivado-free on your laptop/PC inside WSL2 Ubuntu (`uv` + `Verilator` + `cocotb` + `pytest`, optional `Yosys` + Slang). Catches requirement, algorithm, fixed-point, syntax, lint, protocol, and CDC/integration bugs in seconds to a few minutes.
- **Part B — Vivado Back-End (`Stage 2E -> Stage 2F`):** Runs headlessly via turnkey batch scripts on a high-RAM Linux build server (`vivado/run_server_<board>.sh`) — or, where a repository explicitly configures local Windows Vivado 2026.1 (`vivado/run_<board>_win.ps1`), only with explicit user go-ahead and host RAM check / `wsl --shutdown`. *Existing `sim/run_sim_*.bat` / `.sh` XSim runners remain as optional cross-checks.*

---

## Prerequisites

### Part A — Local Laptop / PC (WSL2 Ubuntu, Zero Vivado)
- **WSL2 (`Ubuntu-24.04` recommended)** with git repo placed in a local ASCII non-OneDrive folder (e.g., `C:\repo\<project>` -> `/mnt/c/repo/<project>`).
- **Out-of-tree WSL2 work directory** on native Linux storage (`~/fpga_wsl_work/`) for `.venv`, `verilator`/`cocotb` build `obj_dir`s, `pytest` cache, and waves.
- **`uv`** (`pyproject.toml`) managing Python 3.10+, `numpy`, `scipy`, `pytest`, and `cocotb` (`1.9.x+`).
- **`Verilator >= 5.020`** (`5.054` recommended; `--lint-only`, `--binary`, `--sv`, `--timing`). Keep RTL/TBs compatible with both `5.020` and `5.054` (`L15`).
- **Optional Open-Source Enhancements:**
  - `cocotbext-axi` (`uv pip install cocotbext-axi`) for native Python AXI4-Stream / AXI4-Lite drivers and `@pytest.mark.parametrize` sweeps directly against `python/<block>_golden.py`.
  - `Yosys` with the Slang frontend (`yosys -m slang`, `read_slang`) for fast pre-server LUT/FF sanity estimates *(trend indicator only; final `DSP48E2`/`SRLC16E`/`WNS` require Vivado Stage 2E-1)*.
  - `Surfer` VS Code extension + Verilator `--trace-fst` (writing `.fst` traces strictly to `~/fpga_wsl_work/waves/`, never inside the repo).

### Part B — Vivado Host (Linux Server or Approved Windows Workstation)
- **AMD Vivado / XSDB CLI (`2024.x–2026.x`):** `vivado`, `xsdb` (plus optional `xvlog`, `xelab`, `xsim` fallback).
- **Persistent Out-of-Tree Build Dir (`FPGA_BUILD_DIR`):** On Linux use `/tmp/<project>_build` or `/scratch/...`; on Windows use a short path outside the repo, OneDrive, and `%TEMP%` (e.g., `C:\fpga_build\<project>`, because Storage Sense can delete `%TEMP%` checkpoints, `L23`).
- **Optional MCP Tools:** If `vivado-doc-search` MCP is active, use it to check UltraScale+/7-series primitive and IP parameters before Stage 2A/2E authoring. All scripts in `sim/` and `vivado/` must run standalone without MCP.

Before drafting `SPEC.md` (Stage 0), RTL (Stage 2A), Vivado Tcl/XDC (Stage 2E), or `INTEGRATION.md` (Stage 2F), read:
- [references/spec_template.md](references/spec_template.md) — Stage 0 collaborative `SPEC.md` template & agreement checklist
- [references/lessons_learned.md](references/lessons_learned.md) — Lessons `L1`–`L24` (`Trigger -> Failure -> Preventive Pattern -> Check`)
- [references/vivado_recipes.md](references/vivado_recipes.md) — Parameterized Tcl, IPI wrapper, scoped CDC Tcl, sign-off gates, `timing_closure.tcl`, server runner, and XSDB snippets
- [references/integration_template.md](references/integration_template.md) — Stage 2F Software & RTL integration handoff guide template

---

## Scaffolding a New DSP Block

**Prerequisite:** Run `scaffold_block.py` **only after Stage 0 (`SPEC.md`) is fully agreed and approved** by the user.

Scaffold every new block with [scripts/scaffold_block.py](scripts/scaffold_block.py):

```bash
python3 <skill_dir>/scripts/scaffold_block.py --block <snake_case_name> --repo . [--magic <4CHAR>]
```

It creates:
1. `python/<block>_golden.py` — Stage 1 float vs. bit-exact fixed-point golden model.
2. `python/generate_<block>_vectors.py` — Optional `$readmemh` `.mem` exporter into `test_vectors/`.
3. `rtl/<block>.sv` — Verilator + Vivado dual-compatible SV starter (`VERSION` at `0x00`, reset-free data pipe).
4. `sim/cocotb/test_<block>_cocotb.py` — **Primary Part A** `pytest` + `cocotb` + `Verilator` unit test directly validating RTL against `model_fixed` out-of-tree in `~/fpga_wsl_work`.
5. `tb/tb_<block>.sv` — Self-checking SV testbench (`@(negedge clk)` driving for clean Verilator `--timing` & XSim parity).
6. `sim/run_sim_<block>.bat` & `sim/run_sim_<block>.sh` — **Preserved optional XSim fallbacks**.

---

## Part A — Local WSL2 Execution Checklist (`Stage 0 -> Stage 2D + Handover`)

> **Guardrail:** NEVER invoke `vivado`, `xvlog`, `xelab`, or `xsim` locally during Part A.

### Stage 0 — Collaborative Requirements Specification (`SPEC.md`)
1. Copy or start from [references/spec_template.md](references/spec_template.md) and co-author **`SPEC.md`** with the user. Do **not** silently assume ambiguous requirements.
2. Resolve all 7 sections: scope/non-goals; target part, clock frequency, reset policy, throughput (`II`), latency, and resource budgets; mathematical algorithm, operating modes, and framing/`TLAST`/flush behavior; fixed-point Q-formats, rounding, saturation, and quantitative metrics; AXI4-Stream / AXI4-Lite interfaces and register map (`0x00 RO VERSION` 4-byte ASCII magic ID); Stage 1 -> Stage 2F verification criteria; and Open Questions & Assumptions (`0` `OPEN` rows at sign-off).
3. **EXIT GATE (MANDATORY — HARD STOP):** Wait for explicit user agreement on every checklist item (`Status: APPROVED`) before running `scaffold_block.py`, creating `python/*_golden.py`, or advancing to Stage 1. (For incremental edits in an existing repo with an approved spec/ICD, confirm requirement changes first.)

### Stage 1 — Python Golden Reference & Vectors (`~0.5–15 s`, WSL2 `uv`)
1. Implement floating-point and **bit-exact fixed-point** functions in `python/<block>_golden.py` matching `SPEC.md`.
   - Match integer arithmetic 1:1 with SV signed `>>>`: `(acc + (1 << (F - 1))) >> F` (`L1`).
2. Add an executable self-test verifying passband/stopband metrics, fixed-vs-float error bound, bit-growth bounds, and overflow/saturation behavior against `SPEC.md`.
3. Export 2's-complement `$readmemh` files (`val & ((1 << WIDTH) - 1)`) via `python/generate_<block>_vectors.py` into `test_vectors/` whenever SV testbenches or hardware playback consume static `.mem` files.
4. **EXIT GATE (MANDATORY):** Present the Python metrics/plots and fixed-point widths to the user and **wait for explicit approval** before creating or editing `.sv` files.

### Stage 2A — Dual-Compatible SystemVerilog Authoring (`1–10 min`)
1. Add a 32-bit AXI4-Lite slave (`0x000` read-only ASCII `VERSION` ID, `0x004` `CTRL` bypass/enable, `0x008` sticky R/W1C `STATUS`).
2. Keep shift/delay chains **reset-free** with IEEE 1800-2017 declaration initializers so Vivado infers `SRLC16E`/`SRLC32E` AND Verilator compiles cleanly (use nested `'{default: '{default: '0}}` for multi-dimensional arrays; see `L2`, `L15`).
3. Keep `DSP48E2` multipliers (`MREG`) and accumulators (`PREG`) reset-free (`L3`), apply `rst_n` only to valid/control flip-flops and CSRs, drain tails properly on `pipe_en = !m_axis_tvalid || m_axis_tready`, and insert `axis_skid` at subsystem/CDC boundaries (`L4`).
4. Never put default values on module `input` ports (`L15`), tie off unused outputs cleanly, and keep inner pipelined loops inside `generate` blocks rather than behavioral `for` loops to avoid Verilator `BLKLOOPINIT`.
5. Keep a pure Verilog-2001 `vivado/*_bd_wrapper.v` (`X_INTERFACE_INFO` / `X_INTERFACE_PARAMETER`) for IPI Block Design integration (`L10`).

### Stage 2B — Fast WSL2 Verilator Static Lint (+ Optional Yosys+Slang) (`~2–15 s`)
1. Lint all RTL files **and** `vivado/*_bd_wrapper.v` together in WSL2:
   ```bash
   verilator --lint-only -Wall --sv --timing \
     -Werror-LATCH -Werror-MULTIDRIVEN -Werror-UNDRIVEN -Werror-IMPLICIT -Werror-PINMISSING \
     rtl/*.sv vivado/*_bd_wrapper.v
   ```
2. *(Optional)* Run `Yosys` with Slang (`yosys -m slang -p "read_slang --std=1800-2017 ...; synth_xilinx -family xcup; stat"`) for early LUT/FF trend estimation. Do not rely on native `read_verilog -sv` for SV unpacked ports.
3. **EXIT GATE:** `verilator --lint-only` exits `0` with zero latches, multi-driven nets, undriven nets, or missing ports.

### Stage 2C — Per-Block Unit Co-Simulation in WSL2 (`~5–45 s`/block)
1. Prefer `sim/cocotb/test_<block>_cocotb.py` (`Verilator` + `cocotb` + optional `cocotbext-axi` + `pytest`) comparing RTL output directly against `python/<block>_golden.py`, and/or run self-checking `tb/tb_<block>.sv` under `verilator --binary --timing` out-of-tree in `~/fpga_wsl_work/sim_verilator`.
2. In SV testbenches targeting Verilator (`5.020` & `5.054`) + XSim parity (`L15`):
   - Never drive DUT inputs with bare `<=` on `@(posedge clk)`; use `<= #1ps` or drive on `@(negedge clk)` and sample on `@(posedge clk)`.
   - Match every TB signal width exactly to the DUT port width (narrower signals leave upper bits `Z` in XSim vs. zero-extending in Verilator).
3. Verify all 4 conditions: `VERSION`/reset defaults, randomized `tvalid` bubbles + randomized `tready` backpressure against golden expected data, runtime AXI4-Lite CSR/coefficient swap, and bypass/overdrive saturation.
4. Keep `sim/run_sim_<block>.bat` / `.sh` XSim runners functional (with `xsimk.exe` assertion + cleanup, `L8`) as optional fallback for Vivado hosts.
5. **EXIT GATE:** `0` bit mismatches across all scenarios (`pytest` exit `0`), out-of-tree build only.

### Stage 2D — Top Integration, Dual-Clock BD Wrapper, Hygiene & Tcl Static Check (`~1–7 min`)
1. Run **only after 100% of Stage 2B and 2C pass**.
2. Execute end-to-end top SV simulation (`tb_*_chain_top.sv` under Verilator) AND native dual-clock `cocotb` E2E simulation on `vivado/*_bd_wrapper.v` (asynchronous core vs. AXI4-Lite clocks, full CSR/LUT writeback, data stream, and bypass).
3. Run automated hygiene (`scripts/check_repo.py`) and static brace/bracket balance checks on all `vivado/*.tcl` and `bringup/*.tcl` files without invoking `vivado`.
4. **EXIT GATE:** `100%` of Stage 1–2D checks pass via a single reproducible local command (e.g., `./sim/run_wsl_verilator_suite.sh` or `./sim/run_open_source_gates.sh`).

### Handover Checkpoint (`Stage 2D -> Stage 2E`)
Before handing off to a remote Vivado server (or requesting approval for a local Windows Part B run), verify:
1. All `.sh` scripts use Unix LF line endings and are executable (`chmod +x`).
2. Turnkey Part B runner exists (`vivado/run_server_<board>.sh` covering `all|ooc|synth|impl|bitstream|reports` and/or `vivado/run_<board>_win.ps1` with optional split `place|finish|closure` modes) using out-of-tree `$FPGA_BUILD_DIR` and `current_instance`-scoped constraints (`L17`).
3. `python/parse_vivado_reports.py --strict` exists and parses OOC/post-route reports fail-closed (`L18`, `L22`).
4. `docs/SERVER_HANDOVER.md` (for remote server handoffs) lists exact Stage 1–2D evidence, target budgets, server run commands, and return deliverables.
5. **Hygiene Gate:** Run `scripts/check_repo.py` (or `find` inside the repository root) and confirm **0** `__pycache__`, `.pytest_cache`, `obj_dir`, `results.xml`, `-p/`, `*.vcd`, `*.fst`, `xsim.dir`, `*.log`, `*.jou`, `*.dcp`, `*.bit`, or `*.xsa` files, hardcoded user paths, secrets, broken links, or syntax errors exist in the working tree (`L21`).

---

## Part B — Vivado Execution (`Stage 2E -> Stage 2F`)

**Linux Vivado Server:**
```bash
export FPGA_BUILD_DIR=/tmp/<project>_build
./vivado/run_server_<board>.sh all
python3 python/parse_vivado_reports.py --report-dir "$FPGA_BUILD_DIR/reports" --strict
```

**Local Windows Vivado 2026.1 (only where configured & user-approved, `L23`):**
1. Ask the user for go-ahead before launching `2E-2`/`2E-3`/`2F`.
2. Check free host RAM, run `wsl --shutdown` unless WSL must stay running, and ensure no other Vivado build is active.
3. Run the PowerShell wrapper into a short persistent path (e.g., `C:\fpga_build\<project>`, never `%TEMP%`):
   ```powershell
   powershell -ExecutionPolicy Bypass -File vivado\run_<board>_win.ps1 all
   ```

1. **Stage 2E-1 OOC Block Budget (`run_ooc_*.tcl`):** Verify DSP/BRAM/SRL packing and `WNS >= 0 ns` on compute-heavy submodules before full synthesis.
2. **Stage 2E-2 IPI Block Design & Top Synth:** Build BD dynamically querying `FREQ_HZ`, apply scoped CDC Tcl/XDC (`USED_IN implementation`, `PROCESSING_ORDER LATE`, **no blanket `set_clock_groups -asynchronous`** among active fabric domains, `L19`, `L22`) with `current_instance`-scoped queries (`L11`, `L17`), configure `PRIM_SOURCE {No_buffer}` + `CLOCK_DEDICATED_ROUTE ANY_CMT_COLUMN` for external `BUFG_GT -> MMCM` clocks (`L24`), preserve OOC IP cache (`L12`), write `checkpoints/post_synth.dcp`, and call `close_design` before `impl_1` (`L22`).
3. **Stage 2E-3 Checkpointed Implementation / P&R:** Run `opt_design -> place_design -> phys_opt_design -> route_design` saving `placed.dcp` and `post_route.dcp` (selectable `default|aggressive|congestion` profiles, optional split `place`/`finish` modes with `FPGA_GROUP_REPORT=0` RAM-saving toggle, post-opt `report_clock_interaction` early-abort gate, and incremental `timing_closure.tcl`, `L20`, `L22`). Do not force `FORCE_MAX_FANOUT` on cross-SLR BD reset nets (`L24`).
   - **STRICT EXIT GATE:** `WNS >= 0 ns`, `TNS = 0 ns`, `WHS >= 0 ns`, `THS = 0 ns`, `WPWS >= 0 ns`, `TPWS = 0 ns` (parsed **fail-closed** from `report_timing_summary`, never `get_timing_paths -pulse_width` in Vivado 2026.1, `L22`), `0` unsafe `report_clock_interaction` pairs, `0` `check_timing` unconstrained clocks/endpoints, 100% routed nets, `0` DRC errors (`SIGNOFF_PASS=True` from `parse_vivado_reports.py --strict`).
4. **Stage 2F Bitstream, Fixed XSA, Bring-Up & Integration Handoff:**
   - Emit `${DESIGN_NAME}.bit` and `write_hw_platform -fixed -include_bit -force` `.xsa`.
   - Run **Phase 1** standalone board smoke test (`.hwh` contract verification + `fsync()`'d `startup.jsonl` boundary logs, `L21`, + `VERSION` readback via XSDB `psu_init` + `psu_ps_pl_isolation_removal` or PCIe/JTAG-AXI, `L13`) before **Phase 2** external RF/PHY bench tests.
   - Maintain `sw/<block>_regs.h` / `sw/<block>_regs.py` and `INTEGRATION.md` (from [references/integration_template.md](references/integration_template.md)) covering Track A (SoC/SW) and Track B (RTL/IPI) integration; keep `.bit`, `.xsa`, `.hwh`, `.dcp`, `.rpt`, and `.zip` binaries out of Git.

### Closed-Loop Return (Part B -> Part A on Timing/Resource Failure)
If `parse_vivado_reports.py --strict` fails:
1. Return **only `$FPGA_BUILD_DIR/reports/`** (including `post_route_timing.rpt`, `post_route_util.rpt`, `post_route_slr_util.rpt`, `post_route_drc.rpt`, `post_physopt_profile.rpt`, and `post_route_worst_setup.rpt`) — no multi-GB `.dcp` files required.
2. Analyze critical paths locally, fix pipelining/fanout/Pblocks/XDC in **Part A**, re-verify **100%** in WSL2, and re-issue the Handover Pack.
