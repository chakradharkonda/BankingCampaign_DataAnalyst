"""Preprocessing utilities matching the BankReach AI training pipeline."""

from typing import Any, Dict, List
import pandas as pd

# Mapping from API snake_case names to the original dataset column names
API_TO_DATASET_COLUMNS = {
    "emp_var_rate": "emp.var.rate",
    "cons_price_idx": "cons.price.idx",
    "cons_conf_idx": "cons.conf.idx",
    "nr_employed": "nr.employed",
}

NUMERIC_FEATURES = [
    "age",
    "campaign",
    "pdays",
    "previous",
    "emp.var.rate",
    "cons.price.idx",
    "cons.conf.idx",
    "euribor3m",
    "nr.employed",
]

CATEGORICAL_FEATURES = [
    "job",
    "marital",
    "education",
    "default",
    "housing",
    "loan",
    "contact",
    "month",
    "day_of_week",
    "poutcome",
]


def prepare_features_dataframe(
    records: List[Dict[str, Any]],
    feature_columns: List[str],
) -> pd.DataFrame:
    """Convert raw customer dicts into the exact 62-column one-hot encoded DataFrame.

    Follows the exact preprocessing steps from BankReach_AI_reviewed.ipynb:
    1. Rename API snake_case fields to dataset dot-notation.
    2. Drop 'y', 'duration', 'customer_id', 'source' if present (leakage prevention).
    3. Coerce numeric columns cleanly.
    4. One-hot encode categorical columns with pd.get_dummies(..., dtype=int).
    5. Reindex to the exact training feature_columns order, filling missing dummies with 0.
    """
    df = pd.DataFrame(records).copy()
    df = df.rename(columns=API_TO_DATASET_COLUMNS)

    # Never allow target or pre-call leakage / metadata columns into model input
    df = df.drop(columns=["y", "duration", "customer_id", "source"], errors="ignore")

    for col in NUMERIC_FEATURES:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    if df[NUMERIC_FEATURES].isna().any().any():
        bad_cols = [c for c in NUMERIC_FEATURES if df[c].isna().any()]
        raise ValueError(f"Invalid or missing numeric values in columns: {bad_cols}")

    present_cat_cols = [c for c in CATEGORICAL_FEATURES if c in df.columns]
    df_encoded = pd.get_dummies(df, columns=present_cat_cols, dtype=int)

    # Align to exact training feature order
    df_aligned = df_encoded.reindex(columns=feature_columns, fill_value=0)
    return df_aligned
