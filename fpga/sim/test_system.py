"""The whole FPGA design (cpu6800_fpga.v) under Verilator, with a serial terminal (sys_tb.cpp):
power-on POST and the monitor prompt, a monitor command, a program loaded with L and run."""
import os
import shutil
import subprocess
import sys

import pytest

SIM = os.path.dirname(os.path.abspath(__file__))
FPGA = os.path.dirname(SIM)
REPO = os.path.dirname(FPGA)
RTL = os.path.join(FPGA, 'rtl')
MEM = os.path.join(FPGA, 'mem')
BUILD = os.path.join(SIM, 'build', 'verilator')
sys.path.insert(0, os.path.join(REPO, 'sim'))

needs_verilator = pytest.mark.skipif(shutil.which('verilator') is None,
                                     reason='verilator not installed')


@pytest.fixture(scope='module')
def sys_tb():
    # fast settings for simulation: 8 clocks per microstep, 16 clocks per UART bit
    cmd = ['verilator', '--cc', '--exe', '--build', '-O2', '-Wno-fatal', '-Wno-lint',
           '-Wno-style', '-I' + RTL, '-Mdir', BUILD, '--top-module', 'cpu6800_fpga',
           '-GCLK_HZ=1600000', '-GBAUD=100000', '-GCLKS_SLOW=8', '-GCLKS_FAST=8',
           '-GDEBOUNCE=4',
           f'-GINDEX_HEX="{MEM}/ucode_index.hex"', f'-GWORDS_HEX="{MEM}/ucode_words.hex"',
           f'-GBOOT_HEX="{MEM}/boot_rom.hex"'] + \
        [os.path.join(RTL, f) for f in ('cpu6800_fpga.v', 'cpu6800_core.v', 'step_timer2.v',
                                         'ucode_rom.v', 'uart.v', 'rx_fifo.v')] + \
        [os.path.join(SIM, 'sys_tb.cpp'), '-o', 'sys_tb']
    r = subprocess.run(cmd, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-3000:]
    return os.path.join(BUILD, 'sys_tb')


@needs_verilator
@pytest.mark.parametrize('name,defines,values', [
    ('1_count.asm', {'DELAY': 1}, '00,01,02,03,04,05,06,07,08,09,10,11,12'),
    ('2_fibonacci.asm', {'DELAY': 1}, '01,02,03,05,08,0D,15,22,37,59,90,E9'),
])
def test_power_on_monitor_and_program(sys_tb, tmp_path, name, defines, values):
    from sim6800.loaders.asm import assemble
    s19 = tmp_path / 'prog.s19'
    s19.write_text(assemble(os.path.join(REPO, 'examples', name), defines).srec())
    r = subprocess.run([sys_tb, str(s19), values], capture_output=True, text=True, timeout=600)
    assert r.returncode == 0 and 'PASS' in r.stdout, r.stdout[-4000:]
