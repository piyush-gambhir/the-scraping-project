from typing import Optional
from fastapi import Depends
import structlog

from utils.core.extraction_engine import ExtractionEngine
from utils.queue.job_manager import JobManager
from utils.monitoring.metrics import MetricsCollector
from utils.playwright._async.shared_browser import close_shared_browser

logger = structlog.get_logger()

_extraction_engine: Optional[ExtractionEngine] = None
_job_manager: Optional[JobManager] = None
_metrics_collector: Optional[MetricsCollector] = None


async def get_extraction_engine() -> ExtractionEngine:
    """Dependency to get extraction engine instance"""
    global _extraction_engine

    if _extraction_engine is None:
        logger.info("Initializing extraction engine")
        _extraction_engine = ExtractionEngine()

    return _extraction_engine


async def get_job_manager() -> JobManager:
    """Dependency to get job manager instance"""
    global _job_manager

    if _job_manager is None:
        logger.info("Initializing job manager")
        _job_manager = JobManager()
        await _job_manager.initialize()

    return _job_manager


async def get_metrics_collector() -> MetricsCollector:
    """Dependency to get metrics collector instance"""
    global _metrics_collector

    if _metrics_collector is None:
        logger.info("Initializing metrics collector")
        _metrics_collector = MetricsCollector()

    return _metrics_collector


async def cleanup_dependencies():
    """Clean up all dependencies on shutdown"""
    global _extraction_engine, _job_manager, _metrics_collector

    await close_shared_browser()

    if _extraction_engine:
        logger.info("Cleaning up extraction engine")
        await _extraction_engine.cleanup()
        _extraction_engine = None

    if _job_manager:
        logger.info("Cleaning up job manager")
        await _job_manager.cleanup()
        _job_manager = None

    if _metrics_collector:
        logger.info("Cleaning up metrics collector")
        _metrics_collector = None
