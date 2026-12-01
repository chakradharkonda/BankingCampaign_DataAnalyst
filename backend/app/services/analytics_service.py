"""Campaign analytics and contact prioritization service."""

from typing import Any, Dict, List, Optional
import pandas as pd

from app.config import (
    ANALYTICS_SAMPLE_SIZE,
    HIGH_PRIORITY_THRESHOLD,
    MEDIUM_PRIORITY_THRESHOLD,
    PREDICTION_THRESHOLD,
)
from app.services.customer_service import customer_service
from app.services.prediction_service import prediction_service


class AnalyticsService:
    """Computes real dataset statistics and model-driven contact prioritization."""

    @staticmethod
    def _priority_thresholds_dict() -> Dict[str, float]:
        return {
            "high_priority_min": HIGH_PRIORITY_THRESHOLD,
            "medium_priority_min": MEDIUM_PRIORITY_THRESHOLD,
            "low_priority_max": MEDIUM_PRIORITY_THRESHOLD,
        }

    def get_overview(self) -> Dict[str, Any]:
        """Compute overall campaign statistics directly from bank-additional-full.csv."""
        df = customer_service.get_base_dataframe()
        unique_df = df.drop(columns=["customer_id", "source"]).drop_duplicates()

        actual_subscribers = int((df["y"] == "yes").sum())
        total_records = int(len(df))
        rate = (actual_subscribers / total_records * 100) if total_records else 0.0

        return {
            "status": "success",
            "total_records": total_records,
            "unique_records": int(len(unique_df)),
            "actual_subscribers": actual_subscribers,
            "overall_subscription_rate_percent": round(rate, 2),
            "average_age": round(float(df["age"].mean()), 2),
            "average_campaign_contacts": round(float(df["campaign"].mean()), 2),
            "priority_thresholds": self._priority_thresholds_dict(),
        }

    def _score_sample(self, sample_size: int) -> List[Dict[str, Any]]:
        """Score custom customers + stratified/reproducible dataset sample with the RF model."""
        df = customer_service.get_base_dataframe()
        custom_records = customer_service.get_active_custom_customers()

        remaining = max(0, sample_size - len(custom_records))
        if remaining > 0:
            sample_df = df.sample(n=min(remaining, len(df)), random_state=42)
            dataset_records = sample_df.drop(columns=["duration", "y"], errors="ignore").to_dict(
                orient="records"
            )
        else:
            dataset_records = []

        combined = custom_records + dataset_records
        if not combined:
            return []

        predictions = prediction_service.predict_batch(combined)
        scored: List[Dict[str, Any]] = []
        for rec, pred in zip(combined, predictions):
            scored.append(
                {
                    "customer_id": rec.get("customer_id", "UNKNOWN"),
                    "age": int(rec["age"]),
                    "job": str(rec["job"]),
                    "contact": str(rec["contact"]),
                    "poutcome": str(rec["poutcome"]),
                    "subscription_probability": pred["subscription_probability"],
                    "subscription_percentage": pred["subscription_percentage"],
                    "priority_category": pred["priority_category"],
                    "prediction": pred["prediction"],
                }
            )
        return scored

    def get_prediction_stats(self, sample_size: int = ANALYTICS_SAMPLE_SIZE) -> Dict[str, Any]:
        """Aggregate model prediction statistics over a sample of campaign customers."""
        scored = self._score_sample(sample_size)
        n = len(scored)
        predicted_subscribers = sum(item["prediction"] for item in scored)
        avg_prob = (
            sum(item["subscription_probability"] for item in scored) / n if n else 0.0
        )

        priority_counts = {
            "High Priority": sum(1 for item in scored if item["priority_category"] == "High Priority"),
            "Medium Priority": sum(1 for item in scored if item["priority_category"] == "Medium Priority"),
            "Low Priority": sum(1 for item in scored if item["priority_category"] == "Low Priority"),
        }

        return {
            "status": "success",
            "sample_size": n,
            "model_name": prediction_service.model_name,
            "prediction_threshold": PREDICTION_THRESHOLD,
            "predicted_subscribers": predicted_subscribers,
            "predicted_subscription_rate_percent": round((predicted_subscribers / n * 100) if n else 0.0, 2),
            "average_probability": round(avg_prob, 4),
            "priority_distribution": priority_counts,
        }

    @staticmethod
    def _segment_breakdown(df: pd.DataFrame, column: str) -> List[Dict[str, Any]]:
        """Compute subscription count and rate grouped by a categorical column."""
        grouped = (
            df.groupby(column)["y"]
            .agg(
                total_customers="count",
                subscribers=lambda s: int((s == "yes").sum()),
            )
            .reset_index()
        )
        grouped["subscription_rate_percent"] = (
            grouped["subscribers"] / grouped["total_customers"] * 100
        ).round(2)
        grouped = grouped.sort_values("subscription_rate_percent", ascending=False)

        return [
            {
                "segment": str(row[column]),
                "total_customers": int(row["total_customers"]),
                "subscribers": int(row["subscribers"]),
                "subscription_rate_percent": float(row["subscription_rate_percent"]),
            }
            for _, row in grouped.iterrows()
        ]

    def get_segments(self) -> Dict[str, Any]:
        """Return customer segmentation statistics from the campaign dataset."""
        df = customer_service.get_base_dataframe()
        return {
            "status": "success",
            "by_job": self._segment_breakdown(df, "job"),
            "by_education": self._segment_breakdown(df, "education"),
            "by_contact": self._segment_breakdown(df, "contact"),
            "by_poutcome": self._segment_breakdown(df, "poutcome"),
        }

    def get_contact_priority(
        self,
        limit: int = 50,
        priority: Optional[str] = None,
        sample_size: int = ANALYTICS_SAMPLE_SIZE,
    ) -> Dict[str, Any]:
        """Rank customers by predicted subscription probability for outreach prioritization."""
        scored = self._score_sample(sample_size)
        scored.sort(key=lambda x: x["subscription_probability"], reverse=True)

        ranked: List[Dict[str, Any]] = []
        for idx, item in enumerate(scored, start=1):
            if priority and item["priority_category"].lower() != priority.strip().lower():
                continue
            ranked.append(
                {
                    "priority_rank": idx,
                    "customer_id": item["customer_id"],
                    "age": item["age"],
                    "job": item["job"],
                    "contact": item["contact"],
                    "poutcome": item["poutcome"],
                    "subscription_probability": item["subscription_probability"],
                    "subscription_percentage": item["subscription_percentage"],
                    "priority_category": item["priority_category"],
                }
            )
            if len(ranked) >= limit:
                break

        return {
            "status": "success",
            "total_evaluated": len(scored),
            "returned_count": len(ranked),
            "priority_thresholds": self._priority_thresholds_dict(),
            "prioritized_customers": ranked,
        }


analytics_service = AnalyticsService()
