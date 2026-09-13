"""JSON Schema export. The generated files feed frontend types and LLM structured output."""

import json
from pathlib import Path
from typing import Any, Final

from pydantic import BaseModel

from contextbridge_core.schema.content import ContextContent
from contextbridge_core.schema.extraction import ExtractionResult
from contextbridge_core.schema.live import ProjectContext
from contextbridge_core.schema.package import ContextPackage
from contextbridge_core.schema.snapshot import ContextSnapshot

JSON_SCHEMA_DIALECT: Final = "https://json-schema.org/draft/2020-12/schema"

SCHEMA_MODELS: Final[dict[str, type[BaseModel]]] = {
    "context-content": ContextContent,
    "context-snapshot": ContextSnapshot,
    "project-context": ProjectContext,
    "extraction-result": ExtractionResult,
    "context-package": ContextPackage,
}


def build_json_schema(model: type[BaseModel]) -> dict[str, Any]:
    return {"$schema": JSON_SCHEMA_DIALECT, **model.model_json_schema(mode="validation")}


def export_json_schemas(out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for name, model in SCHEMA_MODELS.items():
        path = out_dir / f"{name}.schema.json"
        path.write_text(
            json.dumps(build_json_schema(model), indent=2, sort_keys=True, ensure_ascii=False)
            + "\n",
            encoding="utf-8",
        )
        written.append(path)
    return written
