"""A batch's budget, shared by its builds (stage 4, Batches).

Every unit a build reserves is reserved against the batch too, in-flight calls included, so
the builds together never reserve more than ``budget_units`` (a call that would not fit is
not made, ruling H-08). The split is fair (ruling H-10): each build is first granted an
even share (at most a build's own 80 units), so every build can make its domain search and
some reads before any build can spend a large share; a build that needs more takes it
from what no build has been granted; a build that ends gives back what it did not use.
"""
from __future__ import annotations

BUILD_UNITS = 80  # a build's own limit (spec §9), which no grant exceeds


class BudgetPool:
    def __init__(self, units: int, builds: int) -> None:
        self.units = units
        self._share = min(BUILD_UNITS, units // builds) if builds else 0
        self._granted: dict[str, int] = {}
        self._used: dict[str, int] = {}  # reserved or spent, per build

    def join(self, build: str) -> None:
        self._granted[build] = self._share
        self._used[build] = 0

    def _free(self) -> int:
        return self.units - sum(self._granted.values())

    def available(self, build: str) -> int:
        """Units the build may still reserve: the rest of its grant and what is free."""
        return max(0, self._granted[build] - self._used[build]) + self._free()

    def can_afford(self, build: str, cost: int) -> bool:
        need = self._used[build] + cost - self._granted[build]
        return need <= 0 or need <= self._free()

    def reserve(self, build: str, cost: int) -> bool:
        need = self._used[build] + cost - self._granted[build]
        if need > 0:
            if need > self._free():
                return False
            self._granted[build] += need
        self._used[build] += cost
        return True

    def settle(self, build: str, cost: int, charged: bool) -> None:
        """A reservation ends: spent (charged) or given back to the build's grant."""
        if not charged:
            self._used[build] -= cost

    def charge_unreserved(self, build: str, cost: int) -> None:
        """Units billed with no reservation behind them (a fault, logged by the build's
        budget): counted as used all the same, so the batch's spend stays true."""
        self._used[build] += cost

    def finish(self, build: str) -> None:
        """The build has ended: what it was granted and did not use goes back."""
        self._granted[build] = self._used[build]
