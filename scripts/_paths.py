"""Portable paths for scripts stored in this project."""

from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUTS_DIR = PROJECT_ROOT / "outputs"
_DEFAULT_DATASET_DIR = (
    PROJECT_ROOT / "data" / "raw" / "M3M_WinterBarley_Dataset" / "M3M_WinterBarley_Dataset"
)
_dataset_setting = os.environ.get("M3M_DATASET_DIR")
DATASET_DIR = Path(_dataset_setting).expanduser() if _dataset_setting else _DEFAULT_DATASET_DIR
if not DATASET_DIR.is_absolute():
    DATASET_DIR = PROJECT_ROOT / DATASET_DIR
