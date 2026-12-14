"""Decode integer HTTP timings while keeping the archived field names stable."""

from dataclasses import dataclass
from functools import cache
from typing import Generic, Protocol, TypeVar


class Timeline(Protocol):
    """Specify the two batch-relative timestamps needed to measure delivery."""

    @property
    def start(self) -> int:
        """Return the request start in stopwatch ticks."""
        ...

    @property
    def response_start(self) -> int:
        """Return the end of the server measurement in stopwatch ticks."""
        ...


T = TypeVar("T", bound=Timeline)


@dataclass(frozen=True, slots=True)
class Sample(Generic[T]):
    """Combine a client duration with the corresponding server timeline."""

    total: int
    stage: T

    @property
    def delivery(self):
        """Return the HTTP time remaining after the server measurement."""
        return self.stage.start + self.total - self.stage.response_start


@cache
def wire_fields(cls):
    """Resolve protocol-specific JSON spellings in the compact array order."""
    aliases = dict(cls.wire_names)
    return tuple(aliases.get(key, key) for key in cls._fields)


def decode(cls, row):
    """Reject missing, extra or noninteger fields in named JSON and archived arrays."""
    try:
        if isinstance(row, dict):
            keys = wire_fields(cls)
            if len(row) != len(keys):
                raise ValueError("Invalid timing fields")
            row = [row[key] for key in keys]
        if not isinstance(row, (list, tuple)):
            raise TypeError("Expected an array or object")
        stage = cls(*row)
    except (KeyError, TypeError) as error:
        raise ValueError("Invalid timing fields") from error
    if any(type(value) is not int for value in stage):
        raise ValueError("Invalid timing fields")
    return stage
