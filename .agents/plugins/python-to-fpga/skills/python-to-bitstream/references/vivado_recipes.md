# Vivado, IPI, XDC & XSDB Reference Recipes

Copy-pasteable patterns verified on AMD Vivado 2026.1 + Zynq UltraScale+ (`xczu9eg`).

---

## 1. Out-of-Tree Build Path Setup (`board_config.tcl`)
Keep Vivado projects out of OneDrive, spaces, and non-ASCII folders. On **Windows**, prefer a short persistent directory like `C:/fpga_build/...` (avoid `%TEMP%`, which Storage Sense can wipe between checkpointed runs, `L23`); on **Linux**, default to `/tmp/...` (always overridable via `FPGA_BUILD_DIR`):

```tcl
set PART           [expr {[info exists ::env(FPGA_PART)]       && $::env(FPGA_PART)       ne "" ? $::env(FPGA_PART)       : "xczu9eg-ffvb1156-2-e"}]
set BOARD_PART     [expr {[info exists ::env(FPGA_BOARD_PART)] && $::env(FPGA_BOARD_PART) ne "" ? $::env(FPGA_BOARD_PART) : "xilinx.com:zcu102:part0:3.4"}]
set TARGET_CLK_MHZ [expr {[info exists ::env(FPGA_CLK_MHZ)]    && $::env(FPGA_CLK_MHZ)    ne "" ? $::env(FPGA_CLK_MHZ)    : "245.761"}]

if {[info exists ::env(FPGA_BUILD_DIR)] && $::env(FPGA_BUILD_DIR) ne ""} {
  set BUILD_DIR [file normalize $::env(FPGA_BUILD_DIR)]
} elseif {$::tcl_platform(platform) eq "windows"} {
  set BUILD_DIR [file normalize "C:/fpga_build/fpga_build"]
} else {
  set BUILD_DIR [file normalize "/tmp/fpga_build"]
}
```

---

## 2. Verilog-2001 IPI Wrapper Interface Attributes
Vivado IPI (`create_bd_cell -type module`) requires Verilog-2001 compatible ports and explicit interface attributes for automatic bus inference:

```verilog
module my_block_bd_wrapper #(
  parameter integer DATA_WIDTH = 16
)(
  (* X_INTERFACE_INFO = "xilinx.com:signal:clock:1.0 clk CLK" *)
  (* X_INTERFACE_PARAMETER = "ASSOCIATED_BUSIF s_axil:s_axis:m_axis, ASSOCIATED_RESET rst_n" *)
  input  wire clk,

  (* X_INTERFACE_INFO = "xilinx.com:signal:reset:1.0 rst_n RST" *)
  (* X_INTERFACE_PARAMETER = "POLARITY ACTIVE_LOW" *)
  input  wire rst_n,

  (* X_INTERFACE_INFO = "xilinx.com:interface:aximm:1.0 s_axil AWADDR" *)
  (* X_INTERFACE_PARAMETER = "PROTOCOL AXI4LITE, DATA_WIDTH 32, ADDR_WIDTH 8" *)
  input  wire [7:0]  s_axil_awaddr,
  (* X_INTERFACE_INFO = "xilinx.com:interface:aximm:1.0 s_axil AWVALID" *)
  input  wire        s_axil_awvalid,
  (* X_INTERFACE_INFO = "xilinx.com:interface:aximm:1.0 s_axil AWREADY" *)
  output wire        s_axil_awready,
  // ... remaining AXI4-Lite channels ...

  (* X_INTERFACE_INFO = "xilinx.com:interface:axis:1.0 s_axis TDATA" *)
  input  wire [DATA_WIDTH-1:0] s_axis_tdata,
  (* X_INTERFACE_INFO = "xilinx.com:interface:axis:1.0 s_axis TVALID" *)
  input  wire                  s_axis_tvalid,
  (* X_INTERFACE_INFO = "xilinx.com:interface:axis:1.0 s_axis TREADY" *)
  output wire                  s_axis_tready,
  (* X_INTERFACE_INFO = "xilinx.com:interface:axis:1.0 s_axis TLAST" *)
  input  wire                  s_axis_tlast
);
```

---

## 3. Dynamic `ps8/pl_clk0` Query & Clock Wizard Wiring
Avoid hardcoding `100.0` MHz when ZCU102/custom PS presets run `99.99 MHz`:

```tcl
set pl0_mhz [expr {[get_property CONFIG.FREQ_HZ [get_bd_pins ps8/pl_clk0]] / 1.0e6}]
set clk_wiz [create_bd_cell -type ip -vlnv xilinx.com:ip:clk_wiz:6.0 clk_wiz_core]
set_property -dict [list \
  CONFIG.PRIM_IN_FREQ $pl0_mhz \
  CONFIG.CLKOUT1_REQUESTED_OUT_FREQ $TARGET_CLK_MHZ \
  CONFIG.USE_LOCKED {true} \
  CONFIG.USE_RESET {true} \
  CONFIG.RESET_TYPE {ACTIVE_LOW} \
] $clk_wiz
```

---

## 4. Implementation-Only Scoped CDC & Local Reset Constraints
Load CDC constraints ONLY in implementation with explicit `PROCESSING_ORDER LATE` (`L11`, `L19`, `L22`). **Avoid blanket `set_clock_groups -asynchronous`** among active fabric domains; use `XPM_CDC`/`XPM_FIFO` or scoped `set_max_delay -datapath_only` + `set_bus_skew`. Do **not** apply `FORCE_MAX_FANOUT` to cross-SLR BD reset nets (`L24`) — apply fanout bounds only to local SLR-scoped reset registers:

```tcl
# In create_bd.tcl:
add_files -fileset constrs_1 -norecurse [list "$script_dir/constraints.xdc" "$script_dir/impl_cdc.tcl"]
set_property USED_IN {implementation} [get_files *impl_cdc.tcl]
set_property PROCESSING_ORDER LATE [get_files *impl_cdc.tcl]
```

```tcl
# Inside impl_cdc.tcl (scoped per async FIFO / synchronizer instance):
set src_clk [get_clocks -quiet -of_objects [get_pins -quiet -hier *src_clk_pin*]]
set dst_clk [get_clocks -quiet -of_objects [get_pins -quiet -hier *dst_clk_pin*]]
if {[llength $src_clk] > 0 && [llength $dst_clk] > 0} {
  set src_t [get_property PERIOD [lindex $src_clk 0]]
  set dst_t [get_property PERIOD [lindex $dst_clk 0]]
  set min_t [expr {min($src_t, $dst_t)}]
  # Gray-coded pointer bus crossing example:
  set ptr_src [get_cells -quiet -hier -filter {NAME =~ *u_async_fifo/wr_gray_q_reg*}]
  set ptr_dst [get_cells -quiet -hier -filter {NAME =~ *u_async_fifo/wr_gray_s1_reg*}]
  if {[llength $ptr_src] > 0 && [llength $ptr_dst] > 0} {
    set_property ASYNC_REG TRUE [get_cells -quiet -hier -filter {NAME =~ *u_async_fifo/wr_gray_s?_reg*}]
    set_max_delay -datapath_only -from $ptr_src -to $ptr_dst $min_t
    set_bus_skew -from $ptr_src -to $ptr_dst $src_t
  }
}
# Apply MAX_FANOUT_MODE CLOCK_REGION / FORCE_MAX_FANOUT ONLY on local SLR-scoped reset nets (not cross-SLR BD resets).
```

---

## 5. Tiered Checkpoint Build, Fail-Closed Sign-Off & Fixed XSA Export
Close `synth_1` before launching `impl_1`, save `placed.dcp` alongside `post_synth.dcp`/`post_route.dcp`, and parse `WPWS`/`TPWS` **fail-closed** from `report_timing_summary` (Vivado 2026.1 rejects `get_timing_paths -pulse_width` with `Common 17-170`, `L22`):

```tcl
if {$step eq "synth" || $step eq "all"} {
  reset_run synth_1
  launch_runs synth_1 -jobs $jobs
  wait_on_run synth_1
  open_run synth_1
  write_checkpoint      -force "$dcp_dir/post_synth.dcp"
  report_utilization    -file  "$rpt_dir/post_synth_util.rpt"
  report_timing_summary -file  "$rpt_dir/post_synth_timing.rpt"
  close_design
}

if {$step eq "impl" || $step eq "bitstream" || $step eq "all"} {
  reset_run impl_1
  launch_runs impl_1 -jobs $jobs
  wait_on_run impl_1
  open_run impl_1
  write_checkpoint         -force "$dcp_dir/post_route.dcp"
  report_utilization       -file  "$rpt_dir/post_route_util.rpt"
  report_timing_summary    -file  "$rpt_dir/post_route_timing.rpt"
  report_clock_interaction -file  "$rpt_dir/post_route_clock_interaction.rpt"
  report_cdc -details      -file  "$rpt_dir/post_route_cdc.rpt"
  # Parse WPWS/TPWS from post_route_timing.rpt (never get_timing_paths -pulse_width in 2026.1);
  # fail closed if WPWS/TPWS are missing or negative.
}

if {$step eq "bitstream" || $step eq "all"} {
  open_run impl_1
  write_bitstream -force "$build_dir/${DESIGN_NAME}.bit"
  write_hw_platform -fixed -include_bit -force -file "$build_dir/${DESIGN_NAME}.xsa"
}
```

---

## 6. XSDB Zynq MPSoC PS-PL Release Sequence (Phase 1 Bring-Up)
Running `fpga -f` alone leaves PS-PL isolation locked. Extract `.bit` + `psu_init.tcl` from `.xsa`, then execute:

```tcl
connect
targets -set -filter {name =~ "*PSU*"}
rst -system
after 500
source psu_init.tcl
psu_init
after 500
fpga -no-revision-check -f design.bit
after 500
catch {psu_post_config}
after 500
psu_ps_pl_isolation_removal
after 500
psu_ps_pl_reset_config
after 500
targets -set -filter {name =~ "*Cortex-A53 #0*"}
rst -processor
# Verify AXI4-Lite liveness right away:
puts [mrd -value 0xA0000000 1]
```


---

## 7. Scoped `current_instance` Impl CDC Tcl Constraints (`impl_cdc.tcl`)
Avoid repeated global `-hier` scans across large Block Designs by scoping Tcl queries to the RTL top instance (`L17`):

```tcl
set orig_inst [current_instance -quiet .]
set chain_cells [get_cells -quiet -hier -filter {ORIG_REF_NAME == my_chain_top || REF_NAME == my_chain_top}]
if {[llength $chain_cells] > 0} {
  set chain_path [get_property NAME [lindex $chain_cells 0]]
  current_instance $chain_path
  set local_rst_pins [get_pins -quiet -of_objects [get_cells -quiet -hier -filter {NAME =~ *rst*}] -filter {NAME =~ *CLR || NAME =~ *PRE}]
  # Apply targeted constraints within $chain_path (e.g. set_false_path / FORCE_MAX_FANOUT)
  if {[llength $local_rst_pins] > 0} {
    set_false_path -to $local_rst_pins
  }
  current_instance $orig_inst
}
```

---

## 8. Headless Server Runner & Automated `--strict` Report Sign-Off
Package Part B execution as a single headless runner (`vivado/run_server_<board>.sh`) paired with `python/parse_vivado_reports.py --strict` (`L18`):

```bash
#!/usr/bin/env bash
set -euo pipefail
STEP="${1:-all}"
export FPGA_BUILD_DIR="${FPGA_BUILD_DIR:-/tmp/fpga_server_build}"
mkdir -p "$FPGA_BUILD_DIR/reports" "$FPGA_BUILD_DIR/checkpoints"

case "$STEP" in
  ooc)       vivado -mode batch -nojournal -nolog -source vivado/run_ooc.tcl ;;
  synth|impl|bitstream|all)
             vivado -mode batch -nojournal -nolog -source vivado/build_bitstream.tcl -tclargs "$STEP" ;;
  reports)   ;;
  *)         echo "Usage: $0 {all|ooc|synth|impl|bitstream|reports}"; exit 2 ;;
esac

python3 python/parse_vivado_reports.py --report-dir "$FPGA_BUILD_DIR/reports" --strict
```

---

## 9. Hard CDC/Timing Gates & Incremental Post-Route `timing_closure.tcl`
Fail fast on unsafe crossings right after `opt_design`, enforce zero unconstrained clocks/endpoints post-route (`L19`), and iterate `phys_opt_design` + `route_design -tns_cleanup` without re-running synthesis (`L20`):

```tcl
# Post-opt early-abort gate (hook via STEPS.OPT_DESIGN.TCL.POST)
set ci_txt [report_clock_interaction -return_string]
if {[regexp {\(unsafe\)} $ci_txt]} {
  error "CDC GATE FAILED: unsafe clock interaction pair detected after opt_design!"
}

# Post-route unconstrained check
set ct_txt [check_timing -return_string -override_defaults {no_clock unconstrained_internal_endpoints}]
# Parse and assert no_clock == 0 and unconstrained_internal_endpoints == 0

# Incremental post-route closure loop (timing_closure.tcl on post_route.dcp)
open_checkpoint "$dcp_dir/post_route.dcp"
foreach dir {AggressiveExplore AggressiveFanoutOpt AlternateFlowWithRetiming} {
  phys_opt_design -directive $dir
  route_design -tns_cleanup
  set wns [get_property SLACK [get_timing_paths -max_paths 1 -nworst 1 -setup]]
  puts "INFO: After $dir + tns_cleanup: WNS=$wns ns"
  if {$wns >= 0.0} { break }
}
write_checkpoint -force "$dcp_dir/post_route.dcp"
```
