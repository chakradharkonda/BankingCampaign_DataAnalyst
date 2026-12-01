"""Campaign Reports & CSV/PDF Export endpoints (/api/reports/*)."""

from typing import Optional, Union
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.database import get_db
from app.models.user import User
from app.schemas.analytics import ReportCatalogResponse, ReportDataResponse
from app.services.report_service import (
    generate_report_data,
    get_report_catalog_for_user,
    list_report_history,
    log_report_export,
    render_report_csv,
    render_report_pdf,
)

router = APIRouter(prefix="/api/reports", tags=["Reports"])


@router.get(
    "",
    response_model=Union[ReportDataResponse, ReportCatalogResponse],
    summary="List authorized reports or generate a structured JSON report",
)
def get_reports(
    report_type: Optional[str] = Query(
        default=None,
        description=(
            "Optional report type: campaign_summary, customer_segmentation, prediction_results, "
            "contact_prioritization, call_agent_performance, historical_outcomes, or system_summary (Admin)."
        ),
    ),
    date_from: Optional[str] = Query(default=None, description="Filter start ISO date (YYYY-MM-DD) or datetime."),
    date_to: Optional[str] = Query(default=None, description="Filter end ISO date (YYYY-MM-DD) or datetime."),
    dataset_id: Optional[int] = Query(default=None),
    dataset_version_id: Optional[int] = Query(default=None),
    priority: Optional[str] = Query(default=None),
    model_version_id: Optional[int] = Query(default=None),
    limit: int = Query(default=500, ge=1, le=10000),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return role-authorized report catalog (if report_type omitted) or structured report data."""
    try:
        if report_type is None:
            catalog = get_report_catalog_for_user(db=db, user=current_user)
            return ReportCatalogResponse(**catalog)
        report = generate_report_data(
            db=db,
            user=current_user,
            report_type=report_type,
            date_from=date_from,
            date_to=date_to,
            dataset_id=dataset_id,
            dataset_version_id=dataset_version_id,
            priority=priority,
            model_version_id=model_version_id,
            limit=limit,
        )
        return ReportDataResponse(**report)
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/export/csv", summary="Export an authorized campaign report as CSV")
def export_report_csv(
    report_type: str = Query(default="campaign_summary"),
    date_from: Optional[str] = Query(default=None, description="Filter start ISO date (YYYY-MM-DD) or datetime."),
    date_to: Optional[str] = Query(default=None, description="Filter end ISO date (YYYY-MM-DD) or datetime."),
    dataset_id: Optional[int] = Query(default=None),
    dataset_version_id: Optional[int] = Query(default=None),
    priority: Optional[str] = Query(default=None),
    model_version_id: Optional[int] = Query(default=None),
    limit: int = Query(default=5000, ge=1, le=50000),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Generate and download a filtered campaign report in CSV format."""
    try:
        report = generate_report_data(
            db=db,
            user=current_user,
            report_type=report_type,
            date_from=date_from,
            date_to=date_to,
            dataset_id=dataset_id,
            dataset_version_id=dataset_version_id,
            priority=priority,
            model_version_id=model_version_id,
            limit=limit,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    csv_text = render_report_csv(report)
    log_report_export(db, current_user, report_type, "csv", report["total_rows"])
    return Response(
        content=csv_text,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f"attachment; filename={report_type}_report.csv",
            "X-Report-Generated-At": report["generated_at"].isoformat(),
            "X-Model-Version": str(report["model_version"].get("label", "")),
        },
    )


@router.get("/export/pdf", summary="Export an authorized campaign report as PDF")
def export_report_pdf(
    report_type: str = Query(default="campaign_summary"),
    date_from: Optional[str] = Query(default=None, description="Filter start ISO date (YYYY-MM-DD) or datetime."),
    date_to: Optional[str] = Query(default=None, description="Filter end ISO date (YYYY-MM-DD) or datetime."),
    dataset_id: Optional[int] = Query(default=None),
    dataset_version_id: Optional[int] = Query(default=None),
    priority: Optional[str] = Query(default=None),
    model_version_id: Optional[int] = Query(default=None),
    limit: int = Query(default=500, ge=1, le=5000),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Generate and download a filtered campaign report in PDF format."""
    try:
        report = generate_report_data(
            db=db,
            user=current_user,
            report_type=report_type,
            date_from=date_from,
            date_to=date_to,
            dataset_id=dataset_id,
            dataset_version_id=dataset_version_id,
            priority=priority,
            model_version_id=model_version_id,
            limit=limit,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    pdf_bytes = render_report_pdf(report)
    log_report_export(db, current_user, report_type, "pdf", report["total_rows"])
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f"attachment; filename={report_type}_report.pdf",
            "X-Report-Generated-At": report["generated_at"].isoformat(),
            "X-Model-Version": str(report["model_version"].get("label", "")),
        },
    )


@router.get("/history", summary="List recent report export history")
def get_report_history(
    limit: int = Query(default=25, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return recent CSV/PDF report exports recorded in activity_logs."""
    try:
        items = list_report_history(db=db, user=current_user, limit=limit)
        return {"status": "success", "total": len(items), "history": items}
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
