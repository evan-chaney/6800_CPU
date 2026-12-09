"""rx_fifo.v under Icarus Verilog (fifo_tb.v): ACK and UART byte in the same cycle, overflow,
reset."""
import os
import shutil
import subprocess

import pytest

SIM = os.path.dirname(os.path.abspath(__file__))
RTL = os.path.join(os.path.dirname(SIM), 'rtl')


@pytest.mark.skipif(shutil.which('iverilog') is None, reason='iverilog not installed')
def test_rx_fifo(tmp_path):
    out = str(tmp_path / 'fifo.vvp')
    r = subprocess.run(['iverilog', '-g2012', '-o', out, os.path.join(SIM, 'fifo_tb.v'),
                        os.path.join(RTL, 'rx_fifo.v')], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    r = subprocess.run(['vvp', out], capture_output=True, text=True)
    assert 'PASS' in r.stdout and 'FAIL' not in r.stdout, r.stdout


@pytest.mark.skipif(shutil.which('iverilog') is None, reason='iverilog not installed')
def test_boardtest_echoes_back_to_back_bytes(tmp_path):
    out = str(tmp_path / 'bt.vvp')
    bt = os.path.join(os.path.dirname(SIM), 'boardtest', 'boardtest.v')
    r = subprocess.run(['iverilog', '-g2012', '-o', out, os.path.join(SIM, 'boardtest_tb.v'), bt,
                        os.path.join(RTL, 'uart.v')], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    r = subprocess.run(['vvp', out], capture_output=True, text=True)
    assert 'PASS' in r.stdout and 'FAIL' not in r.stdout, r.stdout
