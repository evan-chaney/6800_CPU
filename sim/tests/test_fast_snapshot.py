"""Fast mode (slim step records) and snapshots must not change what the machine does."""
import json
import os

from sim6800 import paths
from sim6800.core.machine import Machine
from sim6800.core.run import Runner, Stimuli
from sim6800.harness.lockstep import apply_start, go_start, load_program


def machine(microcode, fast):
    m = Machine(microcode)
    m.fast = fast
    m.mem.load_rom_image(open(paths.BOOT_BIN, 'rb').read())
    for a, b in load_program(os.path.join(paths.REPO, 'examples', '3_button.asm')).mem.items():
        m.mem.load(a, [b])
    m.reset_ideal()
    apply_start(m, go_start(0x100))
    return m


def test_fast_mode_is_equivalent(microcode):
    out = []
    for fast in (False, True):
        m = machine(microcode, fast)
        r = Runner(m, Stimuli(nmi=range(500, 6000, 500)))
        for _ in range(4000):
            try:
                r.record()
            except Exception:
                break
        snap = m.snapshot()
        out.append(snap)
    assert out[0] == out[1]


def test_snapshot_roundtrip_continues_identically(microcode):
    a = machine(microcode, True)
    ra = Runner(a, Stimuli(nmi=range(700, 30000, 700)))
    for _ in range(300):
        ra.record()
    snap = json.loads(json.dumps(a.snapshot()))
    b = Machine(microcode)
    b.fast = True
    b.restore(snap)
    rb = Runner(b, Stimuli())
    rb.k = ra.k
    rb.stim = Stimuli(nmi=[k for k, _ in ra.stim.events])
    for _ in range(1200):
        ra.record()
        rb.record()
    assert a.snapshot() == b.snapshot()
