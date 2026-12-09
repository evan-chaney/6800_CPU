import os
import shutil
import sys

import pytest

SIM = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if SIM not in sys.path:
    sys.path.insert(0, SIM)

from sim6800 import paths  # noqa: E402


@pytest.fixture(scope='session')
def microcode():
    from sim6800.core.microcode import Microcode
    d = os.environ.get('SIM6800_UCODE')       # other images, e.g. a microcode prototype
    return Microcode.from_dir(d) if d else Microcode.from_dir()


@pytest.fixture
def machine(microcode):
    from sim6800.core.machine import Machine
    return Machine(microcode)


def have_reference():
    return os.path.exists(paths.BOARD6800)


needs_reference = pytest.mark.skipif(not have_reference(),
                                     reason='reference emulator not built (tools/setup.sh)')
needs_as6800 = pytest.mark.skipif(not os.path.exists(os.path.join(paths.TOOLS_BIN, 'as6800')),
                                  reason='as6800 not built (tools/setup.sh)')
