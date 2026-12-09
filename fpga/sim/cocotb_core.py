"""cocotb test: the RTL core (tb_core.v) against the Python model, microstep by microstep.

The program comes from the environment (PROGRAM, MAX_RECORDS). The golden trace (golden.py)
gives the stimuli to apply before each microstep and the state expected after it.
"""
import os

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, ReadOnly, RisingEdge

from golden import STATE, golden, program_memory

SIG = {'step_ctr': 'step'}          # Python name -> RTL name where they differ


def on(sig):
    """1 if the signal is a resolved 1 (X/Z during reset count as 0)."""
    v = sig.value
    return v.is_resolvable and int(v) == 1


def rtl_state(core):
    d = {}
    for k in STATE:
        v = getattr(core, SIG.get(k, k)).value
        d[k] = int(v) if v.is_resolvable else str(v)
    try:
        c = core
        d['cc'] = (0xC0 | int(c.fh.value) << 5 | int(c.fi.value) << 4 | int(c.fn.value) << 3 |
                   int(c.fz.value) << 2 | int(c.fv.value) << 1 | int(c.fc.value))
    except ValueError:
        d['cc'] = 'X'
    return d


@cocotb.test()
async def lockstep(dut):
    path = os.environ['PROGRAM']
    log, prog = golden(path, int(os.environ.get('MAX_RECORDS', '3000')))
    mem = program_memory(prog)
    writes = []

    cocotb.start_soon(Clock(dut.clk, 10, unit='ns').start())

    async def memory():
        # each cycle: drive the data for the current address, then act on the strobes the
        # core shows for the coming clock edge
        while True:
            await FallingEdge(dut.clk)
            a = int(dut.addr.value) if dut.addr.value.is_resolvable else 0
            v = mem.peek(a)
            dut.mem_rdata.value = 0xFF if v is None else v
            dut.mem_drive.value = 0 if v is None else 1
            if on(dut.mem_rd_mid):
                mem.read_side_effects(a)
            if on(dut.mem_we_mid):
                mem.display_write(a, int(dut.bus.value))
            if on(dut.mem_we_end):
                writes.append((a, int(dut.bus.value)))
                mem.write(a, int(dut.bus.value))

    dut.run.value = 1
    dut.step.value = 0
    dut.irq.value = 0
    dut.nmi_edge.value = 0
    dut.mem_rdata.value = 0xFF
    dut.mem_drive.value = 0
    dut.rst.value = 1
    cocotb.start_soon(memory())
    for _ in range(3):
        await RisingEdge(dut.clk)
    core = dut.core

    for j, rec in enumerate(log):
        st = rec['stim']
        if j == 0:
            dut.rst.value = 0
        dut.irq.value = st['irq']
        if st['rx']:
            mem.rx_add(st['rx'])
        if st['nmi']:
            dut.nmi_edge.value = 1
            await RisingEdge(dut.clk)
            dut.nmi_edge.value = 0
        writes.clear()
        # wait for this microstep to complete: its boundary, or HALT after its mid edge
        while True:
            await RisingEdge(dut.clk)
            await ReadOnly()
            if rec['halted'] and on(core.halt):
                break
            if on(dut.end_en):
                await RisingEdge(dut.clk)          # the boundary commits at this edge
                await ReadOnly()
                break
        got = rtl_state(core)
        want = rec['state']
        fmt = lambda v: hex(v) if isinstance(v, int) else v
        bad = {k: (fmt(want[k]), fmt(got[k])) for k in want if want[k] != got[k]}
        if not rec['halted'] and writes != rec['writes']:
            bad['writes'] = (rec['writes'], writes)
        assert not bad, (f'microstep {j} (block ${rec["block"]:02X} step {rec["stepno"]}'
                         f'{" halted" if rec["halted"] else ""}): expected vs RTL {bad}')
        await FallingEdge(dut.clk)
    dut._log.info(f'{len(log)} microsteps match')
