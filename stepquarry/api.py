from dataclasses import dataclass
from enum import StrEnum
from math import isfinite
from typing import Callable


class Effect(StrEnum):
    PURE = "pure"
    READ_ONLY = "read_only"
    IDEMPOTENT = "idempotent"
    NON_IDEMPOTENT = "non_idempotent"


class Retryable(Exception):
    """A transient failure. Recovery still respects the tool's effect class."""


class Blocked(RuntimeError):
    """Approval or reconciliation is required."""


@dataclass(frozen=True)
class Policy:
    allowed_tools: tuple[str, ...] = ()
    approval_required: tuple[str, ...] = ()

    def __post_init__(self):
        for group in (self.allowed_tools, self.approval_required):
            if not isinstance(group, (list, tuple)) or not all(type(x) is str for x in group):
                raise ValueError("expected a list of tool names")


@dataclass(frozen=True)
class Budget:
    max_tool_calls: int = 100
    max_tokens: int = 100000
    max_cost_micros: int = 1000000
    max_duration_seconds: int = 300

    def __post_init__(self):
        if any(type(n) is not int or not 0 <= n <= 10**12 for n in vars(self).values()):
            raise ValueError("budgets must be nonnegative integers")


@dataclass(frozen=True)
class RuntimeConfig:
    storage: str = "sqlite:///stepquarry.db"
    max_workers: int = 4
    max_pending_tasks: int = 1000


@dataclass(frozen=True)
class Call:
    run_id: str
    step_id: str
    idempotency_key: str
    attempt: int


@dataclass(frozen=True)
class Tool:
    fn: Callable
    name: str
    effect: Effect
    timeout: float
    max_attempts: int
    tokens: int
    cost_micros: int
    process: bool
    version: str


def tool(*, name=None, effect=Effect.NON_IDEMPOTENT, timeout=30, max_attempts=1,
         tokens=0, cost_micros=0, process=False, version="1"):
    if not isfinite(timeout) or timeout <= 0 or not 1 <= max_attempts <= 100:
        raise ValueError("invalid timeout or attempt limit")
    if type(max_attempts) is not int or any(type(n) is not int or n < 0
                                            for n in (tokens, cost_micros)):
        raise ValueError("expected integer limits")
    return lambda fn: Tool(fn, name or fn.__name__, Effect(effect), timeout,
                           max_attempts, tokens, cost_micros, process, version)


def workflow(*, name, version="1"):
    def decorate(fn):
        fn.identity = (name, str(version))
        return fn
    return decorate
