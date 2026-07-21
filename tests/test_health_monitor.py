"""HealthMonitor 测试"""
from __future__ import annotations

import pytest

from app.services.health_monitor import (
    HealthMonitor, HealthReport, HealthStatus,
)


class MockChecker:
    """Mock 系统检查器"""
    def __init__(self, cpu=10.0, memory=30.0, redis=True):
        self._cpu = cpu
        self._memory = memory
        self._redis = redis

    def get_cpu_percent(self): return self._cpu
    def get_memory_percent(self): return self._memory
    def check_redis(self): return self._redis


class TestHealthy:

    def test_healthy_when_all_normal(self):
        monitor = HealthMonitor(checker=MockChecker(cpu=10, memory=30, redis=True))
        report = monitor.check()
        assert report.status == HealthStatus.HEALTHY
        assert report.cpu_percent == 10
        assert report.memory_percent == 30
        assert report.redis_connected is True
        assert len(report.warnings) == 0


class TestDegraded:

    def test_degraded_on_high_cpu(self):
        monitor = HealthMonitor(checker=MockChecker(cpu=85, memory=30, redis=True))
        report = monitor.check()
        assert report.status == HealthStatus.DEGRADED
        assert any("CPU" in w for w in report.warnings)

    def test_degraded_on_high_memory(self):
        monitor = HealthMonitor(checker=MockChecker(cpu=10, memory=95, redis=True))
        report = monitor.check()
        assert report.status == HealthStatus.DEGRADED
        assert any("内存" in w for w in report.warnings)

    def test_throttle_callback_on_high_cpu(self):
        throttled = []
        monitor = HealthMonitor(
            checker=MockChecker(cpu=85),
            on_throttle=lambda r: throttled.append(r),
        )
        monitor.check()
        assert len(throttled) == 1


class TestCritical:

    def test_critical_on_redis_down(self):
        monitor = HealthMonitor(checker=MockChecker(cpu=10, memory=30, redis=False))
        report = monitor.check()
        assert report.status == HealthStatus.CRITICAL
        assert report.redis_connected is False
        assert any("Redis" in w for w in report.warnings)

    def test_degrade_callback_on_redis_down(self):
        degraded = []
        monitor = HealthMonitor(
            checker=MockChecker(redis=False),
            on_degrade=lambda r: degraded.append(r),
        )
        monitor.check()
        assert len(degraded) == 1
        assert monitor.degraded_mode is True

    def test_critical_overrides_degraded(self):
        """CPU高+Redis不可达 → critical（不是 degraded）"""
        monitor = HealthMonitor(checker=MockChecker(cpu=85, redis=False))
        report = monitor.check()
        assert report.status == HealthStatus.CRITICAL


class TestLastReport:

    def test_last_report_stored(self):
        monitor = HealthMonitor(checker=MockChecker())
        monitor.check()
        assert monitor.get_last_report() is not None
        assert monitor.get_last_report().status == HealthStatus.HEALTHY

    def test_no_report_before_check(self):
        monitor = HealthMonitor(checker=MockChecker())
        assert monitor.get_last_report() is None
