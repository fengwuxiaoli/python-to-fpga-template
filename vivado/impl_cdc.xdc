# ==============================================================================
# Implementation-Only Scoped CDC & Reset Constraints (Lessons L11, L19, L22, L24)
# Tagged `USED_IN {implementation}` and `PROCESSING_ORDER LATE` in
# `vivado/create_bd.tcl` so OOC synthesis never emits missing-clock warnings
# and constraints evaluate after generated IP clocks exist.
# ==============================================================================

# All active fabric logic in `canary_fir_bd` (fir_core, axi_dma, smartconnects,
# and PS AXI interfaces) runs synchronously on `clk_wiz_core/clk_out1`.
# Do NOT add blanket `set_clock_groups -asynchronous` among active fabric domains
# (it hides unsafe CDC crossings from `report_clock_interaction`; see L19).

# Async reset inputs sourced from PS `pl_resetn0` into Clock Wizard / proc_sys_reset
set_false_path -quiet -to [get_pins -quiet -hier *clk_wiz_core*resetn*]
set_false_path -quiet -to [get_pins -quiet -hier *rst_core*ext_reset_in*]

# ------------------------------------------------------------------------------
# Multi-Clock Extension Template (L19):
# When adding a second active fabric clock domain with an async FIFO or
# synchronizer, prefer XPM_CDC/XPM_FIFO or scoped constraints like:
#
#   set_property ASYNC_REG TRUE [get_cells -quiet -hier -filter {NAME =~ *u_cdc_sync*}]
#   set_max_delay -datapath_only -from [get_cells <src_reg>] -to [get_cells <dst_reg>] <min_period_ns>
#   set_bus_skew -from [get_cells <gray_src_reg>] -to [get_cells <gray_dst_reg>] <src_period_ns>
#
# Do NOT apply MAX_FANOUT_MODE CLOCK_REGION / FORCE_MAX_FANOUT to cross-SLR BD
# reset nets (L24). Bound fanout only on local SLR-scoped reset registers.
# ------------------------------------------------------------------------------
