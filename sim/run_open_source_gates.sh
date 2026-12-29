#!/usr/bin/env bash
# Open-source-first fast gates for WSL2/Linux.
# All build/log/cocotb artifacts are isolated out-of-tree under $HOME/fpga_wsl_work by default.
set -euo pipefail

export PYTHONDONTWRITEBYTECODE=1

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
BUILD_DIR="${OPEN_SOURCE_BUILD_DIR:-$HOME/fpga_wsl_work/python_to_fpga_template}"
LOG_DIR="$BUILD_DIR/logs"
PYTHON_BIN="${PYTHON_BIN:-python3}"
YOSYS_BIN="${YOSYS_BIN:-yosys}"

mkdir -p "$LOG_DIR" "$BUILD_DIR/cocotb"
cd "$REPO_DIR"

require_command() {
  command -v "$1" >/dev/null 2>&1 || {
    echo "ERROR: required command '$1' was not found on PATH." >&2
    exit 127
  }
}

run_gate() {
  local name="$1"
  shift
  local log="$LOG_DIR/${name}.log"
  local status=0
  echo "==> $name"
  "$@" > "$log" 2>&1 || status=$?
  grep -iE 'error|warning|mismatch|fail|cells|dsp|bram|ramb|carry|pass' "$log" > "$LOG_DIR/${name}.summary.log" || true
  cat "$LOG_DIR/${name}.summary.log"
  echo "    full log: $log"
  return "$status"
}

require_command "$PYTHON_BIN"
require_command verilator
require_command "$YOSYS_BIN"
require_command make
require_command cocotb-config

if ! "$YOSYS_BIN" -m slang -p 'help read_slang' >/dev/null 2>&1; then
  echo "ERROR: Yosys with the Slang SystemVerilog frontend is required." >&2
  echo "       Activate an OSS CAD Suite installation, then retry." >&2
  exit 127
fi

run_gate python_golden "$PYTHON_BIN" -B python/canary_fir_golden.py
run_gate generate_vectors "$PYTHON_BIN" -B python/generate_canary_vectors.py

RTL=(rtl/axis_skid.sv rtl/canary_fir_regs.sv rtl/canary_fir_core.sv rtl/canary_fir_top.sv)
BD_WRAPPER=(vivado/canary_fir_bd_wrapper.v)
run_gate verilator_lint \
  verilator --lint-only --sv --timing -Wall \
  -Werror-LATCH -Werror-MULTIDRIVEN -Werror-UNDRIVEN -Werror-IMPLICIT -Werror-PINMISSING \
  --top-module canary_fir_bd_wrapper "${RTL[@]}" "${BD_WRAPPER[@]}"

YOSYS_SCRIPT="read_slang --std=1800-2017 --top canary_fir_top ${RTL[*]}; synth_xilinx -family xcup -top canary_fir_top; stat"
run_gate yosys_estimate "$YOSYS_BIN" -m slang -p "$YOSYS_SCRIPT"

run_gate cocotb_verilator env SIM_BUILD="$BUILD_DIR/cocotb" make -C sim -f Makefile.cocotb SIM=verilator

run_gate tcl_static_check "$PYTHON_BIN" -B -c '
from pathlib import Path
import sys
errs = 0
for folder in ("vivado", "bringup"):
    p = Path(folder)
    if not p.is_dir():
        continue
    for f in sorted(p.glob("*.tcl")):
        txt = f.read_text(encoding="utf-8", errors="replace")
        b = k = 0
        for ch in txt:
            if ch == "{": b += 1
            elif ch == "}": b -= 1
            elif ch == "[": k += 1
            elif ch == "]": k -= 1
            if b < 0 or k < 0: break
        if b != 0 or k != 0:
            print(f"ERROR: unbalanced Tcl delimiters in {f} (braces={b}, brackets={k})")
            errs += 1
if errs:
    sys.exit(1)
print("PASS: Tcl static brace/bracket balance OK")
'

echo "PASS: open-source gates completed. Results are estimates only; run Vivado sign-off before release."
