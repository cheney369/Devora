"""Locate Devora's bundled workflow assets."""

from __future__ import annotations

from importlib.resources import files
from pathlib import Path


def asset_root() -> Path:
    """Return assets from an installed wheel or from a source checkout."""
    packaged = files("devora_cli").joinpath("core_pack")
    packaged_path = Path(str(packaged))
    if packaged_path.is_dir():
        return packaged_path

    checkout_root = Path(__file__).resolve().parents[2]
    if (checkout_root / "templates").is_dir() and (checkout_root / "scripts").is_dir():
        return checkout_root

    raise RuntimeError("Devora workflow assets could not be located")
