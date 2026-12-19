"""sim6800.web.Session: the API the browser worker calls."""
import json
import os

import pytest

from sim6800 import paths
from sim6800.web import Session, boot_snapshot


@pytest.fixture(scope='module')
def snapshot():
    return json.dumps(boot_snapshot())


def test_snapshot_is_at_the_monitor_prompt(snapshot):
    s = Session()
    s.load_snapshot(snapshot)
    st = json.loads(s.state())
    text = bytes(b for b in st['tx'] if isinstance(b, int)).decode()
    assert 'MONITOR' in text and text.endswith('>')
    assert st['display']['latch'] == 0xFF


def test_ram_program_runs_through_g(snapshot):
    s = Session()
    s.load_snapshot(snapshot)
    src = open(os.path.join(paths.REPO, 'examples', '1_count.asm')).read().replace(
        '$6000', '$0001')
    r = json.loads(s.assemble(src))
    assert r['ok'] and not r['rom'] and r['start'] == 0x100
    s.load_and_run()
    st = json.loads(s.run(400000, 10000))
    assert st['display']['history'][-3:] and st['display']['latch'] not in (None, 0xFF)
    assert st['regs']['pc'] in range(0x100, 0x110)


def test_rom_program_resets_into_it():
    s = Session()
    r = json.loads(s.assemble('        ORG $E000\nSTART   LDAA #$5A\n        STAA $8002\n'
                              '        BRA *\n        ORG $FFFE\n        FDB START\n'))
    assert r['ok'] and r['rom']
    s.load_and_run()
    st = json.loads(s.run(1000, 1000))
    assert st['display']['latch'] == 0x5A


def test_assembler_error_is_reported():
    r = json.loads(Session().assemble('        LDAA #$1G\n'))
    assert not r['ok'] and 'line' in r['error']


def test_step_and_microstep_traces(snapshot):
    s = Session()
    s.load_snapshot(snapshot)
    st = json.loads(s.step())
    assert st['trace'] and st['trace'][-1]['uend']
    st = json.loads(s.microstep())
    assert len(st['trace']) == 1 and st['micro']['step'] == 0


def test_nmi_wakes_wai(snapshot):
    s = Session()
    s.load_snapshot(snapshot)
    s.assemble(open(os.path.join(paths.REPO, 'examples', '3_button.asm')).read())
    s.load_and_run()
    st = json.loads(s.run(10**6, 10000))
    assert st['status'] == 'wai'
    s.nmi()
    st = json.loads(s.run(10**6, 10000))
    assert st['status'] == 'wai' and st['display']['latch'] == 0x01


def test_load_via_monitor_types_L_and_the_records(snapshot):
    s = Session()
    s.load_snapshot(snapshot)
    s.assemble(open(os.path.join(paths.REPO, 'examples', '1_count.asm')).read().replace(
        '$6000', '$0001'))
    s.load_via_monitor()
    st = json.loads(s.run(10**6, 20000))
    assert st['regs']['pc'] in range(0x100, 0x110)
    text = bytes(b for b in json.loads(s.state())['tx'] if isinstance(b, int))
    assert st['display']['latch'] not in (None, 0xFF)          # counting
    assert s.runner.script.done


def test_type_lines_and_microstep_breakpoint(snapshot):
    s = Session()
    s.load_snapshot(snapshot)
    s.type_lines('D0100\nM0100')
    text = b''
    for _ in range(5):
        st = json.loads(s.run(200000, 5000))
        text += bytes(b for b in st['tx'] if isinstance(b, int))
    assert b'0170 ' in text and b'>M0100' in text
    s.set_micro_breaks([(0x86, 2)])         # LDAA immediate, first step after fetch
    s.assemble('        ORG $E000\nSTART   LDAA #$5A\n        BRA *\n'
               '        ORG $FFFE\n        FDB START\n')
    s.load_and_run()
    st = json.loads(s.run(10**5, 5000))
    assert 'microstep breakpoint' in st['message']
    assert st['next']['block'] == 0x86 and st['next']['step'] == 2


def test_datapath_summary(snapshot):
    s = Session()
    s.load_snapshot(snapshot)
    st = json.loads(s.microstep())                 # fetch step 0: MAR <- PC, PC_INC
    dp = st['datapath']
    assert dp['executed'] and dp['blocks']['MAR']['state'] == ['load']
    assert dp['blocks']['PC']['state'] == ['count']
    st = json.loads(s.microstep())                 # fetch step 1: MEM -> IR
    dp = st['datapath']
    assert dp['blocks']['MEM']['state'] == ['drive'] and 'IR' in dp['blocks']
    assert dp['bus_a'] is not None


HEAVY_KEYS = ('disasm', 'next', 'trace', 'micro', 'datapath', 'memory')


def test_light_state_while_running_full_state_when_stopped(snapshot):
    s = Session()
    s.load_snapshot(snapshot)
    s.send('\r')
    light = json.loads(s.run(50, 40, False))
    assert light['status'] == 'running' and light['heavy'] is False
    assert not any(k in light for k in HEAVY_KEYS)
    assert light['regs'] and light['counts']['microsteps'] > 0     # the cheap parts are all there
    full = json.loads(s.run(50, 40, True))
    assert full['heavy'] is True and all(k in full for k in HEAVY_KEYS)


def test_a_stopped_run_returns_the_full_state(snapshot):
    """Whatever stops a run, the state that comes back is the full one, even when light was
    asked for. The simulator is deterministic, so a second session reaches the same pcs."""
    first = Session()
    first.load_snapshot(snapshot)
    first.send('\r')
    first.step()
    first.step()
    target = first.m.pc                         # where the second instruction leaves the pc
    s = Session()
    s.load_snapshot(snapshot)
    s.send('\r')
    s.set_breakpoints([target])
    stopped = json.loads(s.run(10**6, 5000, False))
    assert stopped['status'] == 'stopped' and f'breakpoint at ${target:04X}' in stopped['message']
    assert stopped['heavy'] is True and all(k in stopped for k in HEAVY_KEYS)


def test_run_overshoots_by_whole_instructions(snapshot):
    """The page's speed throttle keeps an account of the microsteps owed because run() cannot
    stop mid-instruction."""
    s = Session()
    s.load_snapshot(snapshot)
    s.send('\r')
    before = s.m.steps
    s.run(1, 40, False)
    assert s.m.steps - before > 1


def test_microstep_breakpoints_are_block_step_pairs():
    s = Session()
    s.set_micro_breaks([(1, 2), (0xFF, 31), (300, 0), (5, 40)])      # the last two are not valid
    assert s.micro_breaks == {(1 << 5) | 2, (0xFF << 5) | 31}


def test_datapath_memory_notes_are_structured(snapshot):
    from sim6800.web import datapath
    s = Session()
    s.load_snapshot(snapshot)
    s.send('\r')
    s.step()
    recs = [r for r in s.last_trace if r['mem']]
    assert recs
    notes = [n for r in recs for n in datapath(r, None)['blocks'].get('MEM', {}).get('note', [])]
    reads = [n for n in notes if isinstance(n, dict) and n['op'] == 'read']
    assert reads and all(isinstance(n['addr'], int) and isinstance(n['val'], int) for n in reads)


def test_send_line_appends_cr(snapshot):
    s = Session()
    s.load_snapshot(snapshot)
    s.send_line('D0100')
    assert bytes(s.m.mem.rx_queue)[-6:] == b'D0100\r'


def test_source_line_follows_pc_and_assembler_errors_name_their_line(snapshot):
    s = Session()
    s.load_snapshot(snapshot)
    src = ('        ORG $E000\nSTART   LDAA #0\nLOOP    INCA\n        BRA LOOP\n'
           '        ORG $FFFE\n        FDB START\n')
    assert json.loads(s.assemble(src))['ok']
    assert json.loads(s.state())['src_line'] is None          # PC is in the old boot ROM
    s.load_and_run()
    s.step()
    seen = []
    for _ in range(4):
        seen.append(json.loads(s.state())['src_line'])
        s.step()
    assert seen[:3] == [2, 3, 4] or seen[0] in (2, 3), seen    # LDAA/INCA/BRA lines
    assert set(seen) <= {2, 3, 4}
    bad = json.loads(s.assemble('        ORG $E000\n        NOP\n        BOGUS #1\n'))
    assert not bad['ok'] and bad['error_line'] == 3
    assert json.loads(s.assemble('  ORG $E000\n  NOP\n  NOP\n'))['ok']
    assert json.loads(s.state())['src_line'] is None          # PC not in the new program's bytes
