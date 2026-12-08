"""Job-local continuity for the integer covering model used by column generation."""

from dataclasses import dataclass
from math import isfinite
from time import monotonic

from . import exact_plan_guard as guard

MAX_EXACT_INTEGER = 2**53
INTEGER_TOLERANCE = 1e-6
FEATURES = frozenset(("warm", "allocate", "reuse", "support"))


@dataclass(slots=True)
class CoveringIncumbent:
    problem: dict
    objective: str
    rows: tuple


@dataclass(slots=True)
class BuiltMaster:
    problem: dict
    objective: str
    columns: tuple
    solver: object


@dataclass(slots=True)
class MasterTransition:
    previous: CoveringIncumbent | None = None
    output: CoveringIncumbent | None = None
    warm: bool = True
    keep_model: bool = False
    reusable: BuiltMaster | None = None


def read_native(problem, objective, columns, values):
    """Accept native integer variables within the pinned solver tolerance."""
    if len(columns) != len(values):
        return None
    rows = []
    for (stock, counts), value in zip(columns, values, strict=True):
        if not isfinite(value) or value < -INTEGER_TOLERANCE or value > MAX_EXACT_INTEGER:
            return None
        integer = round(value)
        if abs(integer - value) > INTEGER_TOLERANCE:
            return None
        if integer:
            rows.append((stock, counts, integer))
    return CoveringIncumbent(problem, objective, tuple(rows))


def _fit(problem, objective, columns, candidate, deadline):
    if not candidate.rows:
        return None, "absent"
    if candidate.problem is not problem or candidate.objective != objective:
        return None, "model_mismatch"
    if monotonic() >= deadline:
        return None, "deadline"
    parts, stocks = problem["parts"], problem["stocks"]
    if len(columns) * len(parts) > guard.MAX_DENSE_CELLS:
        return None, "representation_limit"
    index = {column: i for i, column in enumerate(columns)}
    if len(index) != len(columns):
        return None, "duplicate_column"
    offered, stock_used = [0] * len(parts), [0] * len(stocks)
    values = [0] * len(columns)
    max_pieces = problem["constraints"].get("max_pieces_per_pattern")
    for stock, pattern, quantity in candidate.rows:
        if monotonic() >= deadline:
            return None, "deadline"
        if (type(stock) is not int or not 0 <= stock < len(stocks) or type(pattern) is not tuple
                or len(pattern) != len(parts) or type(quantity) is not int or not 0 < quantity <= MAX_EXACT_INTEGER):
            return None, "representation_limit"
        i = index.get((stock, pattern))
        if i is None:
            return None, "missing_column"
        if values[i]:
            return None, "duplicate_column"
        item = stocks[stock]
        stock_used[stock] += quantity
        if item["avail"] is not None and stock_used[stock] > item["avail"]:
            return None, "stock_quota"
        load = pieces = 0
        for j, count in enumerate(pattern):
            if type(count) is not int or not 0 <= count <= MAX_EXACT_INTEGER:
                return None, "invalid_coefficient"
            if count:
                if parts[j]["material"] != item["material"]:
                    return None, "incompatible_material"
                load += parts[j]["w"] * count
                pieces += count
                offered[j] += count * quantity
                if offered[j] > MAX_EXACT_INTEGER:
                    return None, "representation_limit"
        if not pieces or load > item["C"] or (max_pieces is not None and pieces > max_pieces):
            return None, "invalid_coefficient"
        values[i] = quantity
    if monotonic() >= deadline:
        return None, "deadline"
    if any(have < part["d"] for have, part in zip(offered, parts, strict=True)):
        return None, "uncovered_demand"
    return values, "ready"


def missing_warm_columns(problem, columns, candidate_plan, deadline, max_add=512):
    """Return missing checked (stock, pattern) columns from a physical warm-start candidate."""
    if not candidate_plan or monotonic() >= deadline:
        return ()
    parts = problem["parts"]
    try:
        checked = guard.check(problem, candidate_plan, deadline)
    except (guard.PlanStop, MemoryError):
        return ()
    if checked is None:
        return ()
    present = set(columns)
    additions = []
    for stock, pattern, _ in checked.plan:
        col = (stock, tuple(pattern))
        if col not in present:
            present.add(col)
            additions.append(col)
    if not additions or len(additions) > max_add:
        return ()
    if (len(columns) + len(additions)) * len(parts) > guard.MAX_DENSE_CELLS:
        return ()
    return tuple(additions)


def prepare_start(problem, objective, columns, previous, physical, deadline):
    """Prefer the exact raw covering variables, or independently check a physical hint."""
    if previous is not None:
        values, reason = _fit(problem, objective, columns, previous, deadline)
        return values, reason, "covering"
    if not physical:
        return None, "absent", "none"
    try:
        checked = guard.check(problem, physical, deadline)
    except guard.PlanStop as error:
        reason = "deadline" if str(error) == "search_time_limit" else "representation_limit"
        return None, reason, "physical"
    if checked is None:
        return None, "invalid_physical", "physical"
    candidate = CoveringIncumbent(problem, objective, tuple(checked.plan))
    values, reason = _fit(problem, objective, columns, candidate, deadline)
    return values, reason, "physical"


class NativeStartObservation:
    """Record a native diagnostic flag without retaining native log text or costs."""

    def __init__(self, native):
        self.native = native
        self.confirmed = False

    def __enter__(self):
        self.native.setOptionValue("log_to_console", False)
        self.native.setOptionValue("output_flag", True)
        self.native.cbLogging.subscribe(self._line)
        return self

    def __exit__(self, *_):
        self.native.cbLogging.unsubscribe(self._line)
        self.native.setOptionValue("output_flag", False)

    def _line(self, event):
        if "MIP start solution is feasible" in event.message:
            self.confirmed = True
