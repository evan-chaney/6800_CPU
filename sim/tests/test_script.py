"""Typed input that waits for output (SerialScript / board6800 --script), and monitor sessions
in lockstep: programs loaded with the monitor's L command, as on the board."""
import os

from conftest import needs_reference
from sim6800 import paths
from sim6800.core.memory import Memory
from sim6800.core.run import SerialScript
from sim6800.harness.lockstep import (Lockstep, load_program, monitor_load_script,
                                      monitor_start)
from sim6800.loaders.asm import Program

EX = os.path.join(paths.REPO, 'examples')


def test_text_form_roundtrip():
    s = SerialScript([(b'>', b'L'), (b'L', b'S1\r\n\x05\\'), (b'', b'G0100\r')])
    assert SerialScript.from_text(s.to_text()).steps == s.steps


def test_waits_for_output_and_an_empty_rx_queue():
    mem = Memory()
    s = SerialScript([(b'>', b'D'), (b'>', b'M')])
    s.poll(mem)
    assert not mem.rx_queue                       # no prompt yet
    s.output(b'\r\n\x05>')                        # ENQ is a bridge byte, not output
    s.poll(mem)
    assert bytes(mem.rx_queue) == b'D'
    s.output(b'D\r\n>')
    s.poll(mem)
    assert bytes(mem.rx_queue) == b'D'            # waits until RX has been read
    mem.rx_queue.clear()
    s.poll(mem)
    assert bytes(mem.rx_queue) == b'M' and s.done


def monitor_session(name, defines=None, n=60000, nmi=()):
    prog = load_program(os.path.join(EX, name), defines)
    ls = Lockstep(Program('none', {}, {}), reset='ideal', rom=paths.BOOT_BIN,
                  start=monitor_start(), script=monitor_load_script(prog), max_instr=n,
                  nmi=list(nmi))
    res = ls.run()
    assert res.ok, res.report
    return ls.m, bytes(ls.m.mem.tx_log).decode('latin-1')


@needs_reference
def test_count_loaded_with_L_in_lockstep():
    m, text = monitor_session('1_count.asm', {'DELAY': 1}, n=40000)
    assert 'LOADED, ERRORS=00 START=0100' in text and '>G0100' in text
    h = m.mem.display.history
    assert h[:2] == [0x01, 0xFF]                  # the loader: record address, then done
    assert h[2:12] == [0, 1, 2, 3, 4, 5, 6, 7, 8, 9]


@needs_reference
def test_button_loaded_with_L_in_lockstep():
    # exactly ten presses: an 11th would go through the monitor's NMI vector, which is unset
    # here (POST skipped)
    m, text = monitor_session('3_button.asm', n=60000, nmi=range(30000, 50000, 2000))
    assert 'ERRORS=00' in text and text.count('INTERRUPT!') == 10 and 'DONE' in text
    assert m.mem.display.history[-1] == 0x10
