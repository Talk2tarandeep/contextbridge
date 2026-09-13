"""Single-valued documents: goal, description, architecture, environment (PLAN §7.4)."""

from typing import Self

from pydantic import Field, field_validator, model_validator

from contextbridge_core.schema.items import Provenance
from contextbridge_core.schema.primitives import (
    BlankText2000,
    BlankText3000,
    CBModel,
    EnvVarName,
    ItemId,
    RelPath,
    Text40,
    Text80,
    Text300,
    Text1000,
    sorted_unique,
)

MAX_RUNTIMES = 20


class TextField(CBModel):
    """A single text value (goal or description) with its provenance."""

    text: BlankText2000 = ""
    provenance: Provenance | None = None

    @model_validator(mode="after")
    def _check_provenance(self) -> Self:
        if self.text and self.provenance is None:
            raise ValueError("provenance is required when text is set")
        return self


class ArchitectureComponent(CBModel):
    id: ItemId
    name: Text80
    description: Text1000
    files: list[RelPath] = Field(default_factory=list, max_length=30)

    @field_validator("id")
    @classmethod
    def _check_id_prefix(cls, value: str) -> str:
        if not value.startswith("cmp_"):
            raise ValueError("ArchitectureComponent id must start with 'cmp_'")
        return value

    @model_validator(mode="after")
    def _canonical_files(self) -> Self:
        self.files = sorted_unique(self.files)
        return self


class Architecture(CBModel):
    """Architecture is edited as one document, so provenance is document-level."""

    summary: BlankText3000 = ""
    components: list[ArchitectureComponent] = Field(default_factory=list, max_length=50)
    provenance: Provenance | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        if (self.summary or self.components) and self.provenance is None:
            raise ValueError("provenance is required when the architecture is not empty")
        names = [component.name.casefold() for component in self.components]
        if len(names) != len(set(names)):
            raise ValueError("architecture component names must be unique")
        self.components.sort(key=lambda component: component.id)
        return self


class Environment(CBModel):
    """Runtime environment. Environment variable NAMES only, never values."""

    runtimes: dict[Text40, Text40] = Field(default_factory=dict)
    services: list[Text80] = Field(default_factory=list, max_length=30)
    env_var_names: list[EnvVarName] = Field(default_factory=list, max_length=100)
    notes: list[Text300] = Field(default_factory=list, max_length=20)
    provenance: Provenance | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        if len(self.runtimes) > MAX_RUNTIMES:
            raise ValueError(f"at most {MAX_RUNTIMES} runtimes are allowed")
        is_empty = not (self.runtimes or self.services or self.env_var_names or self.notes)
        if not is_empty and self.provenance is None:
            raise ValueError("provenance is required when the environment is not empty")
        self.services = sorted_unique(self.services)
        self.env_var_names = sorted_unique(self.env_var_names)
        return self
