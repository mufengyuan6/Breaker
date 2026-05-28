"""Agent 基类 — 四Agent 通用框架

所有 Agent 共享:
- 通过 EventBus 订阅/发布事件
- 统一的 lifecycle（start / stop / handle_event）
- 日志 + 错误处理
"""
from __future__ import annotations
import logging
from abc import ABC, abstractmethod
from typing import Optional

from app.event_bus import EventBus, Event, EventType, EventHandler

logger = logging.getLogger(__name__)


class BaseAgent(ABC):
    """Agent 基类

    子类只需实现:
    - agent_id: str           — 唯一标识
    - subscribed_events: list — 订阅的事件类型
    - handle_event(event)     — 事件处理逻辑
    """

    agent_id: str = ""
    subscribed_events: list[EventType] = []

    def __init__(self, bus: Optional[EventBus] = None):
        self._bus = bus or EventBus.get_instance()
        self._started = False

    @property
    def bus(self) -> EventBus:
        return self._bus

    def start(self) -> None:
        """注册事件订阅"""
        if self._started:
            return
        if self.subscribed_events:
            self._bus.subscribe(
                self.agent_id,
                self.subscribed_events,
                self._on_event,
            )
        self._started = True
        logger.info("Agent %s started, subscribed to %s",
                    self.agent_id,
                    [e.value for e in self.subscribed_events])

    def stop(self) -> None:
        """取消事件订阅"""
        if not self._started:
            return
        if self.subscribed_events:
            self._bus.unsubscribe(self.agent_id, self.subscribed_events)
        self._started = False
        logger.info("Agent %s stopped", self.agent_id)

    def _on_event(self, event: Event) -> None:
        """内部事件分发"""
        try:
            self.handle_event(event)
        except Exception as e:
            logger.error("Agent %s failed handling %s: %s",
                         self.agent_id, event.type.value, e)

    @abstractmethod
    def handle_event(self, event: Event) -> None:
        """子类实现：处理收到的事件"""
        ...

    def publish(self, event_type: EventType, payload: dict,
                source: str = "") -> list[Event]:
        """便捷方法：通过事件总线发布事件"""
        return self._bus.publish(event_type, payload,
                                 source=source or self.agent_id)

    async def publish_async(self, event_type: EventType, payload: dict,
                            source: str = "") -> list[Event]:
        """便捷方法：异步发布事件"""
        return await self._bus.publish_async(
            event_type, payload,
            source=source or self.agent_id,
        )
