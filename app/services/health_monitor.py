"""HealthMonitor — 系统健康监控与降级（Design 16/30）

CPU/内存/Redis连通性检查，CPU>80%限流，Redis不可达降级。
不依赖 psutil/redis，用 Protocol 注入检测器。
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional, Protocol

logger = logging.getLogger(__name__)


class HealthStatus(str, Enum):
    HEALTHY = "healthy"
    DEGRADED = "degraded"       # CPU>80%
    CRITICAL = "critical"       # Redis不可达


@dataclass
class HealthReport:
    """健康检查报告"""
    timestamp: float = 0.0
    cpu_percent: float = 0.0
    memory_percent: float = 0.0
    redis_connected: bool = True
    status: HealthStatus = HealthStatus.HEALTHY
    warnings: list[str] = field(default_factory=list)

    def __post_init__(self):
        self.timestamp = self.timestamp or time.time()


class SystemChecker(Protocol):
    """系统指标检查协议（测试时 Mock，生产时接 psutil/redis）"""
    def get_cpu_percent(self) -> float: ...
    def get_memory_percent(self) -> float: ...
    def check_redis(self) -> bool: ...


class _DefaultSystemChecker:
    """默认系统检查器（无 psutil/redis 依赖，返回安全默认值）"""

    def get_cpu_percent(self) -> float:
        try:
            import psutil
            return psutil.cpu_percent(interval=0.1)
        except ImportError:
            return 0.0

    def get_memory_percent(self) -> float:
        try:
            import psutil
            return psutil.virtual_memory().percent
        except ImportError:
            return 0.0

    def check_redis(self) -> bool:
        try:
            import redis
            client = redis.Redis(host='localhost', port=6379, db=0)
            return client.ping()
        except Exception as e:
            logger.debug("Redis health check failed: %s", e)
            return False


class HealthMonitor:
    """系统健康监控与降级（Design 16/30）

    功能:
    1. 检查 CPU/内存/Redis 状态
    2. CPU>80% → 降级（degraded）+ 触发限流回调
    3. Redis不可达 → 严重（critical）+ 触发降级回调
    4. 支持自定义检查器（Protocol 注入）
    """

    CPU_THRESHOLD = 80.0
    MEMORY_THRESHOLD = 90.0

    def __init__(
        self,
        checker: Optional[SystemChecker] = None,
        on_throttle: Optional[callable] = None,
        on_degrade: Optional[callable] = None,
    ):
        self._checker = checker or _DefaultSystemChecker()
        self._on_throttle = on_throttle
        self._on_degrade = on_degrade
        self._degraded_mode = False
        self._last_report: Optional[HealthReport] = None

    def check(self) -> HealthReport:
        """执行健康检查"""
        cpu = self._checker.get_cpu_percent()
        memory = self._checker.get_memory_percent()
        redis_ok = self._checker.check_redis()

        report = HealthReport(
            cpu_percent=cpu,
            memory_percent=memory,
            redis_connected=redis_ok,
            status=HealthStatus.HEALTHY,
        )

        # CPU 过载
        if cpu > self.CPU_THRESHOLD:
            report.status = HealthStatus.DEGRADED
            report.warnings.append(f"CPU 过载 {cpu:.1f}% ≥ {self.CPU_THRESHOLD}%")
            self._handle_throttle(report)

        # 内存过载
        if memory > self.MEMORY_THRESHOLD:
            if report.status == HealthStatus.HEALTHY:
                report.status = HealthStatus.DEGRADED
            report.warnings.append(f"内存过载 {memory:.1f}% ≥ {self.MEMORY_THRESHOLD}%")

        # Redis 不可达
        if not redis_ok:
            report.status = HealthStatus.CRITICAL
            report.warnings.append("Redis 不可达，数据同步暂停")
            self._handle_degrade(report)

        self._last_report = report
        logger.info("Health check: status=%s cpu=%.1f%% mem=%.1f%% redis=%s",
                     report.status.value, cpu, memory, redis_ok)
        return report

    @property
    def degraded_mode(self) -> bool:
        return self._degraded_mode

    def get_last_report(self) -> Optional[HealthReport]:
        return self._last_report

    def _handle_throttle(self, report: HealthReport) -> None:
        if self._on_throttle:
            self._on_throttle(report)

    def _handle_degrade(self, report: HealthReport) -> None:
        self._degraded_mode = True
        if self._on_degrade:
            self._on_degrade(report)
