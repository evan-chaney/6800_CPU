import pytest

from sim6800.core.errors import BusError
from sim6800.loaders.srec import parse_srec, to_srec

SMOKE = ('S112E0008612B78002CE1234DF10D6101B20FE1A\n'
         'S105FFFEE0001D\nS903E0001C\n')


@pytest.fixture(scope='module')
def legacy_uc():
    from sim6800.core.microcode import Microcode
    from sim6800.variants import build_images, presets
    return Microcode(build_images(presets()['legacy'])[1])


@pytest.fixture
def legacy(legacy_uc):
    from sim6800.core.machine import Machine
    return Machine(legacy_uc)


def load(m, text):
    segs, _ = parse_srec(text)
    for a, d in segs:
        m.mem.load(a, d)


def test_legacy_board_reset_stops_on_d14_then_d01(legacy):
    load(legacy, SMOKE)
    legacy.reset()
    with pytest.raises(BusError) as e:
        legacy.run_sequence()
    assert 'D-01' in str(e.value)
    assert e.value.record.block == 0x00
    assert legacy.pc == 0x00E0           # [$FFFE] = $E0 landed in PC.L (D-14)


def test_board_reset_loads_the_vector(machine):
    load(machine, SMOKE)
    machine.reset()
    recs = machine.run_sequence()
    assert recs[-1].block == 0x00 and machine.pc == 0xE000 and machine.ccr['i'] == 1
    assert machine.reset_latch == 0


def test_board_reset_partial_first_step(machine):
    machine.reset()
    r = machine.step()
    assert r.partial and r.bus_a is None and machine.pc == 1 and machine.mar == 0


def test_ideal_reset_runs_loads_and_display(machine):
    load(machine, SMOKE)
    machine.reset_ideal()
    assert machine.pc == 0xE000
    machine.run_sequence()                       # LDAA #$12
    assert machine.a == 0x12 and machine.pc == 0xE002
    recs = machine.run_sequence()                # STAA $8002
    assert machine.mem.display.latch == 0x12
    assert any(ev[0] == 'disp' for r in recs for ev in r.mem)
    machine.run_sequence()                       # LDX #$1234
    assert machine.x == 0x1234 and machine.ccr['z'] == 0 and machine.ccr['n'] == 0
    recs = machine.run_sequence()                # STX $10
    assert [ev for r in recs for ev in r.mem if ev[0] == 'w'] == [('w', 0x10, 0x12),
                                                                   ('w', 0x11, 0x34)]


def test_legacy_stx_hits_the_mar_loop(legacy):
    load(legacy, SMOKE)
    legacy.reset_ideal()
    for _ in range(3):
        legacy.run_sequence()
    with pytest.raises(BusError):                # STX $10: MAR+1 loop (D-01)
        legacy.run_sequence()


def test_floating_read_is_error_or_ff(microcode):
    from sim6800.core.machine import Machine
    prog = to_srec({0xE000: 0xB6, 0xE001: 0x80, 0xE002: 0x03, 0xFFFE: 0xE0, 0xFFFF: 0})  # LDAA $8003
    m = Machine(microcode)
    load(m, prog)
    m.reset_ideal()
    with pytest.raises(BusError) as e:
        m.run_sequence()
    assert 'floating' in str(e.value)
    m = Machine(microcode, lenient=True)
    load(m, prog)
    m.reset_ideal()
    recs = m.run_sequence()
    assert m.a == 0xFF and any('floating' in i for r in recs for i in r.issues)


def test_step_record_to_dict(machine):
    load(machine, SMOKE)
    machine.reset_ideal()
    r = machine.step()
    d = r.to_dict()
    assert d['addr'] == r.addr and d['fields']['mar_sel'] == 'PC' and 'PC_INC' in d['signals']


def test_undocumented_opcode_is_a_failure(microcode, tmp_path):
    """Executing an opcode outside the documented 197 stops the run (CLI, web) and fails the
    lockstep comparison."""
    from sim6800.core.machine import Machine
    from sim6800.core.run import Runner, UndocumentedOpcode
    from sim6800.loaders.srec import to_srec
    m = Machine(microcode)
    load(m, to_srec({0xE000: 0x86, 0xE001: 0x01, 0xE002: 0x02, 0xE003: 0x20, 0xE004: 0xFE,
                     0xFFFE: 0xE0, 0xFFFF: 0x00}))      # LDAA #1, $02, BRA *
    m.reset()
    m.run_sequence()
    r = Runner(m, strict_opcodes=True)
    r.record()                                          # LDAA #1
    with pytest.raises(UndocumentedOpcode, match=r'\$02 at \$E002'):
        r.record()
