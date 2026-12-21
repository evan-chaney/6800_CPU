"""Stepping back: a rewound Session is in the same state as a fresh one that ran straight there."""
import json

import pytest

from sim6800 import web
from sim6800.web import Session, boot_snapshot


@pytest.fixture(scope='module')
def snapshot():
    return json.dumps(boot_snapshot())


@pytest.fixture(autouse=True)
def small_history(monkeypatch):
    """Snapshots often, so a rewind has to replay across several instructions."""
    monkeypatch.setattr(web, 'SNAP_EVERY', 25)
    monkeypatch.setattr(web, 'SNAP_MIN', 6)


def fresh(snapshot):
    s = Session()
    s.load_snapshot(snapshot)
    return s


def machine_state(s):
    """Everything a rewind has to get back."""
    r = s.runner
    return {'m': s.m.snapshot(), 'k': r.k, 'events': list(r.stim.events),
            'instructions': s.instructions}


class Play:
    """Drives a session with commands and remembers them, so a fresh one can do the same."""

    def __init__(self, s):
        self.s, self.ops = s, []

    def do(self, op, arg=None):
        self.ops.append((op, arg))
        if op == 'run':
            self.s.run(arg, 1000, False)
        elif op == 'send':
            self.s.send(arg)
        elif op == 'nmi':
            self.s.nmi()
        else:
            self.s.irq(arg)


def oracle(snapshot, ops, target):
    """A fresh session that does the same commands but stops at microstep ``target`` (the last
    run is shortened to end exactly there); inputs given at ``target`` are included."""
    s = fresh(snapshot)
    for op, arg in ops:
        if op == 'run':
            left = target - s.m.steps
            if left <= 0:
                break
            s.run(min(arg, left), 1000, False)
        else:
            if s.m.steps > target:
                break
            Play(s).do(op, arg)
    assert s.m.steps == target, 'the oracle did not stop at the target'
    return machine_state(s)


def test_step_back_matches_a_straight_run(snapshot):
    s = fresh(snapshot)
    s.send('D0100\r')
    seen = []                           # the state each instruction starts from, inputs included
    for i in range(40):
        if i == 12:
            s.nmi()                     # an input in the middle of the history
        if i == 20:
            s.send('M0200\r')
        seen.append(machine_state(s))
        s.step()
    assert s.history_info()['can_back'] and s.history_info()['depth'] > 30
    for want in reversed(seen):
        s.step_back()
        assert machine_state(s) == want


def test_microstep_back_matches(snapshot):
    s = fresh(snapshot)
    s.send('\r')
    for _ in range(3):
        s.step()
    seen = []
    for _ in range(15):
        seen.append(machine_state(s))
        s.microstep()
    for want in reversed(seen):
        s.micro_back()
        assert machine_state(s) == want


def test_stepping_back_after_a_run(snapshot):
    s = fresh(snapshot)
    p = Play(s)
    p.do('send', 'D0100\r')
    for chunk in range(6):
        if chunk == 2:
            p.do('send', 'M0200\r')
        if chunk == 4:
            p.do('irq', 1)
            p.do('nmi')
        p.do('run', 400)
    assert s.status == 'running'
    for _ in range(6):
        before = s.m.steps
        s.step_back()
        assert s.m.steps < before
        assert machine_state(s) == oracle(snapshot, p.ops, s.m.steps)
    # forward again from the rewound state, then back: the same states again
    seen = []
    for _ in range(4):
        seen.append(machine_state(s))
        s.step()
    for want in reversed(seen):
        s.step_back()
        assert machine_state(s) == want


def test_step_back_shows_the_step_that_led_there(snapshot):
    s = fresh(snapshot)
    s.send('\r')
    for _ in range(8):
        s.step()
    s.step_back()
    assert s.last_trace and s.last_trace[-1]['uend']        # the previous instruction, ended
    assert s.last_micro == s.last_trace[-1]


def test_run_back_goes_to_the_previous_breakpoint(snapshot):
    s = fresh(snapshot)
    p = Play(s)
    p.do('send', 'D0100\r')
    for _ in range(8):
        p.do('run', 300)
    starts = [(int(v) >> 16, int(v) & 0xFFFF) for v in s._bounds]
    steps_at, pc = starts[len(starts) // 2]
    s.set_breakpoints([pc])
    cur = s.m.steps
    s.run_back()
    assert s.m.pc == pc and s.m.steps < cur
    later = [st for st, q in starts if q == pc and st < cur]
    assert s.m.steps == max(later)
    assert machine_state(s) == oracle(snapshot, p.ops, s.m.steps)
    s.set_breakpoints([0x1234])                              # nowhere in the history
    s.run_back()
    assert 'no earlier breakpoint' in s.message


def test_terminal_output_is_not_sent_twice(snapshot):
    def collect(s, acc):
        acc.extend(b for b in json.loads(s.state())['tx'] if isinstance(b, int))

    s, text = fresh(snapshot), []
    s.send('D0100\r')
    for _ in range(10):
        s.run(500, 1000, False)
        collect(s, text)
    for _ in range(6):
        s.step_back()
    collect(s, text)
    for _ in range(10):
        s.run(500, 1000, False)
        collect(s, text)
    ref, want = fresh(snapshot), []
    ref.send('D0100\r')
    while ref.m.steps < s.m.steps:
        ref.step()
    collect(ref, want)
    assert text == want


def test_history_starts_over_with_a_fresh_board(snapshot):
    s = fresh(snapshot)
    assert s.history_info() == {'can_back': False, 'depth': 0}
    s.step()
    s.step()
    assert s.history_info()['can_back']
    s.monitor()
    assert s.history_info() == {'can_back': False, 'depth': 0}
    s.step()
    s.reset()
    assert not s.history_info()['can_back']
    s.step_back()
    assert 'nothing earlier' in s.message


def test_history_is_bounded(snapshot):
    s = fresh(snapshot)
    for _ in range(300):
        s.run(300, 1000, False)
    assert len(s._snaps) <= web.MAX_SNAPS
    assert s.history_info()['can_back']
    s.step_back()                                            # the oldest snapshot still works


def test_a_failed_back_still_stops_the_run(snapshot):
    s = fresh(snapshot)
    s.send('\r')
    s.run(300, 1000, False)
    assert s.status == 'running'
    s.set_breakpoints([0x1234])
    st = json.loads(s.run_back())
    assert st['status'] == 'stopped' and 'no earlier breakpoint' in st['message']


def page_terminal(text, st):
    """What the page's terminal holds after a state (a reset clears it first)."""
    if st['tx_reset']:
        text.clear()
    text.extend(b for b in st['tx'] if isinstance(b, int))


def test_new_input_after_a_rewind_rebuilds_the_terminal(snapshot, monkeypatch):
    monkeypatch.setattr(web, 'MAX_SNAPS', 400)
    s = fresh(snapshot)
    text = []
    s.run(40, 1000, False)                      # (history now reaches back before the typing)
    page_terminal(text, json.loads(s.state()))
    quiet = len(s.m.mem.tx_log)
    s.send('D0100\r')
    for _ in range(12):
        page_terminal(text, json.loads(s.run(300, 1000, False)))
    printed = len(s.m.mem.tx_log)
    assert printed > quiet + 20
    for _ in range(2000):                       # back to before the board answered
        if not s._inputs or not s.history_info()['can_back']:
            break                               # (until the typed line is undone too)
        s.step_back()
    assert not s._inputs and len(s.m.mem.tx_log) <= quiet
    assert s._ghost                             # the terminal shows more than the board has now
    s.send('?\r')                               # different input: different output
    reset = False
    for _ in range(12):
        st = json.loads(s.run(300, 1000, False))
        reset = reset or st['tx_reset']
        page_terminal(text, st)
    assert reset
    log = bytes(s.m.mem.tx_log)
    assert bytes(text) == log[-len(text):]      # the terminal now shows what the board printed
    assert s._ghost is None


def test_old_inputs_are_shed_with_the_old_snapshots(snapshot, monkeypatch):
    monkeypatch.setattr(web, 'MAX_INPUTS', 40)
    s = fresh(snapshot)
    p = Play(s)
    for _ in range(300):
        p.do('send', 'x')
        p.do('run', 40)
    assert len(s._inputs) <= 40
    assert s.history_info()['can_back']         # the history was trimmed, not thrown away
    for _ in range(4):
        s.step_back()
        assert machine_state(s) == oracle(snapshot, p.ops, s.m.steps)


def test_history_does_not_keep_what_it_cannot_reach(snapshot):
    s = fresh(snapshot)
    for _ in range(400):
        s.run(300, 1000, False)
    reach = web.MAX_SNAPS * web.SNAP_EVERY
    assert len(s._bounds) <= reach + web.SNAP_EVERY
    s.set_breakpoints([0x1234])                 # a scan only has the reachable starts to look at
    s.run_back()
    assert 'no earlier breakpoint' in s.message


def test_a_rewind_that_cannot_get_there_changes_nothing(snapshot, monkeypatch):
    s = fresh(snapshot)
    s.send('\r')
    for _ in range(30):
        s.step()
    monkeypatch.setattr(s, '_micro_one', lambda record: None)       # the replay breaks down
    for _ in range(20):                         # (a target that is a snapshot needs no replay)
        before = machine_state(s)
        snaps, bounds, inputs = list(s._snaps), list(s._bounds), list(s._inputs)
        s.step_back()
        if 'could not get there' in s.message:
            break
    assert 'could not get there' in s.message
    assert machine_state(s) == before
    assert list(s._snaps) == snaps and list(s._bounds) == bounds and list(s._inputs) == inputs


def test_a_poke_in_the_middle_of_an_instruction_is_replayed_at_its_microstep(snapshot):
    s = fresh(snapshot)
    src = ('        ORG $0100\nSTART   LDAA $0300\n        STAA $0301\n        BRA START\n')
    assert json.loads(s.assemble(src))['ok']
    s.load_and_run()
    s.pause()
    s.step()
    for _ in range(3):
        s.microstep()                               # inside the next instruction
    assert s.m.step_ctr != 0
    states = []
    s.poke(0x0300, 0x5A)                            # between two microsteps of the instruction
    for _ in range(40):
        states.append(machine_state(s))
        s.microstep()
    assert s.edits == 1
    for want in reversed(states):                   # every state on the way back is as it was
        s.micro_back()
        assert machine_state(s) == want
    assert s.edits == 1                             # replays are not new edits
