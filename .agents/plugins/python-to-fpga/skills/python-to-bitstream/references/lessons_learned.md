# Lessons Learned Catalog (Python -> RTL -> Bitstream)

Every entry below records a real failure mode encountered during ZCU102 (`xczu9eg` @ `245.761 MHz`) and VCU118 (`xcvu9p` @ `491.52 MHz`) FPGA builds plus WSL2 Verilator/`cocotb` verification, distilled into concrete gate rules.

---

## L1 — Signed `.mem` Export & Arithmetic Shift Parity
- **Stage & Trigger:** **Stage 1** when exporting negative Q-format values to hex `.mem` files or matching fixed-point Python right-shifts to SystemVerilog `>>>`.
- **Failure Mode & Cost:** Writing `f"{val:04X}"` for negative Python ints writes `-00D6`, causing `$readmemh` parse errors or silent zeroing in XSim. Meanwhile, using Python `int(acc / (1 << F))` truncates toward zero while SV signed `>>>` shifts toward `-infinity`, causing persistent `1 LSB` mismatches on negative samples that derail Stage 2C sign-off.
- **Preventive Pattern:**
  - Always mask signed integers with the exact bit width on export: `f"{val & ((1 << WIDTH) - 1):0{WIDTH // 4}X}\n"`.
  - Match fixed-point rounding using integer arithmetic shift in both languages: Python `(acc + (1 << (F - 1))) >> F` paired with SystemVerilog `(acc + (1 <<< (F - 1))) >>> F` on an explicitly `signed` extended accumulator.
- **Verification Check:** Exercise high-amplitude alternating positive/negative inputs in Python and confirm `0` bit mismatches in XSim Stage 2C.

---

## L2 — Reset-Free Shift Chains for `SRLC16E` Inference
- **Stage & Trigger:** **Stage 2A** when coding multi-tap FIR delay lines or pipeline history shift registers (`d[0:N-1]`).
- **Failure Mode & Cost:** Adding `if (!rst_n)` inside the shift-register `always_ff` forces Vivado to synthesize discrete flip-flops and reset muxes instead of packing 16–32 stages per LUT into `SRLC16E`/`SRLC32E`, bloating LUT/FF counts and driving routing congestion.
- **Preventive Pattern:**
  - Leave data shift chains completely **reset-free** (`always_ff @(posedge clk) if (shift_en) ...`).
  - Initialize array storage for power-on / XSim determinism with declaration initialization: `logic signed [15:0] d [0:N-1] = '{default: 16'sd0};`.
  - Only apply `rst_n` to valid/control flip-flops (`v_s1..v_sK`, `out_valid`).
  - Flush `TAPS - 1` zero samples between dynamic test scenarios in Stage 2C testbenches instead of asserting `rst_n` to clear data history.
- **Verification Check:** Inspect Stage 2E-1 OOC utilization (`ooc_util.rpt`) and confirm `SRL` primitives are inferred (`SRL16E` / `SRLC32E` > 0) for delay chains >= 4 taps.

---

## L3 — DSP48E2 & BRAM Pipeline Packing
- **Stage & Trigger:** **Stage 2A / 2E-3** when targeting `>= 200 MHz` on UltraScale+ (`DSP48E2`, `RAMB36E2`).
- **Failure Mode & Cost:** Putting synchronous resets on operand/product registers or connecting combinatorial logic directly out of block RAM without `DOB_REG` forces Vivado to pull registers outside `DSP48E2` (`AREG`/`MREG`/`PREG`) and `BRAM` primitives into fabric LUTs, costing > 1.5 ns per stage and failing timing (`WNS < 0`).
- **Preventive Pattern:**
  - Register operands cleanly before the multiply (`p_s1`), register products in an unreset `always_ff` (`prod_s2`), and use a balanced registered adder tree into the final accumulator.
  - Give all BRAM reads a 2-cycle registered read pipeline so Vivado packs `OREG`/`DOB_REG` inside the block RAM, and merge duplicate read/write ports into unified TDP ports.
- **Verification Check:** Confirm Stage 2E-1 OOC reports expected `DSP48E2` / `RAMB*` counts and `WNS >= 0 ns` at `TARGET_CLK_MHZ`.

---

## L4 — AXI4-Stream Drain Under Bubbles & Combinational `tready` Loops
- **Stage & Trigger:** **Stage 2A / 2C / 2E-2** when pipelining DSP cores on `s_axis_*` / `m_axis_*`.
- **Failure Mode & Cost:**
  1. Gating internal pipeline advancement on `s_axis_tvalid` freezes the final `K` tail samples inside the pipe at the end of a burst.
  2. Wiring `assign s_axis_tready = m_axis_tready && ...` across subsystem or CDC boundaries creates long multi-block combinational `tready` paths that fail setup timing in Stage 2E-3.
- **Preventive Pattern:**
  - Advance the DSP pipeline on `pipe_en = !core_tvalid || core_tready`, propagate per-stage valid bits (`v_s1`, `v_s2`, ...), and inject zeros only into the delay-line write enable (`s_axis_tvalid && pipe_en`) — NOT `pipe_en` itself!
  - Insert a registered 2-entry `axis_skid` buffer at module/CDC boundaries to break both forward `tvalid/tdata` and backward `tready` timing paths.
- **Verification Check:** Stage 2C testbench MUST drive pseudo-random `s_axis_tvalid` gaps **and** pseudo-random `m_axis_tready` backpressure stalls simultaneously with `0` dropped or duplicated beats.

---

## L5 — LUT & Congestion Reduction via TDM Folding
- **Stage & Trigger:** **Stage 2A / 2E-3** when multi-antenna or multi-channel symmetric FIR filters consume excessive fabric LUTs (> 50%) and cause router congestion (`Route 35-54` or degraded WNS).
- **Failure Mode & Cost:** Unrolling an entire multi-antenna filter bank per channel duplicates symmetric pre-adders and adder trees, consuming tens of thousands of extra LUTs even when clock rate exceeds sample rate (`II >= 2` or `4`).
- **Preventive Pattern:**
  - Time-division multiplex (`TDM`, `II = N`) parallel low-rate streams onto shared `DSP48E2` chains backed by BRAM FWFT FIFOs, registered arbiter backpressure, and fanout-bounded local reset/config registers (cut Filter Branch LUTs by ~55% in the reference 5G O-RAN vDU).
- **Verification Check:** Compare Stage 2E-1 LUT/DSP utilization against device budget before integrating `N` copies into Block Design.

---

## L6 — Hardware Liveness `VERSION` Register at Offset `0x000`
- **Stage & Trigger:** **Stage 2A / 2F** during initial FPGA silicon bring-up over JTAG/XSDB/PYNQ.
- **Failure Mode & Cost:** Without a fixed non-zero read-only constant register, reading `0x00000000` on an uninitialized register looks indistinguishable from a stuck AXI interconnect, missing PL clock (`clk_wiz` unlocked), or locked PS-PL isolation bridge.
- **Preventive Pattern:**
  - Map a 4-byte ASCII constant `VERSION` register at byte offset `0x000` of every AXI4-Lite peripheral (e.g., `32'h46495231` = `"FIR1"`).
  - Reserve `0x004` for `CTRL` (soft bypass/enable) and `0x008` for sticky R/W1C `STATUS` (overflow/error latches).
- **Verification Check:** Verify `VERSION` readback in Stage 2C `tb_*.sv` AND as the very first hardware check in Stage 2F `jtag_bringup.tcl`.

---

## L7 — Stage 2B Static Lint Gate Including the IPI Wrapper
- **Stage & Trigger:** **Stage 2B** before launching XSim or 30-minute Vivado BD synthesis.
- **Failure Mode & Cost:** Linting only `rtl/*.sv` misses port width mismatches, missing net declarations, or typoed connections in the Verilog-2001 Block Design wrapper (`*_bd_wrapper.v`), blowing up late inside Stage 2E-2 synthesis.
- **Preventive Pattern:**
  - Always include both `rtl/*.sv` **and** `vivado/*_bd_wrapper.v` in `sim/run_lint.*` and `vivado/run_lint.tcl` (`synth_design -lint -top *_bd_wrapper`).
  - Fail fast in `< 60 s` on any latch inference, multi-driven net, or width warning.
- **Verification Check:** `sim/run_lint.bat` / `sim/run_lint.sh` exits `0` before every Stage 2C / 2E run.

---

## L8 — Windows XSim `xelab` Silent/Stale Snapshot Trap
- **Stage & Trigger:** **Stage 2C** when running XSim batch scripts (`xvlog` -> `xelab` -> `xsim`) on Windows.
- **Failure Mode & Cost:** In `.bat` scripts, `xelab` can fail or abort after writing partial snapshot files without always tripping naive downstream assumptions, causing `xsim` to re-run a **stale prior `xsimk.exe` snapshot** and falsely report yesterday's `PASS`.
- **Preventive Pattern:**
  - Delete `xsim.dir/<snap>`, `xvlog.*`, `xelab.*`, and `xsim.*` **before** running `xvlog`.
  - Check `%ERRORLEVEL%` after every tool invocation **and** explicitly verify `if not exist xsim.dir\<snap>\xsimk.exe exit /b 1` before calling `xsim`.
  - On Windows `xsim.bat`, `cmd.exe` treats unquoted `=` as an argument delimiter, so always quote plusargs (`-testplusarg "KEY=VAL"`).
  - Call `$fatal(1, ...)` on any testbench error so `xsim` returns a non-zero status.
- **Verification Check:** Temporarily inject a 1-bit mismatch in stimulus/TB once and confirm `run_sim_*.bat` exits with non-zero status.

---

## L9 — Windows `MAX_PATH`, Spaces, Non-ASCII & OneDrive Lock Trap
- **Stage & Trigger:** **Stage 2B / 2E** when the repository lives under OneDrive-synced folders, paths containing spaces (e.g., `Python Scripts`), or non-ASCII folders, or when passing unbraced file paths to Vivado Tcl (`read_verilog $file`).
- **Failure Mode & Cost:**
  1. Vivado GUI/Tcl synthesis, IP generation, and `opt_design` lock files against OneDrive sync threads or fail with cryptic C++/Tcl path errors exceeding Windows 260-char limits (`Vivado` `.runs/impl_1/...` trees run 100+ chars deep).
  2. Passing a bare scalar variable (`read_verilog $BD_WRAPPER_FILE`) instead of a single-element list (`read_verilog [list $BD_WRAPPER_FILE]`) splits the path on spaces (`File '.../Python' does not exist`).
- **Preventive Pattern:**
  - Always place `$BUILD_DIR` out-of-tree in `%TEMP%/<project>` (or `/tmp/<project>`), overridable via `FPGA_BUILD_DIR`, via a centralized `vivado/board_config.tcl`.
  - Always pass file arguments to `read_verilog` / `add_files` as proper Tcl lists (`[list $file]` / `lappend`), never bare variables or `concat` on raw strings.
  - In XSim batch runners under synced/non-ASCII workspace roots, `pushd` into `sim/` and pass **relative paths** (`..\rtl\*.sv`, `../test_vectors`) rather than expanding full non-ASCII absolute paths on command lines.
- **Verification Check:** Inspect `board_config.tcl`, run `sim/run_lint.*` from a path containing spaces, and confirm zero `.xpr` or `.runs` folders ever appear inside the Git working tree.

---

## L10 — Vivado IPI Rejects SystemVerilog Packages & 2D/Unpacked Ports
- **Stage & Trigger:** **Stage 2E-2** when calling `create_bd_cell -type module -reference <rtl_top>` in Vivado IP Integrator.
- **Failure Mode & Cost:** Vivado Block Design module references cannot parse SystemVerilog packages in port lists, `logic` unpacked arrays (`m_axis_rf[0:3]`), or 2D packed vectors directly on module-reference boundaries (`BD 41-xxx` errors).
- **Preventive Pattern:**
  - If your SV top uses unpacked arrays or SV structs/packages on ports, add a thin SV flattener bridge (`*_sv_bridge.sv`) converting all I/O to 1D vectors.
  - Wrap the top module with a pure **Verilog-2001** `*_bd_wrapper.v` carrying explicit `(* X_INTERFACE_INFO *)` and `(* X_INTERFACE_PARAMETER *)` attributes for clocks, resets, AXI4-Lite, and AXI4-Stream interfaces.
- **Verification Check:** `validate_bd_design` completes with `0` critical warnings/errors and auto-associates clock/reset domains cleanly.

---

## L11 — Dynamic PS `pl_clk0` Query & Implementation-Only Scoped CDC Constraints
- **Stage & Trigger:** **Stage 2E-2 / 2E-3** when wiring `clk_wiz` to `zynq_ultra_ps_e/pl_clk0` and constraining clock crossings + global resets.
- **Failure Mode & Cost:**
  1. Hardcoding `CONFIG.PRIM_IN_FREQ 100.0` mismatches actual ZCU102 `pl_clk0` (`99.99 MHz`), triggering Clock Wizard DRC errors.
  2. Placing CDC constraints referencing OOC IP internal clock pins inside default constraints triggers `CRITICAL WARNING` during OOC or pre-link synthesis because those OOC pins are black boxes until link.
  3. Applying blanket `set_clock_groups -asynchronous` silences `report_clock_interaction` (see `L19`), and forcing `FORCE_MAX_FANOUT` on cross-SLR BD reset nets can degrade timing (see `L24`).
- **Preventive Pattern:**
  - Read `set pl0_mhz [expr {[get_property CONFIG.FREQ_HZ [get_bd_pins ps8/pl_clk0]] / 1.0e6}]` dynamically in Tcl.
  - Keep scoped CDC constraints (`ASYNC_REG`, `set_max_delay -datapath_only`, `set_bus_skew`, `XPM_CDC`) and any **local** SLR-scoped reset fanout bounds inside a separate `impl_cdc.tcl`/`.xdc` tagged both `USED_IN {implementation}` and `PROCESSING_ORDER LATE` (see `L19`, `L22`, `L24`).
- **Verification Check:** Inspect synthesis logs (`0` missing-clock warnings) and post-opt / post-route `report_clock_interaction` + `report_cdc` + `check_timing`.

---

## L12 — OOC IP Caching & `.dcp` Checkpoint Gating
- **Stage & Trigger:** **Stage 2E-2 / 2E-3** during iterative RTL/constraint timing closure on multi-IP Block Designs.
- **Failure Mode & Cost:** Calling `reset_run` or rebuilding the entire project from scratch forces Vivado to re-synthesize heavy PS, Ethernet, JESD204C, and DMA IPs (~20–40 min) on every single RTL or XDC tweak.
- **Preventive Pattern:**
  - Keep the `.xpr` project persistent in `$BUILD_DIR` with OOC IP runs cached; only re-run `synth_1` when RTL changes, and re-run `impl_1` from `post_synth.dcp` when iterating XDC constraints.
  - Structure `build_bitstream.tcl` with explicit `-tclargs synth | impl | bitstream | all` stages saving `post_synth.dcp` and `post_route.dcp` plus utilization/timing reports at each gate.
- **Verification Check:** Refuse bitstream generation unless `post_route_timing.rpt` meets `WNS >= 0`, `TNS = 0`, `WHS >= 0`, `THS = 0`, `WPWS >= 0`, and `0` DRC errors.

---

## L13 — Fixed XSA Export, XSDB PS-PL Isolation Removal & Phase 1/2 Bring-Up
- **Stage & Trigger:** **Stage 2F** during JTAG programming and board-level AXI verification.
- **Failure Mode & Cost:**
  1. Running `write_hw_platform` without `-fixed -include_bit` creates an XSA unusable for standalone PYNQ/Vitis/XSDB flows.
  2. In XSDB JTAG bring-up on Zynq UltraScale+ MPSoC, running only `fpga -f system.bit` programs the PL while the PS remains uninitialized and the **PS-PL level-shifter isolation bridges remain locked**, causing AXI reads from Cortex-A53/JTAG to hang the bus (`DAP ACK` timeout).
  3. Debugging Ethernet/RF/JESD links simultaneously with PL logic hides which domain is broken.
- **Preventive Pattern:**
  - Always export `write_hw_platform -fixed -include_bit -force -file <name>.xsa`.
  - Extract `<name>.bit` + `psu_init.tcl` from `.xsa` in `jtag_bringup.tcl` and run the mandatory sequence: `rst -system` -> `psu_init` -> `fpga -no-revision-check` -> `psu_post_config` -> `psu_ps_pl_isolation_removal` -> `psu_ps_pl_reset_config`.
  - Split bench bring-up into **Phase 1** (standalone board: JTAG/XSDB/DMA loopback + `VERSION` check) before **Phase 2** (external cables/RF/PHY links).
- **Verification Check:** `VERSION` readback over XSDB returns the exact `0x46495231` ASCII magic ID before touching external bench hardware.


---

## L14 — Local PC Vivado OOM/Crash Risk & Strict Part A / Part B Split
- **Stage & Trigger:** **All Stages** when running large multi-SLR Vivado synthesis/P&R (`xcvu9p`, thousands of DSPs) or heavy XSim workloads on a laptop or low-RAM local PC.
- **Failure Mode & Cost:** Vivado multi-threaded P&R and GUI/XSim exhaust workstation RAM/pagefile, causing OS freezes, hard crashes, lost work, and wasted hours waiting on slow runs for bugs that could be caught locally in seconds.
- **Preventive Pattern:**
  - Split the workflow into **Part A (Local WSL2 Open-Source Frontend: `Stage 1 -> 2D`)** and **Part B (Headless Linux Vivado Server: `Stage 2E -> 2F`)**.
  - Never invoke `vivado`, `xvlog`, `xelab`, or `xsim` on the local laptop/PC; use `uv` + `Verilator` + `cocotb` + `pytest` in WSL2 (`Part A`) and stop at a clean **Handover Checkpoint** for the server (`Part B`).
- **Verification Check:** Confirm zero local `vivado`/`xsim` processes are started and the entire Part A regression passes via a single script (e.g. `./sim/run_wsl_verilator_suite.sh`).

---

## L15 — Verilator 5.x (`5.020` & `5.054`) & IEEE 1800-2017 RTL/TB Portability
- **Stage & Trigger:** **Stage 2A / 2B / 2C** when writing RTL and self-checking testbenches verified in Verilator (`5.020` and `5.054`) locally and synthesized in Vivado / cross-checked in XSim.
- **Failure Mode & Cost:**
  1. Single-level `'{default: '0}` on multi-dimensional unpacked/packed arrays, default values on module `input` ports, or leaving unused sub-module output ports unconnected/unterminated triggers Verilator `-Wall` errors or synthesis/lint mismatches.
  2. Behavioral `for` loops inside clocked logic driving packed-to-unpacked pipelines can trigger `%Error-BLKLOOPINIT` in Verilator.
  3. Driving SV testbench signals with plain nonblocking `<=` on `@(posedge clk)` under Verilator `--timing` (`INITIALDLY`) causes 1-cycle handshake skew vs. XSim (and Verilator `5.020` can mis-order certain TB events relative to `5.054` and XSim).
  4. Connecting a narrower TB signal to a wider DUT port silently zero-extends in Verilator while leaving upper bits `Z` in XSim, hiding broken testbenches across simulators.
- **Preventive Pattern:**
  - Use explicit nested IEEE 1800-2017 initializers on multi-dimensional arrays (e.g., `'{default: '{default: 16'sd0}}`), never put default values on module `input` ports, and assign unused outputs cleanly (`always_comb` zero-fill or explicit `.port ()`).
  - Move multi-lane pipelined `for` loops inside `generate` blocks (`genvar`), keeping RTL identically cycle-exact in both Verilator and Vivado.
  - Drive DUT inputs cleanly on `@(negedge clk)` or with `<= #1ps` when triggered by `@(posedge clk)` (or via clocked staging registers / `cocotb` `RisingEdge` drivers), and sample outputs on `@(posedge clk)`.
  - Match every TB signal width **exactly** to its connected DUT port width.
- **Verification Check:** `verilator --lint-only -Wall --sv --timing` exits `0` on `rtl/*.sv` + `vivado/*_bd_wrapper.v` (both `5.054` and `5.020` where available), and every Stage 2C/2D testbench passes identically in Verilator and `cocotb`.

---

## L16 — WSL2 Native-FS Build Isolation (`~/fpga_wsl_work`) & Clean Repo Hygiene
- **Stage & Trigger:** **Stage 1 / 2C / 2D** when running Python, `pytest`, Verilator, or `cocotb` in WSL2 against a Windows-hosted repo (`C:\repo\<project>` -> `/mnt/c/repo/<project>`).
- **Failure Mode & Cost:** Compiling C++/Verilator `obj_dir`s or virtual environments over `/mnt/c` suffers severe 9P filesystem overhead, triggers OneDrive sync contention if placed under OneDrive, and litters the Git workspace with `__pycache__`, `.pytest_cache`, `obj_dir`, `.vcd`, `.fst`, and `cocotb` `results.xml` files.
- **Preventive Pattern:**
  - Keep the Git repo on a clean local non-OneDrive ASCII Windows path (`C:\repo\<project>`).
  - Create `.venv`, Verilator `obj_dir` (`--Mdir`), `cocotb` `build_dir`/`test_dir` (`COCOTB_WORK_DIR`), `pytest` cache (`-o cache_dir=...`), and optional waveform dumps exclusively on native WSL2 storage (`~/fpga_wsl_work/...`).
  - Export `PYTHONDONTWRITEBYTECODE=1` and run Python with `-B`.
- **Verification Check:** Run `find . -maxdepth 4 -not -path './.git/*' \( -name __pycache__ -o -name .pytest_cache -o -name obj_dir -o -name results.xml -o -name '*.vcd' -o -name '*.fst' \)` and confirm **empty** output before server handover.

---

## L17 — Scoped `current_instance` Vivado Implementation Constraints
- **Stage & Trigger:** **Stage 2E-2 / 2E-3** when applying `impl_cdc.xdc` or Pblock/fanout/SLL constraints across large multi-SLR UltraScale+ Block Designs.
- **Failure Mode & Cost:** Multiple global `get_cells -hier -filter ...` and `get_pins -hier -filter ...` queries scan hundreds of thousands of BD hierarchy leaf objects sequentially, adding huge Tcl runtime overhead or causing memory spikes during `opt_design` / `place_design`.
- **Preventive Pattern:**
  - Dynamically locate the top core instance once, switch Tcl scope with `current_instance $core_path` (with safe fallback restoration to top `current_instance`), and query local pins/cells relative to that instance.
  - Keep `USER_CLOCK_ROOT`, explicit SLR `IS_SOFT FALSE` Pblocks, `USER_SLL_REG TRUE`, and `FORCE_MAX_FANOUT` constraints cleanly isolated in implementation-only XDC/Tcl (`USED_IN implementation`).
- **Verification Check:** Validate Tcl brace/bracket balance locally in Part A (`{`, `}`, `[`, `]`), then inspect Vivado `opt_design`/`place_design` logs on the server to confirm zero `CRITICAL WARNING` unmatched-constraint messages and fast constraint application.

---

## L18 — Standardized Server Handover Pack & Automated Report Sign-Off
- **Stage & Trigger:** **Stage 2D -> 2E Handover** and **Part B -> Part A Closed-Loop Return**.
- **Failure Mode & Cost:** Ad-hoc zip transfers or manually skimming multi-thousand-line Vivado reports misses `TNS != 0`, unrouted nets, `WPWS < 0`, latch warnings, or DRC errors—or causes colleagues to ship gigabytes of `.dcp` checkpoints back when only timing path reports are needed.
- **Preventive Pattern:**
  - Ship a turnkey `vivado/run_server_<board>.sh` (`all|ooc|synth|impl|bitstream|reports`), `docs/SERVER_HANDOVER.md`, LF line endings on `.sh` files, and `python/parse_vivado_reports.py --strict`.
  - Refuse `.bit`/`.xsa` acceptance unless `--strict` reports `SIGNOFF_PASS=True` (`WNS >= 0`, `TNS = 0`, `WHS >= 0`, `THS = 0`, `WPWS >= 0`, `0` routing errors, `0` DRC errors).
  - On timing failure, return only the lightweight `$FPGA_BUILD_DIR/reports/` folder back to Part A for offline RTL/XDC fixes and WSL2 re-verification.
- **Verification Check:** Test `parse_vivado_reports.py` locally against saved sample/baseline `reports/` directories before server handover.

---

## L19 — No Blanket `set_clock_groups -asynchronous` — Scoped CDC & Early Signoff Gates
- **Stage & Trigger:** **Stage 2E-2 / 2E-3** on any multi-clock FPGA design containing async FIFOs, Gray-coded pointers, or handshake-latched control/telemetry buses between active fabric domains.
- **Failure Mode & Cost:** A blanket `set_clock_groups -asynchronous` silences Vivado's `report_clock_interaction` and hides unguarded or over-skewed multi-bit CDC crossings until rare silicon/bench failures occur.
- **Preventive Pattern:**
  - Prefer `XPM_CDC`/`XPM_FIFO` macros or explicit scoped per-instance Tcl constraints (`ASYNC_REG TRUE`, `set_max_delay -datapath_only <min(src_T, dst_T)>`, and `set_bus_skew <src_T>` on Gray pointer buses).
  - Run `report_clock_interaction` as a hard error gate right after `opt_design` (`STEPS.OPT_DESIGN.TCL.POST`) so unsafe crossings fail in minutes, and re-verify post-route alongside `check_timing` (`no_clock == 0`, `unconstrained_internal_endpoints == 0`) and `report_cdc -details`.
- **Verification Check:** Post-opt and post-route `clock_interaction` reports show `0` `(unsafe)` pairs and `check_timing` reports `0` unconstrained endpoints.

---

## L20 — Incremental Post-Route `timing_closure.tcl` & Selectable Implementation Profiles
- **Stage & Trigger:** **Stage 2E-3** when high CLB density (`> 85%`) or small RTL changes leave `WNS` slightly negative after routing.
- **Failure Mode & Cost:** Hardcoding a single `impl_1` directive set and discarding `placed.dcp` forces full 60–90 minute re-synthesis/re-placement cycles for small negative slack (`-0.02` to `-0.15 ns`).
- **Preventive Pattern:**
  - Expose selectable `default` / `aggressive` / `congestion` (`AltSpreadLogic_high` + `AlternateCLBRouting`) implementation profiles and save `placed.dcp` in addition to `post_synth.dcp` and `post_route.dcp`.
  - Provide a standalone `timing_closure.tcl` that opens `post_route.dcp` and loops `phys_opt_design` (`AggressiveExplore`, `AggressiveFanoutOpt`, `AlternateFlowWithRetiming`) interleaved with `route_design -tns_cleanup`.
  - Offer an opt-in `FLATTEN_HIERARCHY=none` knob on core OOC synthesis runs to benchmark readability and control-enable fanout.
- **Verification Check:** `timing_closure.tcl` parses cleanly in static Tcl checks and closes timing or updates reports/checkpoints without rebuilding upstream synthesis.

---

## L21 — Automated Repo Hygiene Gate & Forensically Traceable Bring-Up Guardrails
- **Stage & Trigger:** **All Stages** (`Stage 0` pre-sim/pre-build) and **Stage 2F** hardware bring-up.
- **Failure Mode & Cost:** Manual hygiene checks miss stray `.Xil`/`xsim.dir`/`__pycache__` dirs, hardcoded local user paths (`C:\Users\...`, `/home/...`), secrets/FlexLM keys, broken Markdown links, or mismatched bitstreams vs. software CSR maps; transient console logs vanish when an unclocked AXI transaction hangs the PS.
- **Preventive Pattern:**
  - Gate WSL2 suites, regression runners, and Vivado build wrappers with a fast stdlib-only `scripts/check_repo.py` checking stray artifacts, local paths, secrets, Markdown links, JSON/Python/Tcl/shell syntax, and RTL manifest sync.
  - Validate the `.hwh` XML memory map and IRQ wiring **before** downloading an overlay or touching MMIO (with an explicit opt-in legacy flag for older bitstreams).
  - Write `fsync()`'d JSONL `before` / `after` / `failed` records (`startup.jsonl`) around every hardware boundary so a hung AXI read leaves a durable `before` record.
- **Verification Check:** `scripts/check_repo.py` exits `0` cleanly, and off-hardware `pytest` guardrails verify both valid/invalid `.hwh` rejection and `startup.jsonl` persistence on simulated exceptions.

---

## L22 — Vivado 2026.1 Sign-Off, XDC Ordering & Split Checkpoint Pitfalls
- **Stage & Trigger:** **Stage 2E-2 / 2E-3** when running Vivado 2026.1 batch builds, timing sign-off Tcl, and multi-hour non-project P&R flows.
- **Failure Mode & Cost:**
  1. `get_timing_paths -pulse_width` is rejected in Vivado 2026.1 (`Common 17-170`), aborting sign-off scripts before metrics print; a fail-open parser that treats empty `WPWS`/`TPWS` strings as passing silently ships bad clocks.
  2. Implementation CDC Tcl/XDC without explicit `PROCESSING_ORDER LATE` (or external input clock definitions without `EARLY`) can evaluate before generated IP clocks exist, silently skipping constraints.
  3. Leaving `synth_1` open when launching `impl_1` in the same session holds memory and can interfere with clean checkpoint handoffs.
  4. Monolithic `opt -> place -> phys_opt -> route -> signoff` runs waste full re-placement time and peak RAM when iterating post-place diagnostics or post-route directives.
- **Preventive Pattern:**
  - Parse `WPWS` and `TPWS` directly from `report_timing_summary` and **fail closed** if either value is missing/unparsed or negative.
  - Explicitly set `set_property PROCESSING_ORDER LATE` on implementation CDC Tcl/XDC (and `EARLY` on external primary clock definitions where needed).
  - Call `close_design` after saving `post_synth.dcp` and synth reports before launching `impl_1`.
  - Support split non-project checkpoint modes (`place` = `opt` + `place`; `finish` = `physopt` + `route` + `signoff`) plus an opt-out switch (e.g., `FPGA_GROUP_REPORT=0`) to skip heavy `report_failing_groups` diagnostics when host RAM is tight.
- **Verification Check:** Confirm sign-off fails if `WPWS`/`TPWS` are absent from a synthetic report, and confirm `PROCESSING_ORDER` is set cleanly on all CDC/clock constraint files.

---

## L23 — Persistent Windows Build Directories & Dual-Environment Part B Guardrails
- **Stage & Trigger:** **Stage 2E / 2F** when running Vivado 2026.1 Part B locally on Windows alongside a WSL2 Part A workflow.
- **Failure Mode & Cost:**
  1. Storing persistent `.dcp` checkpoints and build trees in Windows `%TEMP%` risks silent deletion by Windows Storage Sense between `place`, `finish`, and `bitstream` runs.
  2. Sharing 32 GB host RAM between a live WSL2 VM (up to its `.wslconfig` `memory=` limit) and an `xcvu9p`/`xczu9eg` Vivado P&R run — or overlapping two board builds — triggers thrashing or OOM crashes.
- **Preventive Pattern:**
  - On Windows, default `FPGA_BUILD_DIR` to a short persistent out-of-tree path outside the repo, OneDrive, and `%TEMP%` (e.g., `C:\fpga_build\<project>`). Keep `/tmp/<project>` or `/scratch/...` on Linux servers.
  - Require explicit user go-ahead before every local Part B (`2E-2`/`2E-3`/`2F`) run. Check free host RAM, warn when another Vivado process or WSL2 VM is active, and run `wsl --shutdown` before heavy P&R unless WSL work must stay running.
- **Verification Check:** Runner refuses build paths inside the repo or OneDrive, prints RAM/WSL/Vivado warnings pre-flight, and defaults away from `%TEMP%` on Windows.

---

## L24 — Cross-SLR Reset Fanout & External `BUFG_GT -> MMCM` Clocking
- **Stage & Trigger:** **Stage 2E-2 / 2E-3** on multi-SLR UltraScale+ (`xcvu9p`) high-frequency designs (`~400–500 MHz`) or boards feeding an MMCM/`clk_wiz` from an external RF reference clock via `BUFG_GT`.
- **Failure Mode & Cost:**
  1. Applying `MAX_FANOUT_MODE CLOCK_REGION` / `FORCE_MAX_FANOUT` to a top-level BD cross-SLR reset net forces replication into suboptimal SLRs (observed `-0.482 ns` setup regressions on VCU118 when SLR2 replicas were driven from SLR1).
  2. Unpinned clock roots or unconstrained programming delays on `~500 MHz` multi-SLR clocks amplify hold/setup clock skew across SLR boundaries.
  3. Driving `clk_wiz` directly from `BUFG_GT/BUFG_GT_O` with the default buffered input source causes clock-buffer DRC errors.
- **Preventive Pattern:**
  - Do **not** apply `MAX_FANOUT_MODE CLOCK_REGION` or `FORCE_MAX_FANOUT` to top-level BD cross-SLR reset nets; register local resets per SLR and apply fanout bounds **only** to those local reset nets.
  - On multi-SLR high-speed clocks, evaluate pinning `USER_CLOCK_ROOT` and bounding `USER_MAX_PROG_DELAY` alongside explicit SLR Pblocks.
  - When feeding `clk_wiz`/MMCM from `BUFG_GT`, set `CONFIG.PRIM_SOURCE {No_buffer}` on the Clock Wizard IP and apply `CLOCK_DEDICATED_ROUTE ANY_CMT_COLUMN` inside an implementation-only XDC (`USED_IN {implementation}`).
- **Verification Check:** Inspect `report_utilization -slr`, clock skew histograms, and DRC/clocking warnings post-place and post-route (`0` clock-routing errors).
