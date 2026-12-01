"""Prediction API endpoints (/predict and /predict/batch)."""

from fastapi import APIRouter, HTTPException, status

from app.models.schemas import (
    BatchPredictionRequest,
    BatchPredictionResponse,
    CustomerInput,
    PredictionResponse,
)
from app.services.prediction_service import prediction_service

router = APIRouter(tags=["Prediction"])


@router.post(
    "/predict",
    response_model=PredictionResponse,
    summary="Predict subscription response for a single customer",
)
def predict_customer(customer: CustomerInput) -> PredictionResponse:
    """Score a single customer and return predicted response, probability, and priority."""
    if not prediction_service.is_loaded:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="ML model is not loaded.",
        )

    try:
        result = prediction_service.predict_single(customer.model_dump())
        return PredictionResponse(**result)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid input data: {str(exc)}",
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Prediction failed: {str(exc)}",
        ) from exc


@router.post(
    "/predict/batch",
    response_model=BatchPredictionResponse,
    summary="Predict subscription responses for multiple customers",
)
def predict_batch(payload: BatchPredictionRequest) -> BatchPredictionResponse:
    """Score a batch of customers and summarize priority counts."""
    if not prediction_service.is_loaded:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="ML model is not loaded.",
        )

    try:
        records = [c.model_dump() for c in payload.customers]
        predictions = prediction_service.predict_batch(records)

        high_count = sum(1 for p in predictions if p["priority_category"] == "High Priority")
        med_count = sum(1 for p in predictions if p["priority_category"] == "Medium Priority")
        low_count = sum(1 for p in predictions if p["priority_category"] == "Low Priority")
        likely_count = sum(1 for p in predictions if p["prediction"] == 1)

        return BatchPredictionResponse(
            status="success",
            total_customers=len(predictions),
            likely_subscribers=likely_count,
            high_priority_count=high_count,
            medium_priority_count=med_count,
            low_priority_count=low_count,
            predictions=[PredictionResponse(**p) for p in predictions],
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid batch input data: {str(exc)}",
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Batch prediction failed: {str(exc)}",
        ) from exc
