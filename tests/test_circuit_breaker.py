"""Tests for CircuitBreaker — TDD for T-01"""
from __future__ import annotations

import time

import pytest

from app.services.circuit_breaker import CircuitBreaker, CircuitState


class TestCircuitBreakerInit:
    """初始化测试"""

    def test_default_closed(self):
        cb = CircuitBreaker("test_source")
        assert cb.state == CircuitState.CLOSED
        assert cb.failure_count == 0
        assert cb.success_count == 0
        assert cb.last_failure_time is None

    def test_custom_params(self):
        cb = CircuitBreaker("api", failure_threshold=5, recovery_timeout=60)
        assert cb.failure_threshold == 5
        assert cb.recovery_timeout == 60

    def test_name(self):
        cb = CircuitBreaker("douyin_hot")
        assert cb.name == "douyin_hot"


class TestCircuitBreakerTransitions:
    """状态转换测试"""

    def test_closed_allows_execute(self):
        cb = CircuitBreaker("test")
        assert cb.can_execute() is True

    def test_record_success_keeps_closed(self):
        cb = CircuitBreaker("test")
        cb.record_success()
        assert cb.state == CircuitState.CLOSED
        assert cb.success_count == 1

    def test_single_failure_keeps_closed(self):
        cb = CircuitBreaker("test", failure_threshold=3)
        cb.record_failure()
        assert cb.state == CircuitState.CLOSED
        assert cb.failure_count == 1
        assert cb.last_failure_time is not None

    def test_two_failures_keep_closed(self):
        cb = CircuitBreaker("test", failure_threshold=3)
        cb.record_failure()
        cb.record_failure()
        assert cb.state == CircuitState.CLOSED
        assert cb.failure_count == 2

    def test_threshold_failures_trip_to_open(self):
        cb = CircuitBreaker("test", failure_threshold=3)
        for _ in range(3):
            cb.record_failure()
        assert cb.state == CircuitState.OPEN
        assert cb.failure_count == 3

    def test_open_blocks_execute(self):
        cb = CircuitBreaker("test", failure_threshold=3, recovery_timeout=999)
        for _ in range(3):
            cb.record_failure()
        assert cb.can_execute() is False

    def test_record_failure_above_threshold_stays_open(self):
        cb = CircuitBreaker("test", failure_threshold=3)
        for _ in range(5):
            cb.record_failure()
        assert cb.state == CircuitState.OPEN
        assert cb.failure_count == 5


class TestCircuitBreakerRecovery:
    """HALF_OPEN → CLOSED 恢复测试"""

    def test_should_not_attempt_recovery_before_timeout(self):
        cb = CircuitBreaker("test", failure_threshold=3, recovery_timeout=300)
        cb.record_failure()
        cb.record_failure()
        cb.record_failure()
        assert cb.should_attempt_recovery() is False
        assert cb.can_execute() is False

    def test_should_attempt_recovery_after_timeout(self):
        cb = CircuitBreaker("test", failure_threshold=3, recovery_timeout=0)
        cb.record_failure()
        cb.record_failure()
        cb.record_failure()
        assert cb.should_attempt_recovery() is True

    def test_success_during_half_open_resets_to_closed(self):
        cb = CircuitBreaker("test", failure_threshold=3, recovery_timeout=0)
        for _ in range(3):
            cb.record_failure()
        assert cb.state == CircuitState.OPEN
        # 触发 recovery 检查
        cb.can_execute()  # OPEN → HALF_OPEN
        assert cb.state == CircuitState.HALF_OPEN
        assert cb.can_execute() is True
        # 试探成功
        cb.record_success()
        assert cb.state == CircuitState.CLOSED
        assert cb.failure_count == 0

    def test_failure_during_half_open_returns_to_open(self):
        cb = CircuitBreaker("test", failure_threshold=3, recovery_timeout=0)
        for _ in range(3):
            cb.record_failure()
        cb.can_execute()  # → HALF_OPEN
        cb.record_failure()
        assert cb.state == CircuitState.OPEN

    def test_success_in_closed_does_not_reset_failure_count_if_below_threshold(self):
        """Closed 状态下 record_success 也会清零 failure_count"""
        cb = CircuitBreaker("test", failure_threshold=5)
        cb.record_failure()
        cb.record_failure()
        assert cb.failure_count == 2
        cb.record_success()
        assert cb.failure_count == 0


class TestCircuitBreakerStatus:
    """status 属性测试"""

    def test_status_returns_dict(self):
        cb = CircuitBreaker("test_source", failure_threshold=3, recovery_timeout=300)
        status = cb.status
        assert status["name"] == "test_source"
        assert status["state"] == "closed"
        assert status["failure_count"] == 0
        assert status["failure_threshold"] == 3
        assert status["recovery_timeout"] == 300

    def test_status_reflects_open(self):
        cb = CircuitBreaker("test")
        for _ in range(3):
            cb.record_failure()
        assert cb.status["state"] == "open"

    def test_reset_returns_to_closed(self):
        cb = CircuitBreaker("test", failure_threshold=3, recovery_timeout=999)
        for _ in range(3):
            cb.record_failure()
        assert cb.state == CircuitState.OPEN
        cb.reset()
        assert cb.state == CircuitState.CLOSED
        assert cb.failure_count == 0
        assert cb.can_execute() is True
