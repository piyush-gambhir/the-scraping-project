from typing import Dict, Any, List
from datetime import datetime, timedelta
import json
from fastapi import APIRouter, HTTPException, Depends
from fastapi.responses import HTMLResponse
import structlog

from app.api.dependencies import (
    get_metrics_collector,
    get_job_manager,
    get_extraction_engine,
)
from utils.monitoring.metrics import MetricsCollector
from utils.queue.job_manager import JobManager
from utils.core.extraction_engine import ExtractionEngine

logger = structlog.get_logger()

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/", response_class=HTMLResponse)
async def dashboard_home():
    """Serve the main dashboard HTML"""
    html_content = """
    <!DOCTYPE html>
    <html lang="en">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Scraping Platform Dashboard</title>
        <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
        <style>
            body { font-family: Arial, sans-serif; margin: 0; padding: 20px; background-color: #f5f5f5; }
            .container { max-width: 1200px; margin: 0 auto; }
            .header { text-align: center; margin-bottom: 30px; }
            .stats-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(250px, 1fr)); gap: 20px; margin-bottom: 30px; }
            .stat-card { background: white; padding: 20px; border-radius: 8px; box-shadow: 0 2px 4px rgba(0,0,0,0.1); }
            .stat-value { font-size: 2em; font-weight: bold; color: #2563eb; }
            .stat-label { color: #6b7280; margin-top: 5px; }
            .chart-container { background: white; padding: 20px; border-radius: 8px; box-shadow: 0 2px 4px rgba(0,0,0,0.1); margin-bottom: 20px; }
            .providers-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 20px; }
            .provider-card { background: white; padding: 20px; border-radius: 8px; box-shadow: 0 2px 4px rgba(0,0,0,0.1); }
            .status-indicator { display: inline-block; width: 12px; height: 12px; border-radius: 50%; margin-right: 8px; }
            .status-healthy { background-color: #10b981; }
            .status-warning { background-color: #f59e0b; }
            .status-error { background-color: #ef4444; }
            .refresh-btn { background: #2563eb; color: white; border: none; padding: 10px 20px; border-radius: 4px; cursor: pointer; margin-bottom: 20px; }
            .refresh-btn:hover { background: #1d4ed8; }
        </style>
    </head>
    <body>
        <div class="container">
            <div class="header">
                <h1>Intelligent Web Scraping Platform</h1>
                <p>Real-time monitoring and analytics dashboard</p>
                <button class="refresh-btn" onclick="refreshDashboard()">Refresh Data</button>
            </div>
            
            <div class="stats-grid" id="stats-grid">
                <!-- Stats will be populated by JavaScript -->
            </div>
            
            <div class="chart-container">
                <h3>Request Volume (Last 24 Hours)</h3>
                <canvas id="requestChart" width="400" height="200"></canvas>
            </div>
            
            <div class="chart-container">
                <h3>Cost Analysis</h3>
                <canvas id="costChart" width="400" height="200"></canvas>
            </div>
            
            <div class="providers-grid" id="providers-grid">
                <!-- Provider cards will be populated by JavaScript -->
            </div>
        </div>

        <script>
            let requestChart, costChart;
            
            async function fetchDashboardData() {
                try {
                    const apiBase = '/api/v1';
                    const [statsResponse, trendsResponse, providersResponse] = await Promise.all([
                        fetch(`${apiBase}/platform/stats`),
                        fetch(`${apiBase}/dashboard/trends`),
                        fetch(`${apiBase}/platform/stats/providers`)
                    ]);
                    
                    const stats = await statsResponse.json();
                    const trends = await trendsResponse.json();
                    const providers = await providersResponse.json();
                    
                    return { stats, trends, providers };
                } catch (error) {
                    console.error('Error fetching dashboard data:', error);
                    return null;
                }
            }
            
            function updateStatsGrid(stats) {
                const statsGrid = document.getElementById('stats-grid');
                const successRate = stats.total_requests > 0 ? (stats.successful_extractions / stats.total_requests * 100).toFixed(1) : 0;
                
                statsGrid.innerHTML = `
                    <div class="stat-card">
                        <div class="stat-value">${stats.total_requests.toLocaleString()}</div>
                        <div class="stat-label">Total Requests</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-value">${successRate}%</div>
                        <div class="stat-label">Success Rate</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-value">$${stats.total_cost.toFixed(4)}</div>
                        <div class="stat-label">Total Cost</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-value">${stats.total_tokens.toLocaleString()}</div>
                        <div class="stat-label">Tokens Used</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-value">${stats.average_processing_time.toFixed(2)}s</div>
                        <div class="stat-label">Avg Response Time</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-value">$${(stats.compression_savings + stats.caching_savings).toFixed(4)}</div>
                        <div class="stat-label">Cost Savings</div>
                    </div>
                `;
            }
            
            function updateRequestChart(trends) {
                const ctx = document.getElementById('requestChart').getContext('2d');
                
                if (requestChart) {
                    requestChart.destroy();
                }
                
                const labels = trends.request_trends.map(t => new Date(t.timestamp).toLocaleTimeString());
                const successful = trends.request_trends.map(t => t.successful);
                const failed = trends.request_trends.map(t => t.failed);
                
                requestChart = new Chart(ctx, {
                    type: 'line',
                    data: {
                        labels: labels,
                        datasets: [{
                            label: 'Successful',
                            data: successful,
                            borderColor: 'rgb(16, 185, 129)',
                            backgroundColor: 'rgba(16, 185, 129, 0.2)',
                            tension: 0.1
                        }, {
                            label: 'Failed',
                            data: failed,
                            borderColor: 'rgb(239, 68, 68)',
                            backgroundColor: 'rgba(239, 68, 68, 0.2)',
                            tension: 0.1
                        }]
                    },
                    options: {
                        responsive: true,
                        scales: {
                            y: {
                                beginAtZero: true
                            }
                        }
                    }
                });
            }
            
            function updateCostChart(trends) {
                const ctx = document.getElementById('costChart').getContext('2d');
                
                if (costChart) {
                    costChart.destroy();
                }
                
                const labels = trends.cost_trends.map(t => new Date(t.timestamp).toLocaleTimeString());
                const costs = trends.cost_trends.map(t => t.total_cost);
                const savings = trends.cost_trends.map(t => (t.compression_savings || 0) + (t.caching_savings || 0));
                
                costChart = new Chart(ctx, {
                    type: 'bar',
                    data: {
                        labels: labels,
                        datasets: [{
                            label: 'Total Cost',
                            data: costs,
                            backgroundColor: 'rgba(37, 99, 235, 0.8)'
                        }, {
                            label: 'Savings',
                            data: savings,
                            backgroundColor: 'rgba(16, 185, 129, 0.8)'
                        }]
                    },
                    options: {
                        responsive: true,
                        scales: {
                            y: {
                                beginAtZero: true,
                                ticks: {
                                    callback: function(value) {
                                        return '$' + value.toFixed(4);
                                    }
                                }
                            }
                        }
                    }
                });
            }
            
            function escapeHtml(value) {
                return String(value ?? '').replace(/[&<>"']/g, (ch) => ({
                    '&': '&amp;',
                    '<': '&lt;',
                    '>': '&gt;',
                    '"': '&quot;',
                    "'": '&#39;',
                }[ch]));
            }

            function updateProvidersGrid(providers) {
                const providersGrid = document.getElementById('providers-grid');
                let html = '';
                
                for (const [provider, stats] of Object.entries(providers.stats || {})) {
                    const successRate = stats.requests > 0 ? (stats.successes / stats.requests * 100).toFixed(1) : 0;
                    const isHealthy = providers.health[provider];
                    const statusClass = isHealthy ? 'status-healthy' : 'status-error';
                    const safeProvider = escapeHtml(provider.toUpperCase());
                    
                    html += `
                        <div class="provider-card">
                            <h4>
                                <span class="status-indicator ${statusClass}"></span>
                                ${safeProvider}
                            </h4>
                            <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin-top: 15px;">
                                <div>
                                    <strong>${stats.requests}</strong><br>
                                    <small>Requests</small>
                                </div>
                                <div>
                                    <strong>${successRate}%</strong><br>
                                    <small>Success Rate</small>
                                </div>
                                <div>
                                    <strong>${stats.avg_time.toFixed(2)}s</strong><br>
                                    <small>Avg Time</small>
                                </div>
                                <div>
                                    <strong>$${stats.total_cost.toFixed(4)}</strong><br>
                                    <small>Total Cost</small>
                                </div>
                            </div>
                        </div>
                    `;
                }
                
                providersGrid.innerHTML = html;
            }
            
            async function refreshDashboard() {
                const data = await fetchDashboardData();
                if (data) {
                    updateStatsGrid(data.stats);
                    updateRequestChart(data.trends);
                    updateCostChart(data.trends);
                    updateProvidersGrid(data.providers);
                }
            }
            
            // Initial load and auto-refresh every 30 seconds
            refreshDashboard();
            setInterval(refreshDashboard, 30000);
        </script>
    </body>
    </html>
    """
    return HTMLResponse(content=html_content)


@router.get("/trends")
async def get_trends(
    hours: int = 24, metrics: MetricsCollector = Depends(get_metrics_collector)
):
    """Get trend data for dashboard charts"""
    try:
        trends = metrics.get_hourly_stats(hours)
        return trends
    except Exception as e:
        logger.error("Failed to get trends", error=str(e))
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/performance")
async def get_performance_report(
    metrics: MetricsCollector = Depends(get_metrics_collector),
):
    """Get comprehensive performance report"""
    try:
        report = metrics.get_performance_report()
        return report
    except Exception as e:
        logger.error("Failed to get performance report", error=str(e))
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/costs")
async def get_cost_breakdown(
    metrics: MetricsCollector = Depends(get_metrics_collector),
):
    """Get detailed cost breakdown"""
    try:
        costs = metrics.get_cost_breakdown()
        return costs
    except Exception as e:
        logger.error("Failed to get cost breakdown", error=str(e))
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/queue-status")
async def get_queue_status(job_manager: JobManager = Depends(get_job_manager)):
    """Get job queue status"""
    try:
        queue_stats = await job_manager.get_queue_stats()
        return queue_stats
    except Exception as e:
        logger.error("Failed to get queue status", error=str(e))
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/system-health")
async def get_system_health(
    extraction_engine: ExtractionEngine = Depends(get_extraction_engine),
    job_manager: JobManager = Depends(get_job_manager),
    metrics: MetricsCollector = Depends(get_metrics_collector),
):
    """Get overall system health status"""
    try:
        provider_health = await extraction_engine.provider_manager.health_check()

        queue_stats = await job_manager.get_queue_stats()

        current_stats = metrics.get_stats()

        healthy_providers = sum(1 for health in provider_health.values() if health)
        total_providers = len(provider_health)

        queue_health = queue_stats.get("processing", 0) < 100

        overall_health = "healthy"
        if healthy_providers == 0:
            overall_health = "critical"
        elif healthy_providers < total_providers or not queue_health:
            overall_health = "warning"

        return {
            "status": overall_health,
            "timestamp": datetime.utcnow().isoformat(),
            "components": {
                "llm_providers": {
                    "status": "healthy" if healthy_providers > 0 else "critical",
                    "healthy_count": healthy_providers,
                    "total_count": total_providers,
                    "details": provider_health,
                },
                "job_queue": {
                    "status": "healthy" if queue_health else "warning",
                    "details": queue_stats,
                },
                "metrics": {
                    "status": "healthy",
                    "total_requests": current_stats.total_requests,
                    "success_rate": current_stats.successful_extractions
                    / max(current_stats.total_requests, 1),
                },
            },
        }

    except Exception as e:
        logger.error("Failed to get system health", error=str(e))
        return {
            "status": "critical",
            "timestamp": datetime.utcnow().isoformat(),
            "error": str(e),
        }


@router.get("/export")
async def export_metrics(
    format: str = "json", metrics: MetricsCollector = Depends(get_metrics_collector)
):
    """Export metrics in specified format"""
    try:
        if format.lower() not in ["json", "csv"]:
            raise HTTPException(status_code=400, detail="Supported formats: json, csv")

        exported_data = metrics.export_metrics(format)

        if format.lower() == "csv":
            from fastapi.responses import PlainTextResponse

            return PlainTextResponse(
                content=exported_data,
                media_type="text/csv",
                headers={"Content-Disposition": "attachment; filename=metrics.csv"},
            )
        else:
            return json.loads(exported_data)

    except Exception as e:
        logger.error("Failed to export metrics", format=format, error=str(e))
        raise HTTPException(status_code=500, detail=str(e))
