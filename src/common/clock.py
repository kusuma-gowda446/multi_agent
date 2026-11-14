"""Injected Clock and IdFactory protocols and deterministic implementations for replay.

Docs: docs/INTERFACES.md section 1 rule 4.
"""

import uuid
from datetime import UTC, datetime
from typing import Protocol


class Clock(Protocol):
    """Protocol for time injection."""

    def now(self) -> datetime:
        """Return the current datetime."""
        ...

    def iso_now(self) -> str:
        """Return current timestamp in ISO 8601 format."""
        ...


class IdFactory(Protocol):
    """Protocol for unique ID generation."""

    def new_id(self, prefix: str) -> str:
        """Generate a unique ID with the specified prefix."""
        ...


class SystemClock:
    """Production clock using system UTC time."""

    def now(self) -> datetime:
        return datetime.now(UTC)

    def iso_now(self) -> str:
        return self.now().isoformat()


class FixedClock:
    """Deterministic fixed clock for testing and exact run replay."""

    def __init__(self, fixed_time: datetime | str = "2026-11-14T10:00:00Z"):
        if isinstance(fixed_time, str):
            if fixed_time.endswith("Z"):
                fixed_time = fixed_time[:-1] + "+00:00"
            self._time = datetime.fromisoformat(fixed_time)
        else:
            self._time = fixed_time

    def now(self) -> datetime:
        return self._time

    def iso_now(self) -> str:
        return self._time.isoformat()

    def advance_seconds(self, seconds: float) -> None:
        from datetime import timedelta

        self._time += timedelta(seconds=seconds)


class UuidFactory:
    """Standard UUID generator."""

    def new_id(self, prefix: str) -> str:
        return f"{prefix}-{uuid.uuid4().hex[:8]}"


class SequentialIdFactory:
    """Deterministic sequential counter for repeatable test assertions."""

    def __init__(self, start: int = 1):
        self._counters: dict[str, int] = {}
        self._default_start = start

    def new_id(self, prefix: str) -> str:
        count = self._counters.get(prefix, self._default_start)
        self._counters[prefix] = count + 1
        return f"{prefix}-{count:04d}"
