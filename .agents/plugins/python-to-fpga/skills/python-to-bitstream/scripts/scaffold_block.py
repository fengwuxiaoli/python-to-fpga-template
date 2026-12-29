#!/usr/bin/env python3
"""Scaffold a new DSP block across Stage 1 (Python) -> Stage 2A (SV) -> Stage 2C (WSL2 cocotb/Verilator + XSim fallback).

Run only after Stage 0 (`SPEC.md`) is agreed and approved.

Creates:
  python/<block>_golden.py
  python/generate_<block>_vectors.py
  rtl/<block>.sv
  sim/cocotb/test_<block>_cocotb.py
  tb/tb_<block>.sv
  sim/run_sim_<block>.bat
  sim/run_sim_<block>.sh

Uses Python standard library only. Never overwrites existing files unless --force is passed.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path


GOLDEN_TEMPLATE = '''"""Stage 1 Python Golden Reference for `{block}`.

Implements agreed requirements in `SPEC.md` (Stage 0).
"""

from __future__ import annotations


def model_float(samples: list[int]) -> list[float]:
    """Floating-point behavioral model (implement algorithm here)."""
    return [float(s) / 32768.0 for s in samples]


def model_fixed(samples: list[int]) -> list[int]:
    """Bit-exact Q1.15 fixed-point reference matching `rtl/{block}.sv`."""
    outputs: list[int] = []
    for s in samples:
        val = max(-32768, min(32767, int(s)))
        outputs.append(val)
    return outputs


def main() -> int:
    stim = [0, 8192, -8192, 16384, -16384, 32767, -32768]
    flt = model_float(stim)
    fix = model_fixed(stim)
    max_err = max(abs(f - (x / 32768.0)) for f, x in zip(flt, fix))
    print(f"[{block}] Stage 1 golden PASS: samples={{len(stim)}}, max_err={{max_err:.3e}}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''


VECTORS_TEMPLATE = '''"""Generate $readmemh stimulus and expected vectors for `{block}`."""

from __future__ import annotations

import math
from pathlib import Path

from {block}_golden import model_fixed


def write_hex16(path: Path, values: list[int]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\\n") as f:
        for v in values:
            f.write(f"{{v & 0xFFFF:04X}}\\n")


def main() -> int:
    repo = Path(__file__).resolve().parent.parent
    vec_dir = repo / "test_vectors"
    n = 128
    stim = [int(round(16384.0 * math.sin(2.0 * math.pi * 5.0 * i / n))) for i in range(n)]
    exp = model_fixed(stim)

    stim_path = vec_dir / "{block}_stim.mem"
    exp_path = vec_dir / "{block}_exp.mem"
    write_hex16(stim_path, stim)
    write_hex16(exp_path, exp)
    print(f"[{block}] Generated {{n}} vectors -> {{stim_path}} & {{exp_path}}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''


RTL_TEMPLATE = '''// ==============================================================================
// Stage 2A Synthesizable SystemVerilog Starter for `{block}`
// Implements agreed requirements in SPEC.md (Stage 0) and python/{block}_golden.py (Stage 1).
// Remember Lessons Learned:
//   - Keep data pipelines/SRL chains reset-free (`= '{{default: '0}}`).
//   - Put `rst_n` only on valid/control registers and AXI4-Lite registers.
//   - Provide read-only VERSION register at offset 0x00 for Phase 1 JTAG checks.
//   - Keep Verilator >= 5.020 and AMD Vivado synthesis 100% dual-compatible.
// ==============================================================================
`timescale 1ns / 1ps

module {block} #(
  parameter logic [31:0] VERSION_ID = 32'h{magic_hex} // "{magic}"
)(
  input  logic        clk,
  input  logic        rst_n,

  // Minimal AXI4-Lite Control Interface (VERSION @ 0x00, CTRL @ 0x04)
  input  logic [7:0]  s_axil_awaddr,
  input  logic        s_axil_awvalid,
  output logic        s_axil_awready,
  input  logic [31:0] s_axil_wdata,
  input  logic [3:0]  s_axil_wstrb,
  input  logic        s_axil_wvalid,
  output logic        s_axil_wready,
  output logic [1:0]  s_axil_bresp,
  output logic        s_axil_bvalid,
  input  logic        s_axil_bready,

  input  logic [7:0]  s_axil_araddr,
  input  logic        s_axil_arvalid,
  output logic        s_axil_arready,
  output logic [31:0] s_axil_rdata,
  output logic [1:0]  s_axil_rresp,
  output logic        s_axil_rvalid,
  input  logic        s_axil_rready,

  // AXI4-Stream 16-bit Sample Data Interface
  input  logic signed [15:0] s_axis_tdata,
  input  logic               s_axis_tvalid,
  output logic               s_axis_tready,
  input  logic               s_axis_tlast,

  output logic signed [15:0] m_axis_tdata,
  output logic               m_axis_tvalid,
  input  logic               m_axis_tready,
  output logic               m_axis_tlast
);

  // AXI4-Lite single-beat write/read FSM
  logic        aw_seen, w_seen;
  logic [7:0]  aw_addr_q;
  logic [31:0] w_data_q;
  logic [3:0]  w_strb_q;
  logic [31:0] ctrl_reg_q;
  logic        ctrl_bypass_w;

  assign s_axil_awready = !aw_seen && !s_axil_bvalid;
  assign s_axil_wready  = !w_seen  && !s_axil_bvalid;
  assign s_axil_bresp   = 2'b00;
  assign s_axil_arready = !s_axil_rvalid;
  assign s_axil_rresp   = 2'b00;
  assign ctrl_bypass_w  = ctrl_reg_q[0];

  always_ff @(posedge clk) begin
    if (!rst_n) begin
      aw_seen       <= 1'b0;
      w_seen        <= 1'b0;
      aw_addr_q     <= 8'd0;
      w_data_q      <= 32'd0;
      w_strb_q      <= 4'd0;
      s_axil_bvalid <= 1'b0;
      s_axil_rvalid <= 1'b0;
      s_axil_rdata  <= 32'd0;
      ctrl_reg_q    <= 32'd0;
    end else begin
      if (s_axil_awvalid && s_axil_awready) begin
        aw_seen   <= 1'b1;
        aw_addr_q <= s_axil_awaddr;
      end
      if (s_axil_wvalid && s_axil_wready) begin
        w_seen   <= 1'b1;
        w_data_q <= s_axil_wdata;
        w_strb_q <= s_axil_wstrb;
      end
      if ((aw_seen || (s_axil_awvalid && s_axil_awready)) &&
          (w_seen  || (s_axil_wvalid  && s_axil_wready))  && !s_axil_bvalid) begin
        automatic logic [7:0]  wr_addr = aw_seen ? aw_addr_q : s_axil_awaddr;
        automatic logic [31:0] wr_data = w_seen  ? w_data_q  : s_axil_wdata;
        automatic logic [3:0]  wr_strb = w_seen  ? w_strb_q  : s_axil_wstrb;
        if (wr_addr == 8'h04) begin
          if (wr_strb[0]) ctrl_reg_q[7:0]   <= wr_data[7:0];
          if (wr_strb[1]) ctrl_reg_q[15:8]  <= wr_data[15:8];
          if (wr_strb[2]) ctrl_reg_q[23:16] <= wr_data[23:16];
          if (wr_strb[3]) ctrl_reg_q[31:24] <= wr_data[31:24];
        end
        aw_seen       <= 1'b0;
        w_seen        <= 1'b0;
        s_axil_bvalid <= 1'b1;
      end else if (s_axil_bvalid && s_axil_bready) begin
        s_axil_bvalid <= 1'b0;
      end

      if (s_axil_arvalid && s_axil_arready) begin
        s_axil_rvalid <= 1'b1;
        case (s_axil_araddr)
          8'h00:   s_axil_rdata <= VERSION_ID;
          8'h04:   s_axil_rdata <= ctrl_reg_q;
          default: s_axil_rdata <= 32'd0;
        endcase
      end else if (s_axil_rvalid && s_axil_rready) begin
        s_axil_rvalid <= 1'b0;
      end
    end
  end

  // Sample pipeline (valid/last reset by rst_n; data register reset-free)
  logic pipe_en;
  logic signed [15:0] proc_data_w;
  logic signed [15:0] data_q = 16'sd0;

  assign pipe_en       = !m_axis_tvalid || m_axis_tready;
  assign s_axis_tready = pipe_en;
  assign proc_data_w   = s_axis_tdata; // Replace with approved fixed-point arithmetic

  always_ff @(posedge clk) begin
    if (!rst_n) begin
      m_axis_tvalid <= 1'b0;
      m_axis_tlast  <= 1'b0;
    end else if (pipe_en) begin
      m_axis_tvalid <= s_axis_tvalid;
      m_axis_tlast  <= s_axis_tlast;
    end
  end

  always_ff @(posedge clk) begin
    if (pipe_en && s_axis_tvalid) begin
      data_q <= ctrl_bypass_w ? s_axis_tdata : proc_data_w;
    end
  end

  assign m_axis_tdata = data_q;

endmodule
'''


COCOTB_TEMPLATE = '''"""Stage 2C WSL2 cocotb + Verilator unit co-simulation for `{block}`."""

from __future__ import annotations

import math
import os
import random
import sys
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.runner import get_runner
from cocotb.triggers import RisingEdge

REPO_ROOT = Path(__file__).resolve().parents[2]
THIS_DIR = Path(__file__).resolve().parent
PY_DIR = REPO_ROOT / "python"
if str(PY_DIR) not in sys.path:
    sys.path.insert(0, str(PY_DIR))

from {block}_golden import model_fixed  # noqa: E402

WORK_BASE = Path(
    os.environ.get("COCOTB_WORK_DIR", Path.home() / "fpga_wsl_work" / "sim_cocotb")
)


def _to_s16(val: int) -> int:
    val &= 0xFFFF
    return val - 0x10000 if (val & 0x8000) else val


async def axil_write(dut, addr: int, data: int) -> None:
    dut.s_axil_awaddr.value = addr
    dut.s_axil_awvalid.value = 1
    dut.s_axil_wdata.value = data & 0xFFFFFFFF
    dut.s_axil_wstrb.value = 0xF
    dut.s_axil_wvalid.value = 1
    dut.s_axil_bready.value = 1
    while True:
        await RisingEdge(dut.clk)
        if int(dut.s_axil_awready.value) and int(dut.s_axil_wready.value):
            break
    dut.s_axil_awvalid.value = 0
    dut.s_axil_wvalid.value = 0
    while True:
        await RisingEdge(dut.clk)
        if int(dut.s_axil_bvalid.value):
            assert int(dut.s_axil_bresp.value) == 0
            break
    dut.s_axil_bready.value = 0


async def axil_read(dut, addr: int) -> int:
    dut.s_axil_araddr.value = addr
    dut.s_axil_arvalid.value = 1
    dut.s_axil_rready.value = 1
    while True:
        await RisingEdge(dut.clk)
        if int(dut.s_axil_arready.value):
            break
    dut.s_axil_arvalid.value = 0
    while True:
        await RisingEdge(dut.clk)
        if int(dut.s_axil_rvalid.value):
            assert int(dut.s_axil_rresp.value) == 0
            val = int(dut.s_axil_rdata.value)
            break
    dut.s_axil_rready.value = 0
    return val


async def stream_and_check(
    dut, stim: list[int], expected: list[int], label: str, seed: int = 42
) -> None:
    rng = random.Random(seed)
    tx_idx = 0
    rx_idx = 0
    n = len(stim)
    tvalid = 0
    tdata = 0
    tlast = 0

    for _ in range(n * 8 + 64):
        if tvalid == 0 and tx_idx < n and (rng.randint(0, 3) != 0):
            tvalid = 1
            tdata = stim[tx_idx] & 0xFFFF
            tlast = 1 if tx_idx == (n - 1) else 0

        dut.s_axis_tvalid.value = tvalid
        dut.s_axis_tdata.value = tdata
        dut.s_axis_tlast.value = tlast
        mready = 1 if (rng.randint(0, 3) != 0) else 0
        dut.m_axis_tready.value = mready

        await RisingEdge(dut.clk)

        if tvalid and int(dut.s_axis_tready.value):
            tx_idx += 1
            tvalid = 0
            tlast = 0

        if int(dut.m_axis_tvalid.value) and mready:
            got = _to_s16(int(dut.m_axis_tdata.value))
            exp = expected[rx_idx]
            assert got == exp, f"[{{label}}] sample {{rx_idx}}: got {{got}} exp {{exp}}"
            assert int(dut.m_axis_tlast.value) == (1 if rx_idx == (n - 1) else 0), (
                f"[{{label}}] tlast mismatch at {{rx_idx}}"
            )
            rx_idx += 1
            if rx_idx == n:
                break
    else:
        raise TimeoutError(f"[{{label}}] Timed out: tx={{tx_idx}}/{{n}}, rx={{rx_idx}}/{{n}}")

    dut.s_axis_tvalid.value = 0
    dut.s_axis_tlast.value = 0
    dut.m_axis_tready.value = 1
    await RisingEdge(dut.clk)


@cocotb.test()
async def {block}_unit_cocotb(dut) -> None:
    """Verify AXI4-Lite VERSION/CTRL, randomized bubbles/backpressure, and bypass."""
    cocotb.start_soon(Clock(dut.clk, 4068, units="ps").start())  # ~245.82 MHz (even ps for 1ps precision)

    dut.rst_n.value = 0
    dut.s_axil_awaddr.value = 0
    dut.s_axil_awvalid.value = 0
    dut.s_axil_wdata.value = 0
    dut.s_axil_wstrb.value = 0
    dut.s_axil_wvalid.value = 0
    dut.s_axil_bready.value = 0
    dut.s_axil_araddr.value = 0
    dut.s_axil_arvalid.value = 0
    dut.s_axil_rready.value = 0
    dut.s_axis_tdata.value = 0
    dut.s_axis_tvalid.value = 0
    dut.s_axis_tlast.value = 0
    dut.m_axis_tready.value = 1

    for _ in range(8):
        await RisingEdge(dut.clk)
    dut.rst_n.value = 1
    for _ in range(4):
        await RisingEdge(dut.clk)

    ver = await axil_read(dut, 0x00)
    assert ver == 0x{magic_hex}, f"VERSION mismatch: got 0x{{ver:08X}}"

    n = 128
    stim = [int(round(16384.0 * math.sin(2.0 * math.pi * 5.0 * i / n))) for i in range(n)]
    exp = model_fixed(stim)
    await stream_and_check(dut, stim, exp, label="normal_bubbles", seed=101)

    await axil_write(dut, 0x04, 0x0000_0001)
    assert await axil_read(dut, 0x04) == 0x0000_0001
    await stream_and_check(dut, stim[:32], stim[:32], label="bypass_mode", seed=202)
    dut._log.info("[{block}] cocotb unit test PASS (0 ERRORS)")


def test_{block}_cocotb() -> None:
    """Pytest entry point building and running `{block}` out-of-tree in WSL2."""
    work_dir = WORK_BASE / "{block}"
    build_dir = work_dir / "sim_build"
    run_dir = work_dir / "run_dir"
    build_dir.mkdir(parents=True, exist_ok=True)
    run_dir.mkdir(parents=True, exist_ok=True)
    waves = bool(int(os.environ.get("WAVES", "0")))

    runner = get_runner("verilator")
    runner.build(
        sources=[str(REPO_ROOT / "rtl" / "{block}.sv")],
        hdl_toplevel="{block}",
        build_dir=str(build_dir),
        always=False,
        waves=waves,
        build_args=[
            "--sv",
            "-Wall",
            "-Werror-LATCH",
            "-Werror-MULTIDRIVEN",
            "-Werror-UNDRIVEN",
            "-Werror-IMPLICIT",
            "-Werror-PINMISSING",
        ],
    )
    runner.test(
        hdl_toplevel="{block}",
        test_module="test_{block}_cocotb",
        build_dir=str(build_dir),
        test_dir=str(run_dir),
        waves=waves,
        extra_env={{
            "PYTHONPATH": f"{{THIS_DIR}}{{os.pathsep}}{{PY_DIR}}",
            "PYTHONDONTWRITEBYTECODE": "1",
        }},
    )
'''


TB_TEMPLATE = '''`timescale 1ns / 1ps

module tb_{block};
  localparam int N = 128;

  logic clk = 1'b0;
  initial forever #2.0345 clk = ~clk; // ~245.76 MHz

  logic        rst_n;
  logic [7:0]  awaddr, araddr;
  logic        awvalid, awready, wvalid, wready, bvalid, bready;
  logic [31:0] wdata, rdata;
  logic [3:0]  wstrb;
  logic [1:0]  bresp, rresp;
  logic        arvalid, arready, rvalid, rready;

  logic signed [15:0] s_tdata, m_tdata;
  logic               s_tvalid, s_tready, s_tlast;
  logic               m_tvalid, m_tready, m_tlast;

  {block} dut (
    .clk            (clk),
    .rst_n          (rst_n),
    .s_axil_awaddr  (awaddr),
    .s_axil_awvalid (awvalid),
    .s_axil_awready (awready),
    .s_axil_wdata   (wdata),
    .s_axil_wstrb   (wstrb),
    .s_axil_wvalid  (wvalid),
    .s_axil_wready  (wready),
    .s_axil_bresp   (bresp),
    .s_axil_bvalid  (bvalid),
    .s_axil_bready  (bready),
    .s_axil_araddr  (araddr),
    .s_axil_arvalid (arvalid),
    .s_axil_arready (arready),
    .s_axil_rdata   (rdata),
    .s_axil_rresp   (rresp),
    .s_axil_rvalid  (rvalid),
    .s_axil_rready  (rready),
    .s_axis_tdata   (s_tdata),
    .s_axis_tvalid  (s_tvalid),
    .s_axis_tready  (s_tready),
    .s_axis_tlast   (s_tlast),
    .m_axis_tdata   (m_tdata),
    .m_axis_tvalid  (m_tvalid),
    .m_axis_tready  (m_tready),
    .m_axis_tlast   (m_tlast)
  );

  logic [15:0] stim_mem [0:N-1];
  logic [15:0] exp_mem  [0:N-1];
  int errs = 0;

  task automatic axil_write(input logic [7:0] addr, input logic [31:0] val);
    @(negedge clk);
    awaddr  = addr;
    awvalid = 1'b1;
    wdata   = val;
    wstrb   = 4'hF;
    wvalid  = 1'b1;
    bready  = 1'b1;
    do @(posedge clk); while (!(awready && wready));
    @(negedge clk);
    awvalid = 1'b0;
    wvalid  = 1'b0;
    do @(posedge clk); while (!bvalid);
    if (bresp !== 2'b00) begin
      $display("ERROR: AXIL BRESP=%b", bresp);
      errs++;
    end
    @(negedge clk);
    bready = 1'b0;
  endtask

  task automatic axil_read(input logic [7:0] addr, output logic [31:0] val);
    @(negedge clk);
    araddr  = addr;
    arvalid = 1'b1;
    rready  = 1'b1;
    do @(posedge clk); while (!arready);
    @(negedge clk);
    arvalid = 1'b0;
    do @(posedge clk); while (!rvalid);
    val = rdata;
    if (rresp !== 2'b00) begin
      $display("ERROR: AXIL RRESP=%b", rresp);
      errs++;
    end
    @(negedge clk);
    rready = 1'b0;
  endtask

  initial begin
    string vec_dir;
    logic [31:0] ver, ctrl_rd;
    int tx_idx, rx_idx;
    logic beat_consumed;

    if (!$value$plusargs("VEC_DIR=%s", vec_dir)) vec_dir = "test_vectors";
    $readmemh({{vec_dir, "/{block}_stim.mem"}}, stim_mem);
    $readmemh({{vec_dir, "/{block}_exp.mem"}}, exp_mem);

    rst_n    = 1'b0;
    awaddr   = '0; awvalid = 1'b0; wdata = '0; wstrb = 4'hF; wvalid = 1'b0; bready = 1'b0;
    araddr   = '0; arvalid = 1'b0; rready = 1'b0;
    s_tdata  = '0; s_tvalid = 1'b0; s_tlast = 1'b0; m_tready = 1'b0;
    repeat (8) @(posedge clk);
    @(negedge clk);
    rst_n = 1'b1;
    repeat (4) @(posedge clk);

    axil_read(8'h00, ver);
    if (ver !== 32'h{magic_hex}) begin
      $display("ERROR: VERSION=0x%08X expected 0x{magic_hex}", ver);
      errs++;
    end

    tx_idx = 0;
    rx_idx = 0;
    beat_consumed = 1'b0;
    while (rx_idx < N) begin
      @(negedge clk);
      if (beat_consumed) begin
        s_tvalid = 1'b0;
        s_tlast  = 1'b0;
      end
      m_tready = ($urandom_range(0, 3) != 0);
      if (!s_tvalid && tx_idx < N && ($urandom_range(0, 3) != 0)) begin
        s_tvalid = 1'b1;
        s_tdata  = signed'(stim_mem[tx_idx]);
        s_tlast  = (tx_idx == N - 1);
      end

      @(posedge clk);
      beat_consumed = (s_tvalid && s_tready);
      if (beat_consumed) begin
        tx_idx++;
      end
      if (m_tvalid && m_tready) begin
        if (m_tdata !== signed'(exp_mem[rx_idx])) begin
          $display("ERROR sample %0d: got %0d exp %0d", rx_idx, m_tdata, signed'(exp_mem[rx_idx]));
          errs++;
        end
        if (m_tlast !== (rx_idx == N - 1)) begin
          $display("ERROR tlast %0d: got %0b", rx_idx, m_tlast);
          errs++;
        end
        rx_idx++;
      end
    end

    @(negedge clk);
    s_tvalid = 1'b0;
    s_tlast  = 1'b0;
    m_tready = 1'b0;

    axil_write(8'h04, 32'h0000_0001);
    axil_read(8'h04, ctrl_rd);
    if (ctrl_rd !== 32'h0000_0001) begin
      $display("ERROR: CTRL=0x%08X expected 0x00000001", ctrl_rd);
      errs++;
    end

    if (errs == 0) begin
      $display("ALL TESTS PASSED (0 ERRORS) [{block}]");
      $finish;
    end else begin
      $fatal(1, "FAIL [{block}]: %0d ERRORS", errs);
    end
  end
endmodule
'''


BAT_TEMPLATE = '''@echo off
REM Optional Vivado XSim fallback runner (for workstations/servers with Vivado; do not run on low-RAM laptops)
setlocal
pushd "%~dp0"
if "%VIVADO_BIN%"=="" set "VIVADO_BIN=C:\\AMDDesignTools\\2026.1\\Vivado\\bin"

if exist xsim.dir\\tb_{block}_snap rmdir /s /q xsim.dir\\tb_{block}_snap
del /q xvlog.* xelab.* xsim.* *.wdb *.jou 2>nul

call "%VIVADO_BIN%\\xvlog.bat" -sv ..\\rtl\\{block}.sv ..\\tb\\tb_{block}.sv
if %ERRORLEVEL% neq 0 (set "RC=1" & goto :cleanup)

call "%VIVADO_BIN%\\xelab.bat" -debug typical -top tb_{block} -snapshot tb_{block}_snap
if %ERRORLEVEL% neq 0 (set "RC=1" & goto :cleanup)
if not exist xsim.dir\\tb_{block}_snap\\xsimk.exe (
  echo ERROR: snapshot executable xsimk.exe missing!
  set "RC=1" & goto :cleanup
)

call "%VIVADO_BIN%\\xsim.bat" tb_{block}_snap -runall -testplusarg "VEC_DIR=../test_vectors"
set "RC=%ERRORLEVEL%"

:cleanup
if exist xsim.dir rmdir /s /q xsim.dir
del /q xvlog.* xelab.* xsim.* *.wdb *.jou 2>nul
popd
exit /b %RC%
'''


SH_TEMPLATE = '''#!/usr/bin/env bash
# Optional Vivado XSim fallback runner (server/workstation use; Part A defaults to WSL2 cocotb/Verilator)
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${{BASH_SOURCE[0]}}")" && pwd)"
cd "$SCRIPT_DIR"
cleanup() {{
  rm -rf xsim.dir xvlog.* xelab.* xsim.* *.wdb *.jou
}}
trap cleanup EXIT
cleanup

VIVADO_BIN="${{VIVADO_BIN:-$(dirname "$(command -v vivado)")}}"
"$VIVADO_BIN/xvlog" -sv ../rtl/{block}.sv ../tb/tb_{block}.sv
"$VIVADO_BIN/xelab" -debug typical -top tb_{block} -snapshot tb_{block}_snap
"$VIVADO_BIN/xsim" tb_{block}_snap -runall -testplusarg VEC_DIR=../test_vectors
'''


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Scaffold a DSP block across Stage 1 -> 2A -> 2C (WSL2 cocotb/Verilator + XSim fallback)."
    )
    parser.add_argument("--block", required=True, help="Snake_case block name (e.g. my_filter)")
    parser.add_argument("--repo", default=".", help="Target repository root path")
    parser.add_argument("--magic", default=None, help="4-char ASCII VERSION ID (default: first 4 chars upper)")
    parser.add_argument("--force", action="store_true", help="Overwrite existing files")
    args = parser.parse_args()

    block = args.block.strip()
    if not re.fullmatch(r"[a-z][a-z0-9_]*", block):
        print(f"ERROR: --block '{block}' must match [a-z][a-z0-9_]*", file=sys.stderr)
        return 1

    raw_magic = args.magic if args.magic is not None else (block.replace("_", "").upper() + "1234")[:4]
    if len(raw_magic) != 4 or not all(32 <= ord(c) < 127 for c in raw_magic):
        print("ERROR: --magic must be exactly 4 printable ASCII characters", file=sys.stderr)
        return 1
    magic_hex = "".join(f"{ord(c):02X}" for c in raw_magic)

    repo = Path(args.repo).resolve()
    targets: dict[Path, str] = {
        repo / "python" / f"{block}_golden.py": GOLDEN_TEMPLATE.format(block=block),
        repo / "python" / f"generate_{block}_vectors.py": VECTORS_TEMPLATE.format(block=block),
        repo / "rtl" / f"{block}.sv": RTL_TEMPLATE.format(block=block, magic=raw_magic, magic_hex=magic_hex),
        repo / "sim" / "cocotb" / f"test_{block}_cocotb.py": COCOTB_TEMPLATE.format(block=block, magic_hex=magic_hex),
        repo / "tb" / f"tb_{block}.sv": TB_TEMPLATE.format(block=block, magic_hex=magic_hex),
        repo / "sim" / f"run_sim_{block}.bat": BAT_TEMPLATE.format(block=block),
        repo / "sim" / f"run_sim_{block}.sh": SH_TEMPLATE.format(block=block),
    }

    if not args.force:
        conflicts = [p for p in targets if p.exists()]
        if conflicts:
            for p in conflicts:
                print(f"ERROR: file already exists (pass --force to overwrite): {p}", file=sys.stderr)
            return 1

    for path, content in targets.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8", newline="\n")
        print(f"CREATED {path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
