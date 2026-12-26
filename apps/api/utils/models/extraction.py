from typing import Dict, Any, List, Optional
from pydantic import BaseModel, Field
from enum import Enum
from datetime import datetime
import uuid


class ExtractionStatus(Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ProcessingMode(Enum):
    SINGLE = "single"
    BATCH = "batch"
    STREAMING = "streaming"


class ExtractionRequest(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    urls: List[str] = Field(..., description="URLs to scrape")
    schema: Dict[str, Any] = Field(..., description="Extraction schema")

    mode: ProcessingMode = Field(default=ProcessingMode.SINGLE)
    preferred_provider: Optional[str] = Field(default=None)
    max_retries: int = Field(default=3, ge=0, le=10)
    timeout: int = Field(default=30, ge=5, le=300)

    headless: bool = Field(default=True)
    wait_for_selector: Optional[str] = Field(default=None)
    handle_javascript: bool = Field(default=True)
    take_screenshot: bool = Field(default=False)
    device: Optional[str] = Field(default="desktop")
    user_agent: Optional[str] = Field(default=None)
    extra_headers: Optional[Dict[str, Any]] = Field(default=None)
    cookies: Optional[List[Dict[str, Any]]] = Field(default=None)
    proxy_url: Optional[str] = Field(default=None)
    handle_infinite_scroll: bool = Field(default=False)
    scroll_limit: int = Field(default=5, ge=1, le=50)
    handle_pagination: bool = Field(default=False)
    max_pages: int = Field(default=3, ge=1, le=100)
    dropdown_selectors: Optional[List[str]] = Field(default=None)
    close_modals: bool = Field(default=True)

    summarize: bool = Field(default=False)
    extract_entities: bool = Field(default=False)

    include_metadata: bool = Field(default=True)
    include_raw_content: bool = Field(default=False)
    webhook_url: Optional[str] = Field(default=None)

    enable_compression: bool = Field(default=True)
    enable_caching: bool = Field(default=True)
    use_provider_bulk: bool = Field(default=False)
    bulk_min_urls: int = Field(default=10, ge=1, le=1000)

    created_at: datetime = Field(default_factory=datetime.utcnow)


class ExtractionResult(BaseModel):
    id: str
    url: str
    status: ExtractionStatus
    data: Optional[Dict[str, Any]] = None
    raw_content: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None
    error_message: Optional[str] = None

    provider_used: Optional[str] = None
    model_used: Optional[str] = None
    tokens_used: int = 0
    cost_estimate: float = 0.0
    processing_time: float = 0.0

    validation_errors: List[str] = []
    confidence_score: Optional[float] = None
    summary: Optional[str] = None
    entities: Optional[List[str]] = None

    created_at: datetime = Field(default_factory=datetime.utcnow)
    completed_at: Optional[datetime] = None


class BatchExtractionJob(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: Optional[str] = None
    request: ExtractionRequest
    results: List[ExtractionResult] = []

    status: ExtractionStatus = ExtractionStatus.PENDING
    progress: int = Field(default=0, ge=0, le=100)

    total_urls: int = 0
    completed_urls: int = 0
    failed_urls: int = 0
    total_cost: float = 0.0
    total_tokens: int = 0

    created_at: datetime = Field(default_factory=datetime.utcnow)
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None

    # How many results JobManager has stored; None if not in the current storage layout.
    _stored_results: Optional[int] = None

    def update_progress(self):
        """Update job progress based on completed results"""
        if self.total_urls > 0:
            self.progress = int((self.completed_urls / self.total_urls) * 100)

        self.total_cost = sum(result.cost_estimate for result in self.results)
        self.total_tokens = sum(result.tokens_used for result in self.results)

        if self.completed_urls + self.failed_urls >= self.total_urls:
            if self.failed_urls == self.total_urls:
                self.status = ExtractionStatus.FAILED
            else:
                self.status = ExtractionStatus.COMPLETED
                self.completed_at = datetime.utcnow()


class ExtractionStats(BaseModel):
    total_requests: int = 0
    successful_extractions: int = 0
    failed_extractions: int = 0
    total_cost: float = 0.0
    total_tokens: int = 0
    average_processing_time: float = 0.0

    provider_stats: Dict[str, Dict[str, Any]] = {}

    compression_savings: float = 0.0
    caching_savings: float = 0.0

    def add_result(self, result: ExtractionResult):
        """Add a result to the statistics"""
        self.total_requests += 1

        if result.status == ExtractionStatus.COMPLETED:
            self.successful_extractions += 1
        else:
            self.failed_extractions += 1

        self.total_cost += result.cost_estimate
        self.total_tokens += result.tokens_used

        total_time = self.average_processing_time * (self.total_requests - 1)
        self.average_processing_time = (
            total_time + result.processing_time
        ) / self.total_requests

        if result.provider_used:
            if result.provider_used not in self.provider_stats:
                self.provider_stats[result.provider_used] = {
                    "requests": 0,
                    "successes": 0,
                    "failures": 0,
                    "total_cost": 0.0,
                    "total_tokens": 0,
                    "avg_time": 0.0,
                }

            provider_stat = self.provider_stats[result.provider_used]
            provider_stat["requests"] += 1

            if result.status == ExtractionStatus.COMPLETED:
                provider_stat["successes"] += 1
            else:
                provider_stat["failures"] += 1

            provider_stat["total_cost"] += result.cost_estimate
            provider_stat["total_tokens"] += result.tokens_used

            current_avg = provider_stat["avg_time"]
            request_count = provider_stat["requests"]
            provider_stat["avg_time"] = (
                current_avg * (request_count - 1) + result.processing_time
            ) / request_count
