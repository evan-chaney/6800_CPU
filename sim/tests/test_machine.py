import pytest

from sim6800.core.errors import BusError
from sim6800.loaders.srec import parse_srec, to_srec

SMOKE = ('S112E0008612B78002CE1234DF10D6101B20FE1A\n'
         'S105FFFEE0001D\nS903E0001C\n')


def load(m, text):
    segs, _ = parse_srec(text)
    for a, d in segs:
        m.mem.load(a, d)


def test_board_reset_stops_on_d14_then_d01(machine):
    load(machine, SMOKE)
    machine.reset()
    with pytest.raises(BusError) as e:
        machine.run_sequence()
    assert 'D-01' in str(e.value)
    assert e.value.record.block == 0x00
    assert machine.pc == 0x00E0          # [$FFFE] = $E0 landed in PC.L (D-14)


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
    with pytest.raises(BusError):                # STX $10: MAR+1 loop (D-01)
        machine.run_sequence()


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
