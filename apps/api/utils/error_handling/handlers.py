from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError as FastAPIValidationError
from typing import Union
import logging

from .exceptions import AppException
from app.models.response import APIResponseModel, ErrorResponse

logger = logging.getLogger(__name__)


async def app_exception_handler(request: Request, exc: Union[AppException, HTTPException]):
    if isinstance(exc, AppException):
        logger.error(f"AppException: {exc.message}", exc_info=exc)
        error_response = ErrorResponse(
            message=exc.message,
            type=exc.error_type,
            code=exc.error_code,
            param=exc.param,
        )
        status_code = exc.status_code
        headers = None
    else:
        detail = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
        logger.error(f"HTTPException {exc.status_code}: {detail}")
        error_response = ErrorResponse(
            message=detail,
            type="http_error",
            code=f"HTTP_{exc.status_code}",
            param=None,
        )
        status_code = exc.status_code
        headers = exc.headers
    api_response = APIResponseModel(success=False, error=error_response)
    return JSONResponse(
        status_code=status_code,
        content=api_response.to_dict(),
        headers=headers,
    )


async def request_validation_exception_handler(
    request: Request, exc: FastAPIValidationError
):
    logger.error(f"Validation Error: {exc.errors()}", exc_info=exc)
    error_details = exc.errors()[0]
    error_response = ErrorResponse(
        message=f"Validation error: {error_details.get('msg')}",
        type="validation_error",
        code="VALIDATION_ERROR",
        param=".".join(str(loc) for loc in error_details.get("loc", [])),
    )
    api_response = APIResponseModel(success=False, error=error_response)
    return JSONResponse(
        status_code=422,
        content=api_response.to_dict(),
    )


async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.error(f"Unhandled Exception: {str(exc)}", exc_info=exc)
    error_response = ErrorResponse(
        message="An unexpected error occurred. Please try again later.",
        type="internal_server_error",
        code="INTERNAL_SERVER_ERROR",
        param=None,
    )
    api_response = APIResponseModel(success=False, error=error_response)
    return JSONResponse(
        status_code=500,
        content=api_response.to_dict(),
    )
