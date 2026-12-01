"""Secure CSV upload validation and dataset inspection utilities."""

import json
import re
from pathlib import Path
from typing import Any, Dict, Tuple
import pandas as pd

ALLOWED_EXTENSIONS = {".csv"}
MAX_UPLOAD_BYTES = 50 * 1024 * 1024  # 50 MB

REQUIRED_ML_COLUMNS = {
    "age",
    "job",
    "marital",
    "education",
    "default",
    "housing",
    "loan",
    "contact",
    "month",
    "day_of_week",
    "campaign",
    "pdays",
    "previous",
    "poutcome",
    "emp.var.rate",
    "cons.price.idx",
    "cons.conf.idx",
    "euribor3m",
    "nr.employed",
}


def sanitize_filename(filename: str) -> str:
    """Strip directory components and unsafe characters from an uploaded filename."""
    base = Path(filename).name
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", base)
    return cleaned or "dataset.csv"


def validate_csv_extension_and_size(filename: str, content: bytes) -> None:
    """Ensure uploaded file is a non-empty .csv within size limits."""
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValueError(f"Invalid file format '{ext}'. Only .csv files are accepted.")
    if not content:
        raise ValueError("Uploaded CSV file is empty.")
    if len(content) > MAX_UPLOAD_BYTES:
        raise ValueError(f"File exceeds maximum allowed size of {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.")


def read_and_validate_csv(file_path: Path) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """Read CSV (auto-detecting ';' or ',' delimiter) and compute quality metadata."""
    try:
        df = pd.read_csv(file_path, sep=None, engine="python")
    except Exception as exc:
        raise ValueError(f"Unable to parse CSV file: {str(exc)}") from exc

    if df.empty:
        raise ValueError("CSV file contains zero data rows.")

    missing_required = sorted(REQUIRED_ML_COLUMNS - set(df.columns))
    if missing_required:
        raise ValueError(
            f"CSV is missing required ML feature columns: {', '.join(missing_required)}"
        )

    columns_meta = [
        {
            "name": str(col),
            "dtype": str(df[col].dtype),
            "missing_count": int(df[col].isna().sum()),
        }
        for col in df.columns
    ]

    metadata = {
        "total_records": int(len(df)),
        "total_columns": int(len(df.columns)),
        "missing_values_count": int(df.isna().sum().sum()),
        "duplicate_records_count": int(df.duplicated().sum()),
        "columns_metadata": columns_meta,
        "columns_metadata_json": json.dumps(columns_meta),
    }
    return df, metadata
