"""Default locations of repository files the simulator reads."""
import os

SIM_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.dirname(SIM_DIR)
UCODE_DIR = os.path.join(REPO, '6800_microcode_bootrom', 'u6800')
UCODE_OUT = os.path.join(UCODE_DIR, 'out')
BOOT_BIN = os.path.join(UCODE_OUT, 'boot.bin')
ASM = os.path.join(UCODE_DIR, 'asm6800.py')
HEXSEG_JED = os.path.join(REPO, 'HEXSEG', 'hexseg.jed')
TOOLS_BIN = os.path.join(REPO, 'tools', 'build', 'bin')
BOARD6800 = os.path.join(TOOLS_BIN, 'board6800')
