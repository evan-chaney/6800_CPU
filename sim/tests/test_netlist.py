"""Schematic facts the simulator depends on, re-checked from the KiCad files (sim/tools/kinet.py).

If one of these fails, the schematic changed: the model (and DISCREPANCIES.md) needs a look."""
import os
import sys

import pytest

from sim6800 import paths

sys.path.insert(0, os.path.join(paths.SIM_DIR, 'tools'))


@pytest.fixture(scope='module')
def net():
    import kinet
    n = kinet.netlist(os.path.join(paths.REPO, 'hardware', 'cpu-board', '6800_CPU.kicad_sch'))
    pin2net = {(r, p): nm for nm, d in n['nets'].items() for r, p in d['pins']}
    return n['components'], n['nets'], pin2net


def test_parts_and_sheets(net):
    comps, _, _ = net
    for ref, value, sheet in [('U28', '74HCT574', '/ALU/ALU_output'),
                              ('U7', '74HCT299', '/ALU/ALU_shift_rotate'),
                              ('U107', None, None), ('U108', None, None)]:
        assert ref in comps
        if value:
            assert comps[ref]['value'] == value and comps[ref]['sheet'] == sheet


def test_d01_mar_readback_taps_the_mux(net):
    _, nets, pin2net = net
    # U60 (MAR low byte to the bus) A input is on the mux output, the MAR register's D input
    n = pin2net[('U60', '2')]
    assert ('U_REG_MAR_1', '3') in nets[n]['pins']


def test_d14_pc_load_byte_select(net):
    _, nets, pin2net = net
    assert pin2net[('U84', '10')] == 'CTRL_BYTE_SEL'


def test_display_latch_clock(net):
    _, nets, pin2net = net
    # U96 CP = NOR(CLOCK, DISPLAY_WR) (U15C); DISPLAY_WR = IO_DISPLAY | WE-clocked (U95D)
    assert pin2net[('U15', '9')] == 'DISPLAY_WR' and pin2net[('U95', '11')] == 'DISPLAY_WR'
    assert ('U96', '11') in nets[pin2net[('U15', '10')]]['pins']


def test_nmi_input_has_the_rc_and_schmitt(net):
    _, nets, _ = net
    pins = set(map(tuple, nets['NMI']['pins']))
    assert {('C22', '1'), ('R48', '2'), ('U70', '1')} <= pins


def test_gal_to_led_wiring_matches_the_display_model(net):
    """display.py's GAL pin -> SA56-11 pin table, for both digits, through the resistors."""
    from sim6800.core.display import GAL_PIN_TO_LED_PIN
    comps, nets, pin2net = net
    for gal, led in (('U107', 'LED1'), ('U108', 'LED2')):
        for gal_pin, led_pin in GAL_PIN_TO_LED_PIN.items():
            a = pin2net[(gal, str(gal_pin))]
            res = [r for r, p in nets[a]['pins'] if r.startswith('R')]
            assert len(res) == 1, (gal, gal_pin, nets[a]['pins'])
            r = res[0]
            other = '1' if (r, '2') in map(tuple, nets[a]['pins']) else '2'
            assert (led, str(led_pin)) in map(tuple, nets[pin2net[(r, other)]]['pins'])


def test_bus_pullups(net):
    _, nets, pin2net = net
    # R6-R13 pull the data bus up: a floating bus reads $FF
    for r in ('R6', 'R7', 'R8', 'R9', 'R10', 'R11', 'R12', 'R13'):
        nets_r = {pin2net.get((r, '1')), pin2net.get((r, '2'))}
        assert any(n and (n.startswith('DATA_') or n == 'ALU_N') for n in nets_r), (r, nets_r)
