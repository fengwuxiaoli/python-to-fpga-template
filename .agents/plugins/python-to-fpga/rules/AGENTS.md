# Signal Processing (SP) & FPGA Hardware Design Rules

Projects using this plugin follow **Path 2 (Stage 0 `SPEC.md` Requirements -> Stage 1 Python Golden Reference -> Direct Synthesizable SystemVerilog RTL -> FPGA Bitstream & `INTEGRATION.md` Handoff)** split into **two strict parts** so laptops/PCs never stall or crash under unplanned Vivado runs while every algorithmic, lint, and protocol bug is caught in seconds locally.

## 0. Local Workstation Guardrail (Zero Local Vivado in Part A)
- **Never Invoke Vivado During Part A:** Do **not** run `vivado`, `xvlog`, `xelab`, or `xsim` locally during Part A modeling, linting, or co-simulation. Proprietary Vivado synthesis, Place & Route, and bitstream builds belong exclusively to **Part B** on a designated high-RAM Linux build server — or, when a project explicitly configures a local Windows/workstation Vivado runner (e.g., `vivado/run_<board>_win.ps1`), **only after explicit user approval**, checking free host RAM, and stopping the WSL2 VM (`wsl --shutdown`) unless WSL work must stay running. Never overlap two large Vivado builds.
- **Use WSL2 Open-Source Frontend for Part A:** Run all local Python golden modeling, RTL linting, and RTL/BD-wrapper co-simulation inside **WSL2 Ubuntu** (`uv`, `Verilator`, `cocotb`, `pytest`, optional `Yosys` + Slang), keeping the Git repository in a clean ASCII, non-OneDrive Windows path (e.g., `C:\repo\<project>`) and compiling all simulation/build/venv artifacts out-of-tree on the native WSL2 Linux filesystem (`~/fpga_wsl_work`).

## 1. Mandatory Pre-RTL Approval Gates (Stage 0 & Stage 1)
Whenever designing or modifying any DSP, RF, packet-processing, or FPGA hardware block:

1. **Stage 0 — Collaborative Requirements Specification (`SPEC.md`):**
   - For new blocks or projects, start from `skills/python-to-bitstream/references/spec_template.md` and collaboratively write **`SPEC.md`** with the user.
   - Resolve scope/non-goals; target part, clock frequency, reset policy, throughput/latency, and resource budgets; algorithm/modes/edge cases; fixed-point Q-formats, rounding, saturation, and numerical targets; interfaces and AXI4-Lite register map (including `0x00 VERSION`); Stage 1–2F verification criteria; and Open Questions & Assumptions.
   - **STOP before Stage 1** until `0` open questions remain and the user explicitly agrees (`Status: APPROVED`). For incremental edits inside an existing repo that already has an approved spec/ICD, confirm any requirement/contract changes before editing downstream code.

2. **Stage 1 — Python Golden Reference & Vectors (`~0.5–15 s`, WSL2 `uv`):**
   - Implement both a floating-point reference and a **bit-exact fixed-point Python Golden Reference** (`python/<block>_golden.py`) using `uv` (`numpy`, `scipy`, or pure stdlib).
   - Verify quantitative algorithm behavior (frequency response, EVM/ACLR, overflow bounds, or packet state) against agreed targets and export 2's-complement `$readmemh` `.mem` stimulus/golden vectors (`python/generate_<block>_vectors.py`) when SV testbenches or hardware playback need static `.mem` fixtures.
   - **STOP and wait for explicit user approval** of the fixed-point architecture, bit widths, and Python results before writing any HDL (SystemVerilog/Verilog).

## 2. Two-Part Stage 2 Flow (Part A Local WSL2 -> Handover -> Part B Vivado)
Only after the user approves Stage 1, execute **Part A** in order. **Never escalate to Part B (`2E`, `2F`) to debug arithmetic, FSM, or syntax bugs that belong in Part A's fast inner loops (`2B`, `2C`).**

### Part A — Local WSL2 Open-Source Frontend (`Stage 2A -> Stage 2D + Handover`)

1. **Stage 2A — Microarchitecture Planning & Dual-Compatible SV Authoring (`1–10 min`, 0 EDA wait):**
   - Translate the approved fixed-point Python model into pipelined, synthesizable SystemVerilog (`rtl/*.sv`) + pure Verilog-2001 IPI wrapper (`vivado/*_bd_wrapper.v`) with explicit AXI4-Stream/AXI4-Lite handshakes and a read-only `VERSION` ID register (`0x000`).
   - Author RTL so it is simultaneously valid in **Verilator (`>= 5.020` & `5.054`)** and **AMD Vivado** (IEEE 1800-2017 nested multi-dim array initializers, no default values on module `input` ports, reset-free SRL/DSP pipelines, `generate` loops around pipelined sub-lanes). Consult `skills/python-to-bitstream/references/lessons_learned.md` (`L1`–`L24`) and `vivado-doc-search` MCP (read-only doc search) before coding.

2. **Stage 2B — Fast WSL2 Verilator Static Lint (+ Optional Yosys+Slang Estimate) (`~2–15 s`):**
   - Run warning-fatal `verilator --lint-only -Wall --sv --timing` across all RTL files **and** Verilog-2001 `vivado/*_bd_wrapper.v` IPI wrappers.
   - Optionally run `Yosys` with the Slang frontend (`yosys -m slang`, `read_slang`) locally for pre-server LUT/FF trend sanity checks (never treat Yosys counts as final UltraScale+ `DSP48E2`/`SRLC16E`/timing numbers).
   - Fix all syntax errors, latch inferences, multi-driven nets, undriven signals, and port-width mismatches here. *(Existing `sim/run_lint.*` / `vivado/run_lint*.tcl` remain available as Vivado/XSim fallbacks.)*

3. **Stage 2C — Per-Block Unit Co-Simulation in WSL2 (`~5–45 s`/block):**
   - Verify each block in WSL2 via **`Verilator` + `cocotb` (+ optional `cocotbext-axi`) + `pytest`** directly importing `python/<block>_golden.py`, and/or self-checking SV testbenches compiled under Verilator `--binary --timing` reading Stage 1 `.mem` vectors.
   - Exercise AXI4-Lite `VERSION`/CSR read-write, bypass modes, overflow/saturation checks, randomized `tvalid` bubbles, and randomized `tready` backpressure with **`0` bit mismatches**.
   - **TB Timing & Width Parity (`L15`):** Never drive DUT inputs with bare `<=` inside `@(posedge clk)` blocks (Verilator 5.020/5.054 vs. XSim event ordering); use `<= #1ps` or `@(negedge clk)`. Match every TB signal width exactly to the DUT port width (narrower signals leave upper bits `Z` in XSim while zero-extending in Verilator).
   - **Retained Fallback:** Keep `sim/run_sim_<block>.bat` / `.sh` XSim runners intact as optional fallback for Vivado-equipped hosts, ensuring `xsimk.exe`/exit-code checks remain unbroken (`L8`).

4. **Stage 2D — Top-Level Integration, Dual-Clock BD Wrapper, Hygiene & Tcl Static Check (`~1–7 min`):**
   - Run **only after 100% of 2B and 2C pass**.
   - Verify full-chain SV integration and native `cocotb` dual-clock E2E co-simulation on `vivado/*_bd_wrapper.v` (asynchronous core vs. AXI4-Lite clocks, CSR + LUT programming, end-to-end streaming, and full bypass).
   - Run automated repo hygiene (`scripts/check_repo.py`) and validate all `vivado/*.tcl` / `bringup/*.tcl` scripts syntactically (brace/bracket balance) without invoking `vivado`.

5. **Mandatory Handover Checkpoint (`Stage 2D -> 2E`):**
   - When working without an attached Vivado server (or before requesting user go-ahead for a local Windows Part B run), **STOP cleanly once Part A is 100% green** and deliver a complete Handover Pack:
     - Single-command local verification runner (e.g., `./sim/run_wsl_verilator_suite.sh` or `./sim/run_open_source_gates.sh`) passing 100%.
     - Turnkey Part B runner (`vivado/run_server_<board>.sh` covering `all|ooc|synth|impl|bitstream|reports`, and/or `vivado/run_<board>_win.ps1` with optional split `place|finish|closure` modes).
     - Automated sign-off report parser (`python/parse_vivado_reports.py --strict`).
     - Concise `docs/SERVER_HANDOVER.md` (for remote server handoffs) documenting verified Stage 1–2D evidence, target budgets, server commands, and expected return files.

### Part B — Vivado Back-End (`Stage 2E -> Stage 2F`)

6. **Stage 2E — Tiered OOC Budgets, IPI/XDC Synthesis & Checkpointed P&R:**
   - **2E-1 Block OOC Budget:** Run `-mode out_of_context` synthesis on DSP/BRAM-heavy blocks to verify `WNS >= 0` and `DSP48E2`/`SRLC16E`/`RAMB*` packing early.
   - **2E-2 Board IPI/XDC + Top Synthesis:** Freeze RTL after 2D before building the Block Design (`zynq_ultra_ps_e` or PCIe XDMA, dynamic `FREQ_HZ` clocking, thin Verilog-2001 `*_bd_wrapper.v`, scoped CDC Tcl/XDC tagged `USED_IN {implementation}` + `PROCESSING_ORDER LATE` with **no blanket `set_clock_groups -asynchronous`** among active fabric domains, `current_instance` scoped queries instead of full-BD `-hier` scans, cached OOC IP runs, close `synth_1` design before launching `impl_1`).
   - **2E-3 Physical Implementation / P&R:** Run checkpointed `opt_design -> place_design -> phys_opt_design -> route_design` (`post_synth.dcp` / `placed.dcp` / `post_route.dcp`) with selectable `default|aggressive|congestion` profiles, optional split `place`/`finish` modes, post-opt `report_clock_interaction` early-abort gate, incremental post-route `timing_closure.tcl`, and **fail-closed `WPWS`/`TPWS` parsed from `report_timing_summary`** (never `get_timing_paths -pulse_width` in Vivado 2026.1, `L22`). Do not force `MAX_FANOUT_MODE CLOCK_REGION` / `FORCE_MAX_FANOUT` on cross-SLR BD reset nets (`L24`). Require `WNS >= 0 ns`, `TNS = 0 ns`, `WHS >= 0 ns`, `THS = 0 ns`, `WPWS >= 0 ns`, `TPWS = 0 ns`, `0` unsafe `report_clock_interaction` pairs, `0` `check_timing` unconstrained clocks/endpoints, 100% routed nets, and `0` DRC errors, enforced by `python3 python/parse_vivado_reports.py --report-dir "$FPGA_BUILD_DIR/reports" --strict`.

7. **Stage 2F — Bitstream, Fixed XSA, Bring-Up & Integration Handoff:**
   - Generate `.bit` and `write_hw_platform -fixed -include_bit -force` `.xsa` only after strict `2E-3` sign-off.
   - Run Phase 1 standalone board verification (`.hwh` contract gate + `fsync()`'d `startup.jsonl` boundary trace + JTAG/XSDB `psu_init` & isolation removal or PCIe `VERSION` readback) before Phase 2 external PHY/RF bench tests.
   - Deliver `sw/` register headers (`<block>_regs.h` / `<block>_regs.py`) and `INTEGRATION.md` (starting from `skills/python-to-bitstream/references/integration_template.md`) while keeping `.bit`, `.xsa`, `.hwh`, `.dcp`, `.rpt`, and `.zip` archives out of Git.

8. **Closed-Loop Return Contract (Part B -> Part A on Failure):**
   - If Part B fails timing or resource sign-off, the server/colleague returns **only the lightweight `reports/` directory** (`ooc_*_timing.rpt`, `post_route_timing/util/slr_util/status/drc.rpt`, `post_physopt_profile.rpt`, `post_route_worst_setup.rpt`) — no multi-GB `.dcp` files required. Analyze critical paths locally, revise RTL/XDC, re-verify Part A in WSL2, and issue an updated Handover Pack.

## 3. Repository Hygiene & Path Isolation Rules
- **Isolate All Build & Sim Trees Out-of-Tree:**
  - **Local WSL2:** Store Python `.venv`, `verilator`/`cocotb` compiled `obj_dir`s, `pytest` cache, `results.xml`, and `.fst`/`.vcd` waves in WSL2 native Linux storage (`~/fpga_wsl_work/...`), never inside `/mnt/c/...` or Windows OneDrive folders. Export `PYTHONDONTWRITEBYTECODE=1`.
  - **Vivado Builds:** Never create `.xpr`, `.runs`, `.dcp`, or `.cache` inside OneDrive, spaces, or non-ASCII folders. On **Windows**, use a short persistent out-of-tree path such as `C:\fpga_build\<project>` — avoid `%TEMP%` because Storage Sense can delete checkpoints (`L23`). On **Linux**, default to `/tmp/<project>` or `/scratch/...` (always overridable via `FPGA_BUILD_DIR`).
- **Clean Repo & LF Line-Ending Discipline:** Keep `*.sh` runners with Unix LF line endings and executable bits. Enforce an automated hygiene gate (`scripts/check_repo.py`) checking stray artifacts, hardcoded local user paths, secrets/license payloads, broken Markdown links, and JSON/Python/Tcl/shell syntax before simulation or build snapshots. Never leave `__pycache__/`, `.pytest_cache/`, `obj_dir/`, `results.xml`, `-p/`, `*.vcd`, `*.fst`, `*.log`, `*.jou`, `*.pb`, `*.wdb`, `*.dcp`, `*.bit`, `*.xsa`, `*.Xil`, or `xsim.dir/` inside the repository. Do **not** run `git commit` or `git push` unless explicitly requested by the user.
