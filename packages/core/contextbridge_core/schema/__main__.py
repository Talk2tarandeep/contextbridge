"""Schema command line tool.

python -m contextbridge_core.schema validate content  path/to/content.json
python -m contextbridge_core.schema validate package  path/to/export.contextbridge.json
python -m contextbridge_core.schema export --out packages/core/schemas
"""

import argparse
import sys
from pathlib import Path
from typing import Final

from pydantic import BaseModel, ValidationError

from contextbridge_core.schema.canonical import content_hash
from contextbridge_core.schema.content import ContextContent
from contextbridge_core.schema.export import export_json_schemas
from contextbridge_core.schema.extraction import ExtractionResult
from contextbridge_core.schema.io import PayloadError, describe_validation_error, load_json_limited
from contextbridge_core.schema.live import ProjectContext
from contextbridge_core.schema.package import ContextPackage
from contextbridge_core.schema.snapshot import ContextSnapshot

KINDS: Final[dict[str, type[BaseModel]]] = {
    "content": ContextContent,
    "snapshot": ContextSnapshot,
    "project-context": ProjectContext,
    "extraction": ExtractionResult,
    "package": ContextPackage,
}


def _content_of(model: BaseModel) -> ContextContent | None:
    if isinstance(model, ContextContent):
        return model
    content = getattr(model, "content", None)
    return content if isinstance(content, ContextContent) else None


def _validate(kind: str, path: Path) -> int:
    model_type = KINDS[kind]
    try:
        data = load_json_limited(path.read_bytes())
        model = model_type.model_validate(data)
    except FileNotFoundError:
        print(f"✗ File not found: {path}", file=sys.stderr)
        return 1
    except PayloadError as exc:
        print(f"✗ {path}: {exc}", file=sys.stderr)
        return 1
    except ValidationError as exc:
        problems = describe_validation_error(exc)
        noun = "problem" if len(problems) == 1 else "problems"
        print(
            f"✗ {path} is not a valid {model_type.__name__} ({len(problems)} {noun}):",
            file=sys.stderr,
        )
        for line in problems:
            print(f"  - {line}", file=sys.stderr)
        return 1

    print(f"✓ {path} is a valid {model_type.__name__}")
    content = _content_of(model)
    if content is not None:
        print(f"  items: {content.item_count()}")
        print(f"  content_hash: {content_hash(content)}")
    if isinstance(model, ExtractionResult):
        print(f"  candidates: {model.candidate_count()}")
    return 0


def _export(out_dir: Path) -> int:
    for path in export_json_schemas(out_dir):
        print(f"✓ wrote {path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m contextbridge_core.schema",
        description="Validate ContextBridge JSON files and export JSON Schemas.",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    validate = commands.add_parser("validate", help="validate a JSON file against a schema")
    validate.add_argument("kind", choices=sorted(KINDS))
    validate.add_argument("path", type=Path)

    export = commands.add_parser("export", help="write JSON Schema files")
    export.add_argument("--out", type=Path, default=Path("schemas"), help="output directory")

    args = parser.parse_args(argv)
    if args.command == "validate":
        return _validate(args.kind, args.path)
    return _export(args.out)


if __name__ == "__main__":
    sys.exit(main())
