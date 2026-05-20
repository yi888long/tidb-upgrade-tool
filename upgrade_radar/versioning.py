from __future__ import annotations

from dataclasses import dataclass
from functools import total_ordering
import re
from typing import Iterable


@total_ordering
@dataclass(frozen=True)
class Version:
    major: int
    minor: int = 0
    patch: int = 0

    @classmethod
    def parse(cls, value: str | int | "Version") -> "Version":
        if isinstance(value, Version):
            return value
        text = str(value).strip()
        if not text:
            raise ValueError("empty version")
        text = text.removeprefix("v").removeprefix("V")
        text = text.split("-", 1)[0]
        parts = text.split(".")
        if len(parts) > 3:
            parts = parts[:3]
        numbers: list[int] = []
        for part in parts:
            if part.lower() == "x":
                numbers.append(0)
                continue
            match = re.match(r"^(\d+)", part)
            if not match:
                raise ValueError(f"invalid version: {value!r}")
            numbers.append(int(match.group(1)))
        while len(numbers) < 3:
            numbers.append(0)
        return cls(numbers[0], numbers[1], numbers[2])

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, Version):
            other = Version.parse(str(other))
        return self.as_tuple() < other.as_tuple()

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Version):
            try:
                other = Version.parse(str(other))
            except ValueError:
                return False
        return self.as_tuple() == other.as_tuple()

    def as_tuple(self) -> tuple[int, int, int]:
        return self.major, self.minor, self.patch

    def __str__(self) -> str:
        return f"v{self.major}.{self.minor}.{self.patch}"


def satisfies(version: str | Version, spec: str | None) -> bool:
    """Return whether a version satisfies a small semver constraint language.

    Supported examples:
    - ">=6.5.0 <6.5.3"
    - ">=7.1.0"
    - "6.5.x"
    - "*"
    """

    if spec is None:
        return True
    text = spec.strip()
    if not text or text == "*":
        return True

    parsed = Version.parse(version)
    tokens = [item for item in re.split(r"[\s,]+", text) if item]
    return all(_satisfies_token(parsed, token) for token in tokens)


def satisfies_any(version: str | Version, specs: str | Iterable[str] | None) -> bool:
    if specs is None:
        return True
    if isinstance(specs, str):
        return satisfies(version, specs)
    return any(satisfies(version, spec) for spec in specs)


def crossed(current: str | Version, target: str | Version, changed_at: str | Version) -> bool:
    current_v = Version.parse(current)
    target_v = Version.parse(target)
    changed_v = Version.parse(changed_at)
    if current_v < target_v:
        return current_v < changed_v <= target_v
    if current_v > target_v:
        return target_v <= changed_v < current_v
    return False


def _satisfies_token(version: Version, token: str) -> bool:
    match = re.match(r"^(>=|<=|>|<|==|=|!=)?(.+)$", token)
    if not match:
        raise ValueError(f"invalid constraint token: {token!r}")
    op = match.group(1) or "=="
    version_text = match.group(2).strip()

    if version_text == "*":
        return True

    if version_text.lower().endswith(".x"):
        return _matches_wildcard(version, version_text)

    expected = Version.parse(version_text)
    if op in ("=", "=="):
        return version == expected
    if op == "!=":
        return version != expected
    if op == ">=":
        return version >= expected
    if op == "<=":
        return version <= expected
    if op == ">":
        return version > expected
    if op == "<":
        return version < expected
    raise ValueError(f"unsupported constraint operator: {op!r}")


def _matches_wildcard(version: Version, text: str) -> bool:
    clean = text.removeprefix("v").removeprefix("V")
    parts = clean.split(".")
    if len(parts) == 2 and parts[1].lower() == "x":
        return version.major == int(parts[0])
    if len(parts) == 3 and parts[2].lower() == "x":
        return version.major == int(parts[0]) and version.minor == int(parts[1])
    raise ValueError(f"unsupported wildcard version: {text!r}")

