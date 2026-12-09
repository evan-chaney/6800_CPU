"""pytest entry: build the RTL with Icarus Verilog and run the lockstep test per program."""
import glob
import os
import shutil

import pytest

# without cocotb 2.x or Icarus the module is skipped instead of failing collection
get_runner = pytest.importorskip('cocotb_tools.runner', reason='cocotb 2.x not installed').get_runner
pytestmark = pytest.mark.skipif(shutil.which('iverilog') is None, reason='iverilog not installed')

SIM = os.path.dirname(os.path.abspath(__file__))
FPGA = os.path.dirname(SIM)
REPO = os.path.dirname(FPGA)
RTL = os.path.join(FPGA, 'rtl')
MEM = os.path.join(FPGA, 'mem')
PROGRAMS = sorted(glob.glob(os.path.join(REPO, 'sim', 'programs', '*.asm')))
BUILD = os.path.join(SIM, 'build')


@pytest.fixture(scope='session')
def runner():
    r = get_runner('icarus')
    r.build(sources=[os.path.join(RTL, f) for f in
                     ('tb_core.v', 'cpu6800_core.v', 'step_timer.v', 'ucode_rom.v')],
            includes=[RTL], hdl_toplevel='tb_core', build_dir=BUILD,
            parameters={'INDEX_HEX': '"%s"' % os.path.join(MEM, 'ucode_index.hex'),
                        'WORDS_HEX': '"%s"' % os.path.join(MEM, 'ucode_words.hex')},
            build_args=['-g2012'], always=True, timescale=('1ns', '1ps'))
    return r


@pytest.mark.parametrize('program', PROGRAMS, ids=os.path.basename)
def test_core_lockstep(runner, program):
    max_records = os.environ.get('RTL_MAX_RECORDS', '1500')
    results = runner.test(hdl_toplevel='tb_core', test_module='cocotb_core', test_dir=SIM,
                          build_dir=BUILD,
                          extra_env={'PROGRAM': program, 'MAX_RECORDS': max_records,
                                     'PYTHONPATH': SIM})
    import xml.etree.ElementTree as ET
    tree = ET.parse(results)
    fails = [tc for tc in tree.iter('testcase')
             if tc.find('failure') is not None or tc.find('error') is not None]
    assert not fails, ET.tostring(fails[0], encoding='unicode')[:3000]
