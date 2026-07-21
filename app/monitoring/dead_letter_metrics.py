"""死信 Prometheus 告警模块 — 零外部依赖

提供:
- DeadLetterMetrics: 在内存中按标签(event_type/agent_id/error_type)计数
- on_dead_letter 回调: 可直接注入 EventBus(on_dead_letter=...)
- 暴露为字典/JSON(供 FastAPI /metrics 端点或 Prometheus text 格式)
"""
from __future__ import annotations

import logging
import time
from collections import defaultdict
from threading import Lock
from typing import Any, Dict, List, Optional

from app.event_bus import DeadLetter

logger = logging.getLogger(__name__)


class DeadLetterMetrics:
    """死信指标收集器

    用法:
        metrics = DeadLetterMetrics()
        bus = EventBus.get_instance(on_dead_letter=metrics.on_dead_letter)
        # --- 生产运行中自动计数 ---
        print(metrics.to_dict())  # 导出为字典
        print(metrics.to_prometheus_text())  # Prometheus text 格式(可选)
    """

    def __init__(self):
        self._lock = Lock()
        self._total: int = 0
        # 按维度计数
        self._by_type: Dict[str, int] = defaultdict(int)
        self._by_agent: Dict[str, int] = defaultdict(int)
        self._by_error: Dict[str, int] = defaultdict(int)
        self._recent: List[dict] = []  # 最近 20 条死信摘要
        self._started_at: float = time.time()

    def on_dead_letter(self, dl: DeadLetter) -> None:
        """死信回调 — 供 EventBus(on_dead_letter=...) 注入"""
        with self._lock:
            self._total += 1
            self._by_type[dl.type.value] += 1
            self._by_agent[dl.agent_id] += 1
            self._by_error[dl.error_type] += 1
            self._recent.append(dl.to_dict())
            if len(self._recent) > 20:
                self._recent = self._recent[-20:]
        logger.warning(
            "Dead letter #%d: type=%s agent=%s error=%s",
            self._total, dl.type.value, dl.agent_id, dl.error_type,
            extra={"event_id": dl.event_id, "error_type": dl.error_type,
                   "agent_id": dl.agent_id},
        )

    def to_dict(self) -> dict:
        """导出为字典（供 /metrics 端点 JSON 格式）"""
        with self._lock:
            return {
                "total": self._total,
                "uptime_seconds": time.time() - self._started_at,
                "by_event_type": dict(self._by_type),
                "by_agent": dict(self._by_agent),
                "by_error_type": dict(self._by_error),
                "recent": list(self._recent),
            }

    def to_prometheus_text(self) -> str:
        """导出为 Prometheus text 格式（可选暴露给 Prometheus scraper）"""
        with self._lock:
            lines = [
                f"# HELP breaker_dead_letters_total Total dead letter count",
                f"# TYPE breaker_dead_letters_total counter",
                f"breaker_dead_letters_total {self._total}",
                f"# HELP breaker_uptime_seconds Process uptime",
                f"# TYPE breaker_uptime_seconds gauge",
                f"breaker_uptime_seconds {time.time() - self._started_at:.1f}",
            ]
            for type_name, count in self._by_type.items():
                lines.append(
                    f'breaker_dead_letters{{dimension="event_type",'
                    f'value="{type_name}"}} {count}'
                )
            for agent_name, count in self._by_agent.items():
                lines.append(
                    f'breaker_dead_letters{{dimension="agent",'
                    f'value="{agent_name}"}} {count}'
                )
            for error_name, count in self._by_error.items():
                lines.append(
                    f'breaker_dead_letters{{dimension="error_type",'
                    f'value="{error_name}"}} {count}'
                )
            return "\n".join(lines) + "\n"

    def reset(self) -> None:
        """重置计数器（测试用）"""
        with self._lock:
            self._total = 0
            self._by_type.clear()
            self._by_agent.clear()
            self._by_error.clear()
            self._recent.clear()
            self._started_at = time.time()
