from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class KnowledgeBase:
    config_parameters: list[dict[str, Any]]
    issues: list[dict[str, Any]]
    behavior_changes: list[dict[str, Any]]


def default_knowledge_path() -> Path:
    return Path(__file__).resolve().parent.parent / "knowledge" / "sample_kb.json"


def load_knowledge(path: Path | None = None) -> KnowledgeBase:
    source = path or default_knowledge_path()
    payload = json.loads(source.read_text(encoding="utf-8"))
    return KnowledgeBase(
        config_parameters=payload.get("config_parameters", []),
        issues=payload.get("issues", []),
        behavior_changes=payload.get("behavior_changes", []),
    )

