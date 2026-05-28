"""EventBus 死信队列（Dead Letter Queue）测试

核心约束：handler 异常不能静默吞掉导致 topic 永久丢失。
同步 publish 的异常、异步 publish_async 重试耗尽的异常，都应落入死信队列，
并支持 on_dead_letter 回调。同时必须保留「异常不中断事件流」的现有语义——
一个 handler 崩了，其他 handler 照常执行。
"""

import asyncio
import pytest
from app.event_bus import EventBus, Event, EventType, DeadLetter


@pytest.fixture(autouse=True)
def reset_bus():
    EventBus.reset_instance()
    yield
    EventBus.reset_instance()


@pytest.fixture
def bus():
    return EventBus.get_instance()


class TestSyncDeadLetter:
    """同步 publish 的 handler 异常应落入死信"""

    def test_sync_handler_error_recorded(self, bus):
        def bad(event: Event):
            raise ValueError("boom")
        bus.subscribe("agent_a", [EventType.TOPIC_SELECTED], bad)

        bus.publish(EventType.TOPIC_SELECTED, {"k": "v"}, source="topic_agent")

        assert bus.dead_letter_count() == 1
        dl = bus.get_dead_letters()[0]
        assert dl.agent_id == "agent_a"
        assert dl.type == EventType.TOPIC_SELECTED
        assert dl.source == "topic_agent"
        assert dl.error_type == "ValueError"
        assert isinstance(dl.error, ValueError)
        assert dl.payload == {"k": "v"}

    def test_sync_callback_invoked(self, bus):
        calls = []
        EventBus.reset_instance()
        b = EventBus.get_instance(on_dead_letter=lambda dl: calls.append(dl))

        def bad(event: Event):
            raise RuntimeError("x")
        b.subscribe("a", [EventType.DATA_COLLECTED], bad)
        b.publish(EventType.DATA_COLLECTED, {}, source="s")

        assert len(calls) == 1
        assert isinstance(calls[0], DeadLetter)
        assert calls[0].error_type == "RuntimeError"

    def test_multiple_failing_handlers_each_recorded(self, bus):
        def bad1(event: Event):
            raise ValueError("a")
        def bad2(event: Event):
            raise KeyError("b")
        bus.subscribe("a", [EventType.TOPIC_SELECTED], bad1)
        bus.subscribe("b", [EventType.TOPIC_SELECTED], bad2)

        bus.publish(EventType.TOPIC_SELECTED, {}, source="s")
        assert bus.dead_letter_count() == 2
        types = {dl.error_type for dl in bus.get_dead_letters()}
        assert types == {"ValueError", "KeyError"}

    def test_one_handler_fails_others_still_run(self, bus):
        """崩溃的 handler 不能阻断同一事件的其他 handler（现有语义保留）"""
        results = []
        def bad(event: Event):
            raise ValueError("boom")
        def good(event: Event):
            results.append(event.payload)
        bus.subscribe("bad", [EventType.TOPIC_SELECTED], bad)
        bus.subscribe("good", [EventType.TOPIC_SELECTED], good)

        bus.publish(EventType.TOPIC_SELECTED, {"ok": 1}, source="s")
        # good handler 仍执行
        assert results == [{"ok": 1}]
        # bad handler 落入死信
        assert bus.dead_letter_count() == 1

    def test_callback_error_does_not_break_flow(self, bus):
        """on_dead_letter 自身抛异常，不能影响事件流与其他 handler"""
        def faulty_cb(dl):
            raise RuntimeError("callback broken")
        EventBus.reset_instance()
        b2 = EventBus.get_instance(on_dead_letter=faulty_cb)

        ran = []
        def bad(event: Event):
            raise ValueError("x")
        def good(event: Event):
            ran.append(1)
        b2.subscribe("bad", [EventType.TOPIC_SELECTED], bad)
        b2.subscribe("good", [EventType.TOPIC_SELECTED], good)

        # 不应抛出异常
        b2.publish(EventType.TOPIC_SELECTED, {}, source="s")
        assert ran == [1]
        assert b2.dead_letter_count() == 1


class TestAsyncDeadLetter:
    """异步 publish_async 重试耗尽应落入死信"""

    @pytest.mark.asyncio
    async def test_retry_exhausted_recorded(self, bus):
        call_count = 0
        async def always_fail(event: Event):
            nonlocal call_count
            call_count += 1
            raise RuntimeError("always")
        bus.subscribe("a", [EventType.DATA_COLLECTED], always_fail)

        await bus.publish_async(EventType.DATA_COLLECTED, {"d": 1}, source="s")
        await asyncio.sleep(1.0)

        # max_retries=3 → 尝试 1+3=4 次
        assert call_count == 4
        assert bus.dead_letter_count() == 1
        dl = bus.get_dead_letters()[0]
        assert dl.retry_count == 3  # 重试耗尽次数
        assert dl.error_type == "RuntimeError"
        assert dl.source == "s"

    @pytest.mark.asyncio
    async def test_async_success_no_dead_letter(self, bus):
        async def flaky(event: Event):
            # 第3次成功（重试机制内）
            if not hasattr(flaky, "n"):
                flaky.n = 0
            flaky.n += 1
            if flaky.n < 3:
                raise ValueError("retry me")
        bus.subscribe("a", [EventType.DATA_COLLECTED], flaky)
        await bus.publish_async(EventType.DATA_COLLECTED, {}, source="s")
        await asyncio.sleep(0.5)
        assert bus.dead_letter_count() == 0, "成功的重试不应产生死信"

    @pytest.mark.asyncio
    async def test_async_callback_invoked_on_exhaust(self, bus):
        calls = []
        EventBus.reset_instance()
        b2 = EventBus.get_instance(on_dead_letter=lambda dl: calls.append(dl))

        async def always_fail(event: Event):
            raise RuntimeError("x")
        b2.subscribe("a", [EventType.DATA_COLLECTED], always_fail)
        await b2.publish_async(EventType.DATA_COLLECTED, {}, source="s")
        await asyncio.sleep(1.0)
        assert len(calls) == 1


class TestDeadLetterManagement:
    """死信队列的 drain / clear / count 接口"""

    def test_drain_returns_and_clears(self, bus):
        def bad(event: Event):
            raise ValueError("x")
        bus.subscribe("a", [EventType.TOPIC_SELECTED], bad)
        bus.publish(EventType.TOPIC_SELECTED, {}, source="s")
        bus.publish(EventType.TOPIC_SELECTED, {}, source="s")

        assert bus.dead_letter_count() == 2
        drained = bus.drain_dead_letters()
        assert len(drained) == 2
        assert all(isinstance(d, DeadLetter) for d in drained)
        # 清空后为空
        assert bus.dead_letter_count() == 0
        assert bus.get_dead_letters() == []

    def test_clear_dead_letters(self, bus):
        def bad(event: Event):
            raise ValueError("x")
        bus.subscribe("a", [EventType.TOPIC_SELECTED], bad)
        bus.publish(EventType.TOPIC_SELECTED, {}, source="s")
        assert bus.dead_letter_count() == 1
        bus.clear_dead_letters()
        assert bus.dead_letter_count() == 0

    def test_dead_letter_to_dict_serializable(self, bus):
        def bad(event: Event):
            raise ValueError("boom details")
        bus.subscribe("a", [EventType.TOPIC_SELECTED], bad)
        bus.publish(EventType.TOPIC_SELECTED, {"k": "v"}, source="src")

        dl = bus.get_dead_letters()[0]
        d = dl.to_dict()
        # to_dict 把 error 转成字符串，可 JSON 序列化（用于告警/持久化）
        import json
        json.dumps(d)  # 不应抛异常
        assert d["error_type"] == "ValueError"
        assert d["error_message"] == "boom details"
        assert d["agent_id"] == "a"
        assert d["type"] == "topic_selected"


class TestNoFalseDeadLetter:
    """正常 handler 不应产生死信"""

    def test_clean_publish_no_dead_letter(self, bus):
        ran = []
        bus.subscribe("a", [EventType.TOPIC_SELECTED], lambda e: ran.append(1))
        bus.publish(EventType.TOPIC_SELECTED, {}, source="s")
        assert ran == [1]
        assert bus.dead_letter_count() == 0
