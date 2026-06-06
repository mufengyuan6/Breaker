"""
Web Scraping Toolkit v2 — 多进程 Worker 进程池 + 加权决策 + 自动降级 + URL 发现

子模块：
- worker_pool: 多进程浏览器 Worker 进程池
- core: 核心调度逻辑（加权评分 + 降级链 + 真实执行）
"""

from .worker_pool import BrowserWorkerPool, TaskConfig, WorkerInfo, WorkerStatus, create_pool
from .core import (
    ScrapingScheduler,
    ScrapingTask,
    ToolType,
    ToolScore,
    ToolScorer,
    scrape_urls,
    scrape_by_query,
    scrape_site,
)

__all__ = [
    'BrowserWorkerPool', 'TaskConfig', 'WorkerInfo', 'WorkerStatus', 'create_pool',
    'ScrapingScheduler', 'ScrapingTask', 'ToolType', 'ToolScore', 'ToolScorer',
    'scrape_urls', 'scrape_by_query', 'scrape_site',
]