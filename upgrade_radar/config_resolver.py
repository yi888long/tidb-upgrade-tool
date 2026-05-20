from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
from typing import Any

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover
    tomllib = None  # type: ignore[assignment]


EXPLICIT_SOURCES = {
    "config_file",
    "persisted_variable",
    "explicit_global_variable",
    "explicit_runtime_config",
}

OBSERVATION_PRIORITY = {
    "persisted_variable": 100,
    "explicit_global_variable": 95,
    "runtime_variable": 90,
    "explicit_runtime_config": 88,
    "runtime_config": 85,
    "show_config": 80,
    "config_file": 70,
}


@dataclass(frozen=True)
class ParameterObservation:
    component: str
    name: str
    value: Any
    source: str
    explicit: bool = False
    raw_name: str | None = None

    @property
    def canonical_name(self) -> str:
        return canonicalize_name(self.name)


@dataclass
class ResolvedObservation:
    current_value: Any | None = None
    current_source: str = "default"
    explicit_value: Any | None = None
    explicit_source: str | None = None
    matched_name: str | None = None

    @property
    def is_explicit(self) -> bool:
        return self.explicit_value is not None


@dataclass
class ClusterProfile:
    features: dict[str, bool] = field(default_factory=dict)
    observations: list[ParameterObservation] = field(default_factory=list)
    top_sql: list[dict[str, Any]] = field(default_factory=list)

    def resolve_parameter(self, parameter: dict[str, Any]) -> ResolvedObservation:
        component = str(parameter.get("component", "")).lower()
        aliases = [parameter["name"], *parameter.get("aliases", [])]
        names = {canonicalize_name(name) for name in aliases}

        matches = [
            item
            for item in self.observations
            if item.canonical_name in names
            and (item.component.lower() == component or item.component == "*" or component == "*")
        ]
        if not matches:
            return ResolvedObservation()

        best_current = max(matches, key=lambda item: OBSERVATION_PRIORITY.get(item.source, 0))
        explicit_matches = [item for item in matches if item.explicit or item.source in EXPLICIT_SOURCES]
        best_explicit = (
            max(explicit_matches, key=lambda item: OBSERVATION_PRIORITY.get(item.source, 0))
            if explicit_matches
            else None
        )
        return ResolvedObservation(
            current_value=best_current.value,
            current_source=best_current.source,
            explicit_value=best_explicit.value if best_explicit else None,
            explicit_source=best_explicit.source if best_explicit else None,
            matched_name=best_current.raw_name or best_current.name,
        )


def canonicalize_name(value: str) -> str:
    return str(value).strip().lower().replace("-", "_")


def load_cluster_profile(
    config_files: list[tuple[str, Path]] | None = None,
    profile_path: Path | None = None,
) -> ClusterProfile:
    profile = ClusterProfile()

    if profile_path:
        payload = json.loads(profile_path.read_text(encoding="utf-8"))
        apply_profile_payload(profile, payload)

    for component, path in config_files or []:
        profile.observations.extend(load_toml_observations(component, path))

    return profile


def profile_from_payload(payload: dict[str, Any]) -> ClusterProfile:
    profile = ClusterProfile()
    apply_profile_payload(profile, payload)
    return profile


def apply_profile_payload(profile: ClusterProfile, payload: dict[str, Any]) -> None:
    profile.features.update({key.lower(): bool(value) for key, value in payload.get("features", {}).items()})
    profile.top_sql.extend(_normalize_top_sql(payload.get("top_sql", [])))
    _load_runtime_observations(profile, payload)


def load_toml_observations(component: str, path: Path) -> list[ParameterObservation]:
    text = path.read_text(encoding="utf-8")
    return load_toml_observations_from_text(component, text)


def load_toml_observations_from_text(component: str, text: str) -> list[ParameterObservation]:
    payload = tomllib.loads(text) if tomllib is not None else _parse_basic_toml(text)
    return [
        ParameterObservation(
            component=component.lower(),
            name=name,
            value=value,
            source="config_file",
            explicit=True,
            raw_name=name,
        )
        for name, value in _flatten(payload).items()
    ]


def _flatten(value: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, item in value.items():
        path = f"{prefix}.{key}" if prefix else key
        if isinstance(item, dict):
            result.update(_flatten(item, path))
        else:
            result[path] = item
    return result


def _parse_basic_toml(text: str) -> dict[str, Any]:
    """A tiny TOML fallback for Python versions before 3.11.

    It supports the subset commonly needed by this MVP: section headers and
    scalar key/value pairs. For production-grade parsing, run with Python 3.11+
    or plug in a full TOML parser at the ingestion boundary.
    """

    root: dict[str, Any] = {}
    current = root
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip()
            current = root
            for part in section.split("."):
                current = current.setdefault(part.strip(), {})
            continue
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        current[key.strip()] = _parse_basic_toml_value(value.strip())
    return root


def _parse_basic_toml_value(value: str) -> Any:
    comment_index = value.find(" #")
    if comment_index >= 0:
        value = value[:comment_index].strip()
    if (value.startswith('"') and value.endswith('"')) or (value.startswith("'") and value.endswith("'")):
        return value[1:-1]
    lowered = value.lower()
    if lowered == "true":
        return True
    if lowered == "false":
        return False
    try:
        return int(value.replace("_", ""))
    except ValueError:
        pass
    try:
        return float(value.replace("_", ""))
    except ValueError:
        return value


def _load_runtime_observations(profile: ClusterProfile, payload: dict[str, Any]) -> None:
    persisted_names = _name_set(payload.get("persisted_variables", []))
    explicit_global_names = _name_set(payload.get("explicit_global_variables", []))

    for name, value in payload.get("global_variables", {}).items():
        canonical = canonicalize_name(name)
        if canonical in persisted_names:
            source = "persisted_variable"
            explicit = True
        elif canonical in explicit_global_names:
            source = "explicit_global_variable"
            explicit = True
        else:
            source = "runtime_variable"
            explicit = False
        profile.observations.append(
            ParameterObservation(
                component="tidb",
                name=name,
                value=value,
                source=source,
                explicit=explicit,
                raw_name=name,
            )
        )

    for item in payload.get("show_config", []):
        component = str(item.get("component") or item.get("type") or "*").lower()
        name = str(item["name"])
        explicit = bool(item.get("explicit", False))
        profile.observations.append(
            ParameterObservation(
                component=component,
                name=name,
                value=item.get("value"),
                source="explicit_runtime_config" if explicit else "runtime_config",
                explicit=explicit,
                raw_name=name,
            )
        )


def _name_set(value: Any) -> set[str]:
    if isinstance(value, dict):
        return {canonicalize_name(name) for name in value.keys()}
    if isinstance(value, list):
        return {canonicalize_name(name) for name in value}
    return set()


def _normalize_top_sql(value: Any) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    if not isinstance(value, list):
        return result
    for item in value:
        if isinstance(item, str):
            result.append({"sql": item})
        elif isinstance(item, dict):
            result.append(item)
    return result
