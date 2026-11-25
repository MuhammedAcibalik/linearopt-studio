"""K research work counters: deterministic work ceilings plus cooperative wall deadline."""
from dataclasses import dataclass
import time

class Stop(Exception): pass

@dataclass(slots=True)
class Budget:
    end: float
    limit: int
    work: int = 0
    def tick(self, n=1):
        if self.work+n>self.limit: raise Stop('work_limit')
        if time.monotonic()>=self.end: raise Stop('deadline')
        self.work+=n
