"""Tests for TopicAgent circuit breaker integration — T-02"""
from __future__ import annotations

import pytest
from unittest.mock import MagicMock

from app.agents.topic_agent import TopicAgent, DefaultHotDataProvider
from app.services.circuit_breaker import CircuitBreaker, CircuitState
from app.event_bus import EventType


# ============== 测试辅助 ==============

class FailingHotProvider:
    """总是抛异常的热度提供者"""
    def __init__(self, n_failures=3):
        self.call_count = 0
        self.n_failures = n_failures

    def get_hot_data(self, keyword: str, market: str = "cn") -> dict:
        self.call_count += 1
        if self.call_count <= self.n_failures:
            raise ConnectionError("API timeout")
        return {"search_hot": 0.8, "recommend_hot": 0.7, "growth_rate": 0.5}


class StableHotProvider:
    """稳定返回数据的热度提供者"""
    def get_hot_data(self, keyword: str, market: str = "cn") -> dict:
        return {"search_hot": 0.8, "recommend_hot": 0.7, "growth_rate": 0.5}


def make_agent_with_cb(cb: CircuitBreaker, hot_provider=None) -> TopicAgent:
    """构造带 circuit_breaker 的 TopicAgent"""
    config = {
        "weights": {"H_history": 0.20, "R_hot": 0.20, "T_match": 0.20,
                    "U_fit": 0.15, "S_search": 0.15, "S_localization": 0.10},
        "thresholds": {"min_score": 0.40, "recommended_score": 0.65, "excellent_score": 0.80},
        "R_hot_subfactors": {"search_share": 0.40, "recommend_share": 0.40, "growth_share": 0.20},
    }
    hot_prov = hot_provider or StableHotProvider()
    cb_dict = {"hot_provider": cb}
    return TopicAgent(
        config=config,
        hot_provider=hot_prov,
        circuit_breakers=cb_dict,
    )


# ============== get_source_statuses ==============

class TestGetSourceStatuses:

    def test_empty_when_no_circuit_breakers(self):
        agent = TopicAgent(config={"weights": {}})
        assert agent.get_source_statuses() == []

    def test_returns_all_cb_statuses(self):
        cb1 = CircuitBreaker("hot_provider")
        cb2 = CircuitBreaker("search_provider")
        agent = TopicAgent(
            config={"weights": {}},
            circuit_breakers={"hot_provider": cb1, "search_provider": cb2},
        )
        statuses = agent.get_source_statuses()
        assert len(statuses) == 2
        names = {s["name"] for s in statuses}
        assert names == {"hot_provider", "search_provider"}

    def test_reflects_open_state(self):
        cb = CircuitBreaker("hot_provider", failure_threshold=2)
        agent = make_agent_with_cb(cb, hot_provider=FailingHotProvider(n_failures=10))
        agent.fetch_hot_data("test", "cn")  # fail
        agent.fetch_hot_data("test", "cn")  # fail → OPEN
        statuses = agent.get_source_statuses()
        assert statuses[0]["state"] == "open"


# ============== fetch_hot_data ==============

class TestFetchHotData:

    def test_success_returns_data(self):
        cb = CircuitBreaker("hot_provider", failure_threshold=3)
        agent = make_agent_with_cb(cb)
        result = agent.fetch_hot_data("test_keyword", "cn")
        assert result is not None
        assert result["search_hot"] == 0.8

    def test_single_failure_returns_none(self):
        cb = CircuitBreaker("hot_provider", failure_threshold=3)
        agent = make_agent_with_cb(cb, hot_provider=FailingHotProvider(n_failures=1))
        result = agent.fetch_hot_data("test_keyword", "cn")
        assert result is None
        assert cb.failure_count == 1

    def test_threshold_failures_triggers_open(self):
        cb = CircuitBreaker("hot_provider", failure_threshold=3)
        agent = make_agent_with_cb(cb, hot_provider=FailingHotProvider(n_failures=10))
        for _ in range(3):
            agent.fetch_hot_data("test_keyword", "cn")
        assert cb.state == CircuitState.OPEN

    def test_open_blocks_further_calls(self):
        cb = CircuitBreaker("hot_provider", failure_threshold=2, recovery_timeout=999)
        provider = FailingHotProvider(n_failures=10)
        agent = make_agent_with_cb(cb, hot_provider=provider)
        agent.fetch_hot_data("test", "cn")
        agent.fetch_hot_data("test", "cn")
        initial_calls = provider.call_count
        # 第三次调用应该被熔断，不会调用 provider
        result = agent.fetch_hot_data("test", "cn")
        assert result is None
        assert provider.call_count == initial_calls  # 未增加

    def test_no_cb_returns_directly(self):
        """无 circuit_breaker 配置时，fetch 直接调用 provider"""
        agent = TopicAgent(
            config={"weights": {}},
            hot_provider=StableHotProvider(),
        )
        result = agent.fetch_hot_data("test", "cn")
        assert result is not None
        assert result["search_hot"] == 0.8


# ============== EventBus 事件集成 ==============

class TestCircuitBreakerEvents:

    def test_publishes_tripped_event_on_open(self):
        cb = CircuitBreaker("hot_provider", failure_threshold=2)
        mock_bus = MagicMock()
        agent = make_agent_with_cb(cb, hot_provider=FailingHotProvider(n_failures=10))
        agent._bus = mock_bus
        agent.fetch_hot_data("test", "cn")  # fail 1
        agent.fetch_hot_data("test", "cn")  # fail 2 → OPEN
        # 验证发布了 CIRCUIT_BREAKER_TRIPPED 事件
        tripped_calls = [
            c for c in mock_bus.publish.call_args_list
            if c[0][0] == EventType.CIRCUIT_BREAKER_TRIPPED
        ]
        assert len(tripped_calls) >= 1

    def test_publishes_degraded_event_when_blocked(self):
        cb = CircuitBreaker("hot_provider", failure_threshold=1, recovery_timeout=999)
        mock_bus = MagicMock()
        agent = make_agent_with_cb(cb, hot_provider=FailingHotProvider(n_failures=10))
        agent._bus = mock_bus
        agent.fetch_hot_data("test", "cn")  # fail → OPEN
        mock_bus.publish.reset_mock()
        agent.fetch_hot_data("test", "cn")  # blocked → DATA_SOURCE_DEGRADED
        degraded_calls = [
            c for c in mock_bus.publish.call_args_list
            if c[0][0] == EventType.DATA_SOURCE_DEGRADED
        ]
        assert len(degraded_calls) == 1


# ============== 构造函数兼容性 ==============

class TestBackwardsCompat:

    def test_existing_constructor_still_works(self):
        """不传 circuit_breakers 时行为不变"""
        agent = TopicAgent(
            config={"weights": {}, "thresholds": {}},
            hot_provider=StableHotProvider(),
        )
        assert agent.circuit_breakers == {}
        assert agent.fallback_sources == {}

    def test_with_kwargs(self):
        agent = TopicAgent(
            config={"weights": {}},
            circuit_breakers={"cb1": CircuitBreaker("cb1")},
            fallback_sources={"cb1": "cb2"},
        )
        assert "cb1" in agent.circuit_breakers
        assert agent.fallback_sources["cb1"] == "cb2"
