"""Generated files are current, and the FPGA memory map with its boot ROM passes POST in the
Python model (8 KB RAM at $0000, 1 KB at $7C00, boot.asm assembled with RAMEND=$2000)."""
import os
import subprocess
import sys

SIM = os.path.dirname(os.path.abspath(__file__))
FPGA = os.path.dirname(SIM)
REPO = os.path.dirname(FPGA)
sys.path.insert(0, os.path.join(REPO, 'sim'))


def test_generated_files_are_up_to_date():
    r = subprocess.run([sys.executable, os.path.join(FPGA, 'tools', 'gen_mem.py'), '--check'],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_microcode_index_and_table_expand_to_the_rom_images():
    idx = [int(l, 16) for l in open(os.path.join(FPGA, 'mem', 'ucode_index.hex'))]
    words = [int(l, 16) for l in open(os.path.join(FPGA, 'mem', 'ucode_words.hex'))]
    out = os.path.join(REPO, '6800_microcode_bootrom', 'u6800', 'out')
    for rom in range(6):
        img = open(os.path.join(out, f'ucode_rom{rom}.bin'), 'rb').read()
        assert bytes((words[i] >> (8 * rom)) & 0xFF for i in idx) == img, f'ROM{rom}'


def test_fpga_boot_rom_reaches_the_monitor():
    from sim6800.core.machine import Machine
    from sim6800.core.memory import Memory
    from sim6800.core.run import Runner
    rom = bytes(int(l, 16) for l in open(os.path.join(FPGA, 'mem', 'boot_rom.hex')))
    m = Machine(memory=Memory(layout='fpga'))
    m.fast = True
    m.mem.load_rom_image(rom)
    m.reset()
    r = Runner(m)
    for _ in range(400_000):
        r.record()
        if bytes(m.mem.tx_log).endswith(b'\r\n>'):
            break
    assert bytes(m.mem.tx_log).endswith(b'MONITOR 1.0  (? = help)\r\n>')
    assert m.mem.display.history == [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 0xFF]
