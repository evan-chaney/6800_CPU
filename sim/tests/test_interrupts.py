"""Directed microstep tests of the interrupt hardware (simulator only: no instruction-level
reference can place an edge inside an instruction).

Each test sweeps an NMI edge (or an IRQ level) across every microstep of a sequence, both
between microsteps and in the CLOCK-low half of a microstep, and checks which vector is taken,
where the interrupt lands, and that the edge is serviced exactly once (or, in the one window
the schematic allows, lost: see test_nmi_during_irq_entry).
"""
import pytest

from sim6800.core.errors import HaltedError
from sim6800.core.machine import Machine
from sim6800.core.microcode import Microcode
from sim6800.loaders.asm import assemble

VECTORS = """
        ORG     $FFF8
        FDB     IRQH,SWIH,NMIH,START
"""
# Handlers count their entries and record the stacked return address.
HANDLERS = """
NMIH    INC     $40
        TSX
        LDAA    5,X
        STAA    $42
        LDAA    6,X
        STAA    $43
        RTI
IRQH    INC     $41
        LDAA    #$11            ; DC1: the test releases IRQ when it sees this
        STAA    $8000
        TSX
        LDAA    5,X
        STAA    $44
        LDAA    6,X
        STAA    $45
        RTI
SWIH    INC     $46
        RTI
"""


def build(tmp_path, body, uc):
    src = tmp_path / 'p.asm'
    src.write_text('        ORG     $E000\nSTART   LDS     #$7F00\n        CLR     $40\n'
                   '        CLR     $41\n        CLR     $46\n' + body + HANDLERS + VECTORS)
    prog = assemble(str(src))
    m = Machine(uc)
    for a, b in prog.mem.items():
        m.mem.load(a, [b])
    m.reset_ideal()
    return m, prog.symbols


def step(m, n=1):
    rec = None
    for _ in range(n):
        rec = m.step()
        for kind, _a, v in rec.mem:
            if kind == 'tx' and v == 0x11:
                m.irq_line = 0
    return rec


def run_to(m, pc, limit=2000):
    """Run whole sequences until the next instruction starts at ``pc``."""
    for _ in range(limit):
        if m.step_ctr == 0 and not m.int_taking and m.pc == pc:
            return
        step(m)
    raise AssertionError(f'never reached ${pc:04X}')


def finish(m, limit=4000):
    """Run until WAI halts with nothing pending."""
    for _ in range(limit):
        try:
            step(m)
        except HaltedError:
            return
    raise AssertionError('did not finish')


def ret_addr(m, base):
    return m.mem.ram[base] << 8 | m.mem.ram[base + 1]


def seq_len(uc, block):
    n = 0
    while not uc.word((block << 5) | n).sig['UEND']:
        n += 1
    return n + 1


def nmi_clr_step(uc, block):
    return [i for i in range(32) if uc.word((block << 5) | i).sig['NMI_CLR']]


@pytest.mark.parametrize('phase', [None, 'b'])
def test_nmi_edge_across_an_instruction(tmp_path, microcode, phase):
    """LDX extended: an edge up to the mid-step edge of its UEND step is serviced right after
    it (return address = NEXT); later, after the following NOP (NEXT+1)."""
    body = 'TGT     LDX     $1234\nNEXT    NOP\n        NOP\n        WAI\n'
    m0, sym = build(tmp_path, body, microcode)
    L = seq_len(microcode, 0xFE)
    for j in range(L + 1):
        m, _ = build(tmp_path, body, microcode)
        run_to(m, sym['TGT'])
        step(m, j)
        m.nmi(phase)
        finish(m)
        assert m.mem.ram[0x40] == 1, f'edge before step {j}: NMI count {m.mem.ram[0x40]}'
        # sampled in step L-1 (UEND) at its mid-step edge: a phase-B edge in that step is late
        late = j >= L or (phase == 'b' and j == L - 1)
        want = sym['NEXT'] + (1 if late else 0)
        assert ret_addr(m, 0x42) == want, (j, phase, hex(ret_addr(m, 0x42)))


@pytest.mark.parametrize('phase', [None, 'b'])
def test_nmi_during_swi(tmp_path, microcode, phase):
    """SWI keeps its own vector whatever the NMI does (U71C/D: VEC_SEL1 = NMI & !SWI), and
    the NMI is serviced once, never lost (SWI's vector fetch has no NMI_CLR)."""
    body = 'TGT     SWI\nNEXT    NOP\n        WAI\n'
    _, sym = build(tmp_path, body, microcode)
    L = seq_len(microcode, 0x3F)
    assert not nmi_clr_step(microcode, 0x3F)
    for j in range(L + 1):
        m, _ = build(tmp_path, body, microcode)
        run_to(m, sym['TGT'])
        step(m, j)
        m.nmi(phase)
        finish(m)
        assert (m.mem.ram[0x40], m.mem.ram[0x46]) == (1, 1), (j, phase)
        # an NMI sampled at SWI's UEND interrupts the SWI handler before its first
        # instruction; otherwise it comes after that instruction (INC $46)
        late = j >= L or (phase == 'b' and j == L - 1)
        want = sym['SWIH'] + (3 if late else 0)
        assert ret_addr(m, 0x42) == want, (j, phase, hex(ret_addr(m, 0x42)))


@pytest.mark.parametrize('phase', [None, 'b'])
def test_nmi_during_irq_entry(tmp_path, microcode, phase):
    """NMI edge across the IRQ entry sequence (block $02). Before the VEC.L step's mid-step
    edge it steals the vector (NMI handler, then the still-pending IRQ). After it, the IRQ
    handler starts and the NMI follows. In the CLOCK-low half of the VEC.L step NMI_CLR holds
    U69A clear, so an edge there is lost (the one window the schematic leaves)."""
    body = ('        CLI\nWLOOP   TST     $41\n        BEQ     WLOOP\n        WAI\n')
    clr = nmi_clr_step(microcode, 0x02)
    assert len(clr) == 1
    v = clr[0]
    L = seq_len(microcode, 0x02)
    for j in range(L):
        m, sym = build(tmp_path, body, microcode)
        run_to(m, sym['WLOOP'])
        m.irq_line = 1
        while m.rom_addr >> 5 != 0x02:          # into block $02 step 0
            step(m)
        step(m, j)
        m.nmi(phase)
        finish(m)
        lost = phase == 'b' and j == v
        assert m.mem.ram[0x41] == 1, (j, phase, 'IRQ count')
        assert m.mem.ram[0x40] == (0 if lost else 1), (j, phase, 'NMI count')


def test_wai_halt_and_wake(tmp_path, microcode):
    """WAI stops the clock after pushing; a masked IRQ does not restart it, an NMI does
    (with I set), and the vector fetch then runs from the halted step."""
    body = 'TGT     WAI\nNEXT    NOP\n        WAI\n'
    m, sym = build(tmp_path, body, microcode)
    run_to(m, sym['TGT'])
    for _ in range(40):
        rec = step(m)
        if rec.halted:
            break
    assert m.halt and m.sp == 0x7F00 - 7
    with pytest.raises(HaltedError):
        m.step()
    m.irq_line = 1                              # I is set (reset): masked, still halted
    with pytest.raises(HaltedError):
        m.step()
    m.irq_line = 0
    m.nmi()
    rec = m.step()                              # resumes: phase B + boundary of the halt step
    assert rec.partial and not m.halt
    finish(m)
    assert m.mem.ram[0x40] == 1 and ret_addr(m, 0x42) == sym['NEXT']


def test_irq_level_only_counts_at_the_sample(tmp_path, microcode):
    """IRQ is a level sampled only in a UEND step: held low for every other microstep of an
    instruction and released before its UEND step, it is never taken."""
    body = '        CLI\nTGT     LDX     $1234\nNEXT    NOP\n        NOP\n        WAI\n'
    m, sym = build(tmp_path, body, microcode)
    run_to(m, sym['TGT'])
    L = seq_len(microcode, 0xFE)
    m.irq_line = 1
    step(m, L - 1)                              # every step but the UEND step
    m.irq_line = 0
    finish(m)
    assert m.mem.ram[0x41] == 0
