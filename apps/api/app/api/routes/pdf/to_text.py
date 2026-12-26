import asyncio
import threading
from concurrent.futures import ThreadPoolExecutor

import pypdf
from fastapi import Request, APIRouter
import requests
from io import BytesIO

from app.models.response import APIResponseModel
from utils.error_handling.exceptions import ValidationError, InternalServerError
from utils.logger import setup_logger

logger = setup_logger(__name__)

router = APIRouter()

# Seconds to connect, then seconds to wait for each read.
PDF_FETCH_TIMEOUT = (10, 30)

# Not asyncio.to_thread: slow PDF hosts could fill asyncio's shared thread pool,
# which DNS lookups for every other outgoing request also need.
_pdf_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="pdf")

# Parsing is pure Python and holds the GIL: parallel parses finish no sooner and
# slow down the event loop, so only the fetches overlap.
_parse_lock = threading.Lock()


def _fetch_pdf_text(pdf_url: str) -> str:
    response = requests.get(pdf_url, timeout=PDF_FETCH_TIMEOUT)

    if response.status_code != 200:
        raise ValidationError(
            message="Failed to fetch the PDF file",
            code="VALIDATION_ERROR",
            type="VALIDATION_ERROR",
        )

    with _parse_lock:
        pdf_file = BytesIO(response.content)
        pdf_reader = pypdf.PdfReader(pdf_file)

        text = ""
        for page_num in range(len(pdf_reader.pages)):
            page = pdf_reader.pages[page_num]
            text += page.extract_text()

    return text


@router.post("/pdf/to_text")
async def pdf_to_text(request: Request):
    request_data = await request.json()
    pdf_url = request_data.get("pdf_url")

    if not pdf_url:
        raise ValidationError(
            message="PDF URL is required",
            code="VALIDATION_ERROR",
            type="VALIDATION_ERROR",
        )

    try:
        text = await asyncio.get_running_loop().run_in_executor(
            _pdf_executor, _fetch_pdf_text, pdf_url
        )

        return APIResponseModel(
            success=True,
            data={"text": text},
        )

    except Exception as e:
        logger.error(f"Error processing PDF: {str(e)}")
        raise InternalServerError(
            message="Internal server error",
            code="UNHANDLED_ERROR",
            type="INTERNAL_SERVER_ERROR",
        )
