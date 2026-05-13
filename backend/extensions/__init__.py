"""
Extension registry.

Each extension is a Python package inside this directory that calls
ExtensionRegistry.register() at import time.

An extension must provide:
  - name: str
  - version: str
  - router: fastapi.APIRouter  (mounted at /api/ext/<name>)
  - handles: list[str]         (MIME type globs, e.g. ["video/*", "audio/*"])
  - ui_component: str          (name of the React component to load)

Extensions are auto-discovered by main.py scanning this package's sub-packages.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fastapi import APIRouter


@dataclass
class Extension:
    name: str
    version: str
    router: "APIRouter"
    handles: list[str] = field(default_factory=list)
    ui_component: str = ""

    def manifest(self) -> dict:
        return {
            "name": self.name,
            "version": self.version,
            "handles": self.handles,
            "ui_component": self.ui_component,
        }


class ExtensionRegistry:
    _extensions: dict[str, Extension] = {}

    @classmethod
    def register(cls, ext: Extension) -> None:
        cls._extensions[ext.name] = ext

    @classmethod
    def all(cls) -> list[Extension]:
        return list(cls._extensions.values())

    @classmethod
    def manifest(cls) -> list[dict]:
        return [e.manifest() for e in cls._extensions.values()]
