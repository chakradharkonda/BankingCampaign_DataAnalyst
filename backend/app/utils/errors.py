"""Consistent JSON error handlers for the FastAPI application."""

from typing import Any, Dict, Optional
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


class APIError(Exception):
    """Structured API error carrying HTTP status code and message."""

    def __init__(
        self,
        message: str,
        status_code: int = 400,
        errors: Optional[Dict[str, Any]] = None,
    ) -> None:
        self.message = message
        self.status_code = status_code
        self.errors = errors
        super().__init__(message)


def register_exception_handlers(app: FastAPI) -> None:
    """Register global exception handlers returning consistent error payloads."""

    @app.exception_handler(APIError)
    async def api_error_handler(request: Request, exc: APIError):
        payload: Dict[str, Any] = {"status": "error", "message": exc.message}
        if exc.errors:
            payload["errors"] = exc.errors
        return JSONResponse(status_code=exc.status_code, content=payload)

    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException):
        detail = exc.detail
        if isinstance(detail, dict):
            payload = {"status": "error", **detail}
            if "message" not in payload:
                payload["message"] = str(detail)
        else:
            payload = {"status": "error", "message": str(detail)}
        return JSONResponse(
            status_code=exc.status_code,
            content=payload,
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        field_errors: Dict[str, str] = {}
        messages = []
        for err in exc.errors():
            loc = [str(p) for p in err.get("loc", []) if p not in ("body", "query", "path")]
            field = ".".join(loc) if loc else "request"
            msg = err.get("msg", "Invalid value")
            field_errors[field] = msg
            messages.append(f"{field}: {msg}")

        return JSONResponse(
            status_code=422,
            content={
                "status": "error",
                "message": "; ".join(messages) if messages else "Request validation failed.",
                "errors": field_errors,
            },
        )
