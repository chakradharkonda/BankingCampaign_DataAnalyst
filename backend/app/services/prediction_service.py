"""ML model loading and prediction service (loaded once at startup)."""

import json
from typing import Any, Dict, List, Optional
import joblib

from app.config import (
    FEATURE_COLUMNS_PATH,
    HIGH_PRIORITY_THRESHOLD,
    MEDIUM_PRIORITY_THRESHOLD,
    MODEL_PATH,
    PREDICTION_THRESHOLD,
)
from app.utils.preprocessing import prepare_features_dataframe


class PredictionService:
    """Manages the trained Random Forest model bundle and inference."""

    def __init__(self) -> None:
        self.model = None
        self.feature_columns: List[str] = []
        self.model_name: str = "Tuned Random Forest"
        self.is_loaded: bool = False

    def load_model(self) -> None:
        """Load the serialized joblib bundle once at application startup."""
        if self.is_loaded:
            return

        if not MODEL_PATH.exists():
            raise FileNotFoundError(f"Trained model file not found at: {MODEL_PATH}")

        bundle = joblib.load(MODEL_PATH)
        if not isinstance(bundle, dict) or "model" not in bundle:
            raise ValueError("Invalid model bundle format: expected dict with 'model' key.")

        self.model = bundle["model"]
        self.model_name = bundle.get("model_name", "Tuned Random Forest")
        self.feature_columns = list(bundle.get("feature_columns", []))

        # Fallback or cross-check with feature_columns.json if present
        if not self.feature_columns and FEATURE_COLUMNS_PATH.exists():
            with open(FEATURE_COLUMNS_PATH, "r", encoding="utf-8") as f:
                self.feature_columns = json.load(f)

        if not self.feature_columns:
            raise ValueError("Feature columns could not be loaded from bundle or JSON.")

        self.is_loaded = True

    @staticmethod
    def classify_priority(probability: float) -> str:
        """Categorize customer contact priority using configurable thresholds."""
        if probability >= HIGH_PRIORITY_THRESHOLD:
            return "High Priority"
        if probability >= MEDIUM_PRIORITY_THRESHOLD:
            return "Medium Priority"
        return "Low Priority"

    def predict_batch(
        self,
        records: List[Dict[str, Any]],
        threshold: Optional[float] = None,
    ) -> List[Dict[str, Any]]:
        """Run preprocessing and predict subscription probabilities for multiple records."""
        if not self.is_loaded or self.model is None:
            raise RuntimeError("ML model is not loaded.")

        active_threshold = PREDICTION_THRESHOLD if threshold is None else threshold
        features_df = prepare_features_dataframe(records, self.feature_columns)
        probabilities = self.model.predict_proba(features_df)[:, 1]

        results: List[Dict[str, Any]] = []
        for idx, prob in enumerate(probabilities):
            prob_float = float(prob)
            pred_label = int(prob_float >= active_threshold)
            customer_id = records[idx].get("customer_id")
            results.append(
                {
                    "status": "success",
                    "customer_id": customer_id,
                    "prediction": pred_label,
                    "result": (
                        "Likely to Subscribe"
                        if pred_label == 1
                        else "Unlikely to Subscribe"
                    ),
                    "subscription_probability": round(prob_float, 4),
                    "subscription_percentage": round(prob_float * 100, 2),
                    "priority_category": self.classify_priority(prob_float),
                    "threshold_used": active_threshold,
                    "model_name": self.model_name,
                }
            )
        return results

    def predict_single(
        self,
        record: Dict[str, Any],
        threshold: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Predict subscription response for a single customer record."""
        return self.predict_batch([record], threshold=threshold)[0]


# Shared singleton instance initialized at startup
prediction_service = PredictionService()
