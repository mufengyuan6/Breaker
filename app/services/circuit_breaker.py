"""CircuitBreaker — 三状态熔断器（Design 2.6.1, P0, ~35行）

借鉴 Hystrix，保护外部 API 调用：consecutive failures → OPEN → timeout → HALF_OPEN → success → CLOSED
"""
from __future__ import annotations

import logging
import time
from enum import Enum
from typing import Optional

logger = logging.getLogger(__name__)


class CircuitState(Enum):
    CLOSED = "closed"           # 正常，请求直通
    OPEN = "open"               # 熔断中，拒绝请求
    HALF_OPEN = "half_open"     # 试探恢复，允许一次请求


class CircuitBreaker:
    """三状态熔断器

    状态转换：
      CLOSED ──(连续失败 >= failure_threshold)──→ OPEN
      OPEN   ──(距上次失败 >= recovery_timeout)──→ HALF_OPEN（允许试探）
      HALF_OPEN ──(试探成功)──→ CLOSED（恢复）
      HALF_OPEN ──(试探失败)──→ OPEN（重新熔断）

    Examples:
        cb = CircuitBreaker("douyin_hot", failure_threshold=3, recovery_timeout=300)
        if cb.can_execute():
            try:
                result = await fetch_data()
                cb.record_success()
            except Exception:
                cb.record_failure()
                raise
    """

    def __init__(self, name: str, failure_threshold: int = 3,
                 recovery_timeout: int = 300):
        self.name = name
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout

        self.state = CircuitState.CLOSED
        self.failure_count = 0
        self.last_failure_time: Optional[float] = None
        self.success_count = 0

    def record_success(self):
        """记录一次成功调用

        返回值:
            None — 正常，或 CircuitState.CLOSED — 从 HALF_OPEN 恢复
        """
        self.failure_count = 0
        prev_state = self.state
        if self.state == CircuitState.HALF_OPEN:
            self.state = CircuitState.CLOSED
            self.success_count += 1
            logger.info(
                "CircuitBreaker[%s] recovered: HALF_OPEN → CLOSED", self.name
            )
            return CircuitState.CLOSED
        self.success_count += 1
        return None

    def record_failure(self):
        """记录一次失败调用

        返回值:
            None — 正常计数，或 CircuitState.OPEN — 刚刚触发熔断
        """
        self.failure_count += 1
        self.last_failure_time = time.time()
        prev_state = self.state

        if self.failure_count >= self.failure_threshold:
            if self.state != CircuitState.OPEN:
                self.state = CircuitState.OPEN
                logger.warning(
                    "CircuitBreaker[%s] tripped: failures=%d ≥ threshold=%d",
                    self.name, self.failure_count, self.failure_threshold
                )
                return CircuitState.OPEN
            return CircuitState.OPEN

        return None

    def should_attempt_recovery(self) -> bool:
        """是否该从 OPEN 进入 HALF_OPEN 试探"""
        if self.state != CircuitState.OPEN:
            return False
        if self.last_failure_time is None:
            return True
        elapsed = time.time() - self.last_failure_time
        return elapsed >= self.recovery_timeout

    def can_execute(self) -> bool:
        """是否允许执行请求

        如果状态是 OPEN 但已过超时，自动切到 HALF_OPEN 允许试探。
        """
        if self.state == CircuitState.CLOSED:
            return True
        if self.state == CircuitState.HALF_OPEN:
            return True
        if self.state == CircuitState.OPEN and self.should_attempt_recovery():
            self.state = CircuitState.HALF_OPEN
            logger.info(
                "CircuitBreaker[%s] entering HALF_OPEN for recovery probe", self.name
            )
            return True
        return False

    @property
    def status(self) -> dict:
        """返回当前状态快照（供 API 端点查询）"""
        return {
            "name": self.name,
            "state": self.state.value,
            "failure_count": self.failure_count,
            "success_count": self.success_count,
            "last_failure_time": self.last_failure_time,
            "failure_threshold": self.failure_threshold,
            "recovery_timeout": self.recovery_timeout,
        }

    def reset(self):
        """强制重置到 CLOSED 状态（运维用）"""
        self.state = CircuitState.CLOSED
        self.failure_count = 0
        self.last_failure_time = None
