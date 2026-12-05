"""Per-microstep trace record."""
from dataclasses import dataclass, field, asdict


@dataclass
class StepRecord:
    index: int                 # microstep number since reset
    addr: int                  # ROM address
    block: int                 # ROM address >> 5 (IR | INT_TAKING << 1)
    step: int                  # step counter
    raw: str                   # control word, ROM0..ROM5 as hex
    signals: list              # asserted signal names (schematic names)
    fields: dict               # decoded fields
    bus_a: object              # bus value in the first half (None = not driven)
    bus_b: object              # bus value in the second half
    driver: object             # bus source name or None
    regs: dict                 # registers after the step
    ccr: str                   # 'HINZVC' style, after the step
    mem: list = field(default_factory=list)      # [(kind, addr, value)]: r / w / events
    issues: list = field(default_factory=list)   # warnings (errors raise unless lenient)
    uend: bool = False
    partial: bool = False      # phase B and boundary only (first step after reset, or resuming a halt)
    halted: bool = False       # HALT set at the mid-step edge: the clock stopped

    def to_dict(self):
        return asdict(self)

    def format(self):
        def h(v):
            return '--' if v is None else f'{v:02X}'
        r = self.regs
        mem = ' '.join(f'{k}[{a:04X}]={v:02X}' for k, a, v in self.mem)
        return (f'{self.index:6d} ${self.addr:04X} b{self.block:02X}.{self.step:02d} {self.raw} '
                f'bus {h(self.bus_a)}/{h(self.bus_b)} {str(self.driver or "-"):5s} '
                f'PC={r["pc"]:04X} A={r["a"]:02X} B={r["b"]:02X} X={r["x"]:04X} '
                f'SP={r["sp"]:04X} MAR={r["mar"]:04X} T={r["temp"]:02X} R={r["r"]:02X} '
                f'{self.ccr}  {" ".join(self.signals)}'
                + (f'  {mem}' if mem else '')
                + (f'  !{"; ".join(self.issues)}' if self.issues else ''))
