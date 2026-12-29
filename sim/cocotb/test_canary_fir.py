"""Open-source cocotb regression for the default canary FIR profile."""

from __future__ import annotations

import random
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, ReadOnly, with_timeout


REPO_DIR = Path(__file__).resolve().parents[2]
VEC_DIR = REPO_DIR / "test_vectors"
VERSION_ID = 0x4649_5231  # "FIR1"


def read_mem_words(filename: str) -> list[int]:
    return [int(line.strip(), 16) for line in (VEC_DIR / filename).read_text().splitlines() if line.strip()]


async def reset(dut) -> None:
    dut.rst_n.value = 0
    dut.s_axis_tvalid.value = 0
    dut.s_axis_tdata.value = 0
    dut.s_axis_tlast.value = 0
    dut.m_axis_tready.value = 0
    dut.s_axil_awvalid.value = 0
    dut.s_axil_wvalid.value = 0
    dut.s_axil_bready.value = 0
    dut.s_axil_arvalid.value = 0
    dut.s_axil_rready.value = 0
    for _ in range(3):
        await RisingEdge(dut.clk)
    dut.rst_n.value = 1
    await RisingEdge(dut.clk)


async def read_version(dut) -> int:
    dut.s_axil_araddr.value = 0
    dut.s_axil_arvalid.value = 1
    await RisingEdge(dut.clk)
    dut.s_axil_arvalid.value = 0

    for _ in range(8):
        await RisingEdge(dut.clk)
        await ReadOnly()
        if int(dut.s_axil_rvalid.value):
            value = int(dut.s_axil_rdata.value)
            dut.s_axil_rready.value = 1
            await RisingEdge(dut.clk)
            dut.s_axil_rready.value = 0
            return value
    raise AssertionError("AXI4-Lite VERSION read did not complete")


async def drive_stream(dut, samples: list[int], rng: random.Random) -> None:
    for index, sample in enumerate(samples):
        # Deliberately insert source bubbles; a valid payload remains stable until accepted.
        while rng.randrange(4) == 0:
            dut.s_axis_tvalid.value = 0
            await RisingEdge(dut.clk)

        dut.s_axis_tdata.value = sample
        dut.s_axis_tlast.value = int(index == len(samples) - 1)
        dut.s_axis_tvalid.value = 1
        while True:
            await RisingEdge(dut.clk)
            await ReadOnly()
            if int(dut.s_axis_tready.value):
                break
    dut.s_axis_tvalid.value = 0
    dut.s_axis_tlast.value = 0


async def collect_stream(dut, expected: list[int], rng: random.Random) -> None:
    received: list[int] = []
    while len(received) < len(expected):
        # Randomized sink backpressure verifies AXI4-Stream stability and pipeline drain.
        dut.m_axis_tready.value = rng.randrange(3) != 0
        await RisingEdge(dut.clk)
        await ReadOnly()
        if int(dut.m_axis_tvalid.value) and int(dut.m_axis_tready.value):
            index = len(received)
            actual = int(dut.m_axis_tdata.value) & 0xFFFF
            assert actual == expected[index], (
                f"sample {index}: expected 0x{expected[index]:04X}, got 0x{actual:04X}"
            )
            assert int(dut.m_axis_tlast.value) == int(index == len(expected) - 1), (
                f"sample {index}: TLAST misaligned"
            )
            received.append(actual)
    dut.m_axis_tready.value = 0


@cocotb.test()
async def default_profile_matches_golden_under_backpressure(dut) -> None:
    """Check reset defaults, VERSION, golden samples, bubbles, and backpressure."""
    cocotb.start_soon(Clock(dut.clk, 4.069, unit="ns").start())
    await reset(dut)
    assert await read_version(dut) == VERSION_ID

    stimulus = read_mem_words("canary_stim.mem")
    expected = read_mem_words("canary_exp_default.mem")
    assert len(stimulus) == len(expected) > 0

    source_rng = random.Random(0xC0C07B)
    sink_rng = random.Random(0xF1A2026)
    receiver = cocotb.start_soon(collect_stream(dut, expected, sink_rng))
    await drive_stream(dut, stimulus, source_rng)
    await with_timeout(receiver, 100, "us")
