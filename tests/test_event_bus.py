"""EventBus 完整测试套件 (TDD: Red → Green)"""

import asyncio
import pytest
import time
import uuid
from typing import Any
from app.event_bus import EventBus, Event, EventType, EventHandler


# ============= Fixtures =============

@pytest.fixture(autouse=True)
def reset_bus():
    """每个测试前重置 EventBus 单例"""
    EventBus.reset_instance()
    yield
    EventBus.reset_instance()


@pytest.fixture
def bus():
    return EventBus.get_instance()


# ============= Event dataclass tests =============

class TestEventDataclass:
    """Event 数据类的基本行为"""

    def test_auto_set_timestamp(self):
        e = Event(type=EventType.DATA_COLLECTED, payload={"k": "v"})
        assert e.timestamp > 0
        assert isinstance(e.timestamp, float)

    def test_auto_set_event_id(self):
        e = Event(type=EventType.DATA_COLLECTED, payload={})
        assert e.event_id
        assert isinstance(e.event_id, str)
        # 必须是 UUID 格式
        uuid.UUID(e.event_id)

    def test_custom_timestamp_and_id_preserved(self):
        ts = 1000.0
        eid = "my-custom-id"
        e = Event(type=EventType.TOPIC_SELECTED, payload={},
                  timestamp=ts, event_id=eid)
        assert e.timestamp == ts
        assert e.event_id == eid


# ============= Singleton tests =============

class TestEventBusSingleton:

    def test_get_instance_returns_same(self):
        b1 = EventBus.get_instance()
        b2 = EventBus.get_instance()
        assert b1 is b2

    def test_reset_instance_creates_new(self):
        b1 = EventBus.get_instance()
        EventBus.reset_instance()
        b2 = EventBus.get_instance()
        assert b1 is not b2


# ============= Subscribe / Unsubscribe tests =============

class TestSubscribe:

    def test_subscribe_increments_count(self, bus):
        bus.subscribe("agent_a", [EventType.DATA_COLLECTED], lambda e: None)
        assert bus.subscriber_count(EventType.DATA_COLLECTED) == 1

    def test_subscribe_multiple_agents_same_type(self, bus):
        bus.subscribe("a", [EventType.DATA_COLLECTED], lambda e: None)
        bus.subscribe("b", [EventType.DATA_COLLECTED], lambda e: None)
        assert bus.subscriber_count(EventType.DATA_COLLECTED) == 2

    def test_subscribe_multiple_types(self, bus):
        bus.subscribe("agent_a",
                      [EventType.DATA_COLLECTED, EventType.TOPIC_SELECTED],
                      lambda e: None)
        assert bus.subscriber_count(EventType.DATA_COLLECTED) == 1
        assert bus.subscriber_count(EventType.TOPIC_SELECTED) == 1

    def test_unsubscribe_removes_agent_only(self, bus):
        counter = {"a": 0, "b": 0}
        bus.subscribe("a", [EventType.DATA_COLLECTED], lambda e: counter.update(a=1))
        bus.subscribe("b", [EventType.DATA_COLLECTED], lambda e: counter.update(b=1))
        bus.unsubscribe("a", [EventType.DATA_COLLECTED])
        assert bus.subscriber_count(EventType.DATA_COLLECTED) == 1

    def test_unsubscribe_nonexistent_agent_no_error(self, bus):
        bus.subscribe("a", [EventType.TOPIC_SELECTED], lambda e: None)
        bus.unsubscribe("nonexistent", [EventType.TOPIC_SELECTED])
        assert bus.subscriber_count(EventType.TOPIC_SELECTED) == 1

    def test_subscriber_count_zero_for_no_subscribers(self, bus):
        assert bus.subscriber_count(EventType.DATA_COLLECTED) == 0
        assert bus.subscriber_count(EventType.TOPIC_SELECTED) == 0


# ============= Sync publish tests =============

class TestSyncPublish:

    def test_publish_returns_event(self, bus):
        events = bus.publish(EventType.TOPIC_SELECTED, {"topic": "AI"}, source="test")
        assert len(events) == 1
        assert events[0].type == EventType.TOPIC_SELECTED
        assert events[0].payload == {"topic": "AI"}
        assert events[0].source == "test"

    def test_publish_triggers_sync_handler(self, bus):
        """同步 publish() 应触发所有注册的同步 handler"""
        results = []
        def handler(event: Event):
            results.append(event.payload)
        bus.subscribe("agent_a", [EventType.TOPIC_SELECTED], handler)
        bus.publish(EventType.TOPIC_SELECTED, {"data": 1}, source="test")
        assert len(results) == 1, "publish() 应触发同步 handler"
        assert results[0] == {"data": 1}

    def test_publish_multiple_subscribers(self, bus):
        """多个订阅者都应被同步 publish 触发"""
        results = []
        bus.subscribe("a", [EventType.TOPIC_SELECTED], lambda e: results.append("a"))
        bus.subscribe("b", [EventType.TOPIC_SELECTED], lambda e: results.append("b"))
        bus.publish(EventType.TOPIC_SELECTED, {}, source="test")
        assert len(results) == 2

    def test_publish_unrelated_type_not_triggered(self, bus):
        results = []
        def handler(event: Event):
            results.append(event.payload)
        bus.subscribe("agent_a", [EventType.TOPIC_SELECTED], handler)
        bus.publish(EventType.DATA_COLLECTED, {"data": 1}, source="test")
        assert len(results) == 0


# ============= Async publish tests =============

class TestAsyncPublish:

    @pytest.mark.asyncio
    async def test_publish_async_triggers_handler(self, bus):
        results = []
        async def handler(event: Event):
            results.append(event.payload)
        bus.subscribe("agent_a", [EventType.DATA_COLLECTED], handler)
        await bus.publish_async(EventType.DATA_COLLECTED, {"d": 1}, source="test")
        # 等待异步任务完成
        await asyncio.sleep(0.1)
        assert len(results) == 1
        assert results[0] == {"d": 1}

    @pytest.mark.asyncio
    async def test_publish_async_multiple_agents(self, bus):
        results = []
        async def a_h(event: Event):
            results.append("a")
        async def b_h(event: Event):
            results.append("b")
        bus.subscribe("a", [EventType.DATA_COLLECTED], a_h)
        bus.subscribe("b", [EventType.DATA_COLLECTED], b_h)
        await bus.publish_async(EventType.DATA_COLLECTED, {}, source="test")
        await asyncio.sleep(0.1)
        assert len(results) == 2

    @pytest.mark.asyncio
    async def test_publish_async_sync_handler_works_too(self, bus):
        """异步发布也支持同步 handler"""
        results = []
        def sync_handler(event: Event):
            results.append("sync")
        bus.subscribe("a", [EventType.TOPIC_SELECTED], sync_handler)
        await bus.publish_async(EventType.TOPIC_SELECTED, {}, source="test")
        await asyncio.sleep(0.1)
        assert len(results) == 1

    @pytest.mark.asyncio
    async def test_retry_on_failure(self, bus):
        """handler 失败时自动重试"""
        call_count = 0
        async def failing_handler(event: Event):
            nonlocal call_count
            call_count += 1
            if call_count < 3:  # 前两次抛异常
                raise ValueError("temporary failure")
        bus.subscribe("a", [EventType.DATA_COLLECTED], failing_handler)
        await bus.publish_async(EventType.DATA_COLLECTED, {}, source="test")
        await asyncio.sleep(0.5)
        # 应该重试直到成功（第3次成功）
        assert call_count == 3, f"Expected 3 calls, got {call_count}"

    @pytest.mark.asyncio
    async def test_retry_exhausted(self, bus):
        """重试耗尽后不抛异常只是记录日志"""
        call_count = 0
        async def always_fail(event: Event):
            nonlocal call_count
            call_count += 1
            raise RuntimeError("always fails")
        bus.subscribe("a", [EventType.DATA_COLLECTED], always_fail)
        # 不应该抛出异常
        await bus.publish_async(EventType.DATA_COLLECTED, {}, source="test")
        await asyncio.sleep(1.0)
        # max_retries=3 → 尝试 1+3=4 次
        assert call_count == 4, f"Expected 4 calls, got {call_count}"


# ============= Audit log tests =============

class TestAuditLog:

    def test_publish_adds_audit_entry(self, bus):
        bus.publish(EventType.TOPIC_SELECTED, {"t": "AI"}, source="topic_agent")
        log = bus.get_audit_log()
        assert len(log) == 1
        assert log[0]["type"] == "topic_selected"
        assert log[0]["source"] == "topic_agent"

    def test_multiple_events_in_audit_log(self, bus):
        bus.publish(EventType.TOPIC_SELECTED, {}, source="a")
        bus.publish(EventType.PRODUCTION_COMPLETED, {}, source="b")
        assert len(bus.get_audit_log()) == 2

    def test_clear_audit_log(self, bus):
        bus.publish(EventType.TOPIC_SELECTED, {}, source="a")
        bus.clear_audit_log()
        assert len(bus.get_audit_log()) == 0

    def test_audit_log_isolation(self, bus):
        """返回的是拷贝，不是引用"""
        bus.publish(EventType.TOPIC_SELECTED, {}, source="a")
        log = bus.get_audit_log()
        log.clear()
        # 内部审计日志不受影响
        assert len(bus.get_audit_log()) == 1


# ============= Edge cases =============

class TestEdgeCases:

    def test_empty_payload(self, bus):
        bus.publish(EventType.DATA_COLLECTED, {}, source="test")
        assert len(bus.get_audit_log()) == 1

    def test_large_payload(self, bus):
        payload = {"big": "x" * 10000}
        bus.publish(EventType.TOPIC_SELECTED, payload, source="test")
        assert len(bus.get_audit_log()) == 1

    def test_topic_selected_enum_value(self):
        assert EventType.TOPIC_SELECTED.value == "topic_selected"
        assert EventType.DATA_COLLECTED.value == "data_collected"

    def test_v4_v5_event_types_exist(self):
        """v4/v5 新增事件类型必须存在"""
        assert EventType.USER_STAGE_DETERMINED.value == "user_stage_determined"
        assert EventType.POWER_HANDOVER.value == "power_handover"
        assert EventType.DRAFT_CONFIRMED.value == "draft_confirmed"
        assert EventType.CONTENT_ROUTED.value == "content_routed"
        assert EventType.CONTEXT_INJECTED.value == "context_injected"
        assert EventType.COLLECTION_UPDATED.value == "collection_updated"
        assert EventType.AUDIO_SYNCED.value == "audio_synced"

    def test_v4_v5_event_publish_and_subscribe(self, bus):
        """v4/v5 事件可正常发布和订阅"""
        received = []
        bus.subscribe("v5_listener", [EventType.POWER_HANDOVER],
                      lambda e: received.append(e))

        bus.publish(EventType.POWER_HANDOVER,
                    {"state": "draft_pending", "topic_id": "t1"}, source="test")

        assert len(received) == 1
        assert received[0].payload["state"] == "draft_pending"

    def test_all_event_types_unique(self):
        """所有事件类型的 value 必须唯一"""
        values = [e.value for e in EventType]
        assert len(values) == len(set(values)), "存在重复的事件类型 value"
