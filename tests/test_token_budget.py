"""TokenBudgetManager 测试"""
from __future__ import annotations

import pytest

from app.services.token_budget import TokenBudgetManager, BudgetStatus


class TestRecordUsage:

    def test_record_single_agent(self, manager):
        manager.record_usage("topic_agent", 1000)
        usage = manager.get_daily_usage()
        assert usage["topic_agent"] == 1000

    def test_record_multiple_agents(self, manager):
        manager.record_usage("topic_agent", 1000)
        manager.record_usage("produce_agent", 2000)
        total = manager.get_daily_total()
        assert total == 3000

    def test_record_accumulates(self, manager):
        manager.record_usage("topic_agent", 1000)
        manager.record_usage("topic_agent", 500)
        assert manager.get_daily_usage()["topic_agent"] == 1500


class TestBudgetStatus:

    def test_status_under_budget(self, manager):
        manager.record_usage("topic_agent", 1000)
        status = manager.get_status()
        assert status.is_over_daily is False
        assert status.daily_used == 1000
        assert status.daily_remaining == 99_000

    def test_status_over_daily_budget(self, manager):
        manager.record_usage("topic_agent", 150_000)
        status = manager.get_status()
        assert status.is_over_daily is True
        assert status.daily_remaining == 0


class TestThrottle:

    def test_throttle_triggered_on_exceed(self):
        triggered = []
        manager = TokenBudgetManager(
            daily_budget=1000,
            on_throttle=lambda reason: triggered.append(reason),
        )
        manager.record_usage("topic_agent", 1500)
        assert manager.is_throttled() is True
        assert len(triggered) == 1
        assert triggered[0] == "daily"

    def test_no_throttle_under_budget(self, manager):
        manager.record_usage("topic_agent", 1000)
        assert manager.is_throttled() is False

    def test_throttle_fires_once(self):
        triggered = []
        manager = TokenBudgetManager(
            daily_budget=1000,
            on_throttle=lambda reason: triggered.append(reason),
        )
        manager.record_usage("topic_agent", 1500)
        manager.record_usage("produce_agent", 500)
        # 只触发一次
        assert len(triggered) == 1

    def test_reset_throttle(self):
        manager = TokenBudgetManager(daily_budget=1000)
        manager.record_usage("topic_agent", 1500)
        assert manager.is_throttled() is True
        manager.reset_throttle()
        assert manager.is_throttled() is False


class TestWeeklyBudget:

    def test_weekly_total_includes_today(self, manager):
        manager.record_usage("topic_agent", 5000)
        assert manager.get_weekly_total() >= 5000


class TestCustomBudget:

    def test_custom_daily_budget(self):
        manager = TokenBudgetManager(daily_budget=50_000, weekly_budget=200_000)
        status = manager.get_status()
        assert status.daily_budget == 50_000
        assert status.weekly_budget == 200_000


@pytest.fixture
def manager():
    return TokenBudgetManager()
