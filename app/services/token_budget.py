"""TokenBudgetManager — Token 预算管理（Design 18/31）

每日 10 万额度，超限自动限流。
不依赖 Redis，用内存 dict + 日期 key 实现。
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Optional, Callable

logger = logging.getLogger(__name__)


@dataclass
class TokenUsage:
    """单次 Token 使用记录"""
    agent: str
    tokens: int
    timestamp: float = 0.0

    def __post_init__(self):
        self.timestamp = self.timestamp or time.time()


@dataclass
class BudgetStatus:
    """预算状态"""
    daily_budget: int
    weekly_budget: int
    daily_used: int
    weekly_used: int
    daily_remaining: int
    weekly_remaining: int
    is_over_daily: bool
    is_over_weekly: bool


class TokenBudgetManager:
    """Token 预算管理（Design 18/31）

    功能:
    1. 记录 Agent 的 token 使用量
    2. 检查是否超预算
    3. 超限触发限流回调

    不依赖 Redis，用内存 dict + 日期 key。
    """

    def __init__(
        self,
        daily_budget: int = 100_000,
        weekly_budget: int = 500_000,
        on_throttle: Optional[Callable[[str], None]] = None,
    ):
        self.daily_budget = daily_budget
        self.weekly_budget = weekly_budget
        self._on_throttle = on_throttle
        # {date_str: {agent: tokens}}
        self._daily_usage: dict[str, dict[str, int]] = {}
        self._throttled = False

    def record_usage(self, agent: str, tokens: int) -> None:
        """记录 Agent 的 token 使用量"""
        today = self._today_key()
        if today not in self._daily_usage:
            self._daily_usage[today] = {}
        self._daily_usage[today][agent] = self._daily_usage[today].get(agent, 0) + tokens

        # 检查是否超预算
        if self._exceeded_daily_budget() and not self._throttled:
            self._trigger_throttle("daily")

    def get_daily_usage(self, date: Optional[str] = None) -> dict[str, int]:
        """获取某日各 Agent 使用量"""
        key = date or self._today_key()
        return dict(self._daily_usage.get(key, {}))

    def get_daily_total(self, date: Optional[str] = None) -> int:
        """获取某日总使用量"""
        usage = self.get_daily_usage(date)
        return sum(usage.values())

    def get_weekly_total(self) -> int:
        """获取本周总使用量"""
        total = 0
        for i in range(7):
            key = self._date_key_days_ago(i)
            total += self.get_daily_total(key)
        return total

    def get_status(self) -> BudgetStatus:
        """获取预算状态"""
        daily_used = self.get_daily_total()
        weekly_used = self.get_weekly_total()
        return BudgetStatus(
            daily_budget=self.daily_budget,
            weekly_budget=self.weekly_budget,
            daily_used=daily_used,
            weekly_used=weekly_used,
            daily_remaining=max(0, self.daily_budget - daily_used),
            weekly_remaining=max(0, self.weekly_budget - weekly_used),
            is_over_daily=daily_used > self.daily_budget,
            is_over_weekly=weekly_used > self.weekly_budget,
        )

    def is_throttled(self) -> bool:
        """是否正在限流"""
        return self._throttled

    def reset_throttle(self) -> None:
        """重置限流状态（新的一天开始时调用）"""
        self._throttled = False

    def _exceeded_daily_budget(self) -> bool:
        return self.get_daily_total() > self.daily_budget

    def _trigger_throttle(self, reason: str) -> None:
        """触发限流"""
        self._throttled = True
        logger.warning("Token budget exceeded (%s): daily=%d/%d",
                        reason, self.get_daily_total(), self.daily_budget)
        if self._on_throttle:
            self._on_throttle(reason)

    @staticmethod
    def _today_key() -> str:
        import datetime
        return datetime.date.today().isoformat()

    @staticmethod
    def _date_key_days_ago(days: int) -> str:
        import datetime
        return (datetime.date.today() - datetime.timedelta(days=days)).isoformat()
