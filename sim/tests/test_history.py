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
