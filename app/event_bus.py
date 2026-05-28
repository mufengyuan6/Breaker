"""
Breaker EventBus — 事件总线，Agent之间只能通过事件总线通信
v1: 9 events (TOPIC_SELECTED, PRODUCTION_COMPLETED, PRODUCTION_FAILED,
               CONTENT_PUBLISHED, REVIEW_COMPLETED, FEEDBACK_APPLIED,
               SCHEDULE_ADJUSTED, SCHEDULE_FAILED, DATA_COLLECTED)
v2: +5 events (CIRCUIT_BREAKER_TRIPPED, CIRCUIT_BREAKER_RECOVERED,
               DATA_SOURCE_DEGRADED, QUEUE_STATUS_UPDATED, THROTTLE_TRIGGERED)
    +3 deferred (SHADOW_TEST_COMPLETED, SHADOW_TEST_INSIGHT, STYLE_EVENT_RECORDED)
"""

from __future__ import annotations
import enum
import asyncio
import logging
import time
import uuid
from dataclasses import dataclass
from typing import Any, Callable, Coroutine, Optional

logger = logging.getLogger(__name__)


class EventType(enum.Enum):
    """事件类型（v1:9 + v2:+5 P0/P1，P2 事件延后）"""
    TOPIC_SELECTED = "topic_selected"           # 选题Agent → 生产Agent
    PRODUCTION_COMPLETED = "production_completed" # 生产Agent → 排期Agent
    PRODUCTION_FAILED = "production_failed"     # 生产Agent → (合规拦截/生成失败)
    CONTENT_PUBLISHED = "content_published"     # 排期Agent → 复盘Agent
    REVIEW_COMPLETED = "review_completed"       # 复盘Agent → 选题Agent
    FEEDBACK_APPLIED = "feedback_applied"       # 选题Agent → 复盘Agent
    SCHEDULE_ADJUSTED = "schedule_adjusted"     # 排期Agent → 选题Agent/复盘Agent
    SCHEDULE_FAILED = "schedule_failed"         # 排期Agent → (未知平台/无可用时段)
    DATA_COLLECTED = "data_collected"           # 数据采集层 → 所有Agent

    # v2 新增：可靠性架构层事件（P0: 熔断 + 数据源降级）
    CIRCUIT_BREAKER_TRIPPED = "circuit_breaker_tripped"       # 熔断器跳闸
    CIRCUIT_BREAKER_RECOVERED = "circuit_breaker_recovered"   # 熔断器恢复
    DATA_SOURCE_DEGRADED = "data_source_degraded"             # 数据源降级
    # P1 事件（BackpressureQueue + TokenBucket 模块时追加）
    QUEUE_STATUS_UPDATED = "queue_status_updated"             # 排队状态更新（P1）
    THROTTLE_TRIGGERED = "throttle_triggered"                 # Token 限流触发（P1）

    # v3 新增：输出安全 + LLM 路由 + 全链路追踪
    INPUT_BLOCKED = "input_blocked"                           # Pre-LLM Guard 拦截
    LLM_ROUTE_DECIDED = "llm_route_decided"                   # LLM 模型路由决策
    TRACE_STARTED = "trace_started"                           # 全链路追踪开始
    TRACE_ARCHIVED = "trace_archived"                         # 追踪归档

    # v4/v5 新增：用户阶段 + 权力交接 + 内容路由 + 上下文注入 + 收藏 + 音画同步
    USER_STAGE_DETERMINED = "user_stage_determined"           # ProfileEngine 阶段诊断完成
    POWER_HANDOVER = "power_handover"                         # 权力交接状态变更
    DRAFT_CONFIRMED = "draft_confirmed"                       # 草稿确认 → 进入 production_mode
    CONTENT_ROUTED = "content_routed"                         # ContentTypeRouter 路由决策
    CONTEXT_INJECTED = "context_injected"                     # 主题上下文渗透注入
    COLLECTION_UPDATED = "collection_updated"                 # 收藏偏好库更新
    AUDIO_SYNCED = "audio_synced"                             # Audio-Driven 音画同步完成

    # v5.1 新增：图文大纲 / 单页重绘 / 合规闸 / 文案卡片化 / 项目快照
    OUTLINE_READY = "outline_ready"                           # 图文大纲就绪（IT-2）
    PAGE_RETAKE_TRIGGERED = "page_retake_triggered"           # 图文单页重绘
    COMPLIANCE_BLOCKED = "compliance_blocked"                 # 合规闸阻断 Checkpoint
    COPY_CARD_RENDERED = "copy_card_rendered"                 # 文案卡片化完成（C-4）
    PROJECT_SNAPSHOT_SAVED = "project_snapshot_saved"         # Video/ImageText/Copy 快照

    # v6 新增：战略审核 / 趋势分析 / 数据同步 / 盲审
    STRATEGY_REVIEWED = "strategy_reviewed"                   # StrategyAgent 战略审核完成
    TREND_ANALYZED = "trend_analyzed"                        # TrendAnalyzer 趋势分析完成
    BLIND_REVIEW_COMPLETED = "blind_review_completed"         # BlindReviewAgent 盲审完成
    REAL_METRICS_COLLECTED = "real_metrics_collected"         # DataSyncAgent 真实互动数据采集完成


@dataclass
class Event:
    """事件基类"""
    type: EventType
    payload: dict
    source: str = ""            # 发布者标识
    timestamp: float = 0.0      # 由EventBus自动设置
    retry_count: int = 0        # 已重试次数
    event_id: str = ""          # 唯一标识（由EventBus自动生成）

    def __post_init__(self):
        self.timestamp = self.timestamp or time.time()
        self.event_id = self.event_id or str(uuid.uuid4())


@dataclass
class DeadLetter:
    """死信 — handler 异常无法自愈时落入此结构，供可观测性/重放消费"""
    event_id: str
    type: EventType
    source: str
    agent_id: str
    error: Exception
    error_type: str
    timestamp: float
    payload: dict
    retry_count: int = 0

    def to_dict(self) -> dict:
        """可序列化的摘要（error 对象无法 JSON 化，转字符串）"""
        return {
            "event_id": self.event_id,
            "type": self.type.value,
            "source": self.source,
            "agent_id": self.agent_id,
            "error_type": self.error_type,
            "error_message": str(self.error),
            "timestamp": self.timestamp,
            "payload": self.payload,
            "retry_count": self.retry_count,
        }


# 回调类型：接收Event，可返回None（同步handler）或Coroutine（异步handler）
EventHandler = Callable[[Event], Optional[Coroutine[Any, Any, None]]]

# 死信回调：接收 DeadLetter，用于告警 / 重放触发（同步）
DeadLetterHandler = Callable[[DeadLetter], None]


class EventBus:
    """事件总线 — 单例模式，四Agent解耦的核心

    用法:
        bus = EventBus.get_instance()
        bus.subscribe("topic_agent", [EventType.DATA_COLLECTED], handler)
        bus.publish(EventType.DATA_COLLECTED, {"cycle_id": "..."})  # 同步
        await bus.publish_async(EventType.DATA_COLLECTED, {...})    # 异步+重试
    """

    _instance: Optional["EventBus"] = None

    def __init__(self, max_retries: int = 3, retry_base_delay: float = 0.1,
                 on_dead_letter: Optional[DeadLetterHandler] = None):
        self._subscribers: dict[EventType, list[tuple[str, EventHandler]]] = {
            et: [] for et in EventType
        }
        self.max_retries = max_retries
        self.retry_base_delay = retry_base_delay
        self._audit_log: list[dict] = []
        self._dead_letters: list[DeadLetter] = []
        # 死信回调：handler 异常无法自愈时触发（告警/重放）。可为 None。
        # 设计为同步回调——publish 可能在任意上下文触发，避免引入异步生命周期复杂度；
        # 若需要异步告警，可在回调内部自行 asyncio.create_task。
        self.on_dead_letter = on_dead_letter

    @classmethod
    def get_instance(cls, max_retries: int = 3,
                     on_dead_letter: Optional[DeadLetterHandler] = None) -> "EventBus":
        if cls._instance is None:
            cls._instance = cls(max_retries=max_retries,
                                on_dead_letter=on_dead_letter)
        return cls._instance

    @classmethod
    def ensure_dead_letter_metrics(cls) -> "DeadLetterMetrics":
        """确保全局死信指标已附加到 EventBus 单例。

        若 EventBus 已存在但无 on_dead_letter 回调，
        自动创建 DeadLetterMetrics 并绑定。
        返回 DeadLetterMetrics 实例（供 /api/metrics 使用）。
        """
        from app.monitoring.dead_letter_metrics import DeadLetterMetrics

        instance = cls.get_instance()
        if not hasattr(instance, "_dead_letter_metrics"):
            metrics = DeadLetterMetrics()
            instance._dead_letter_metrics = metrics
            if instance.on_dead_letter is None:
                instance.on_dead_letter = metrics.on_dead_letter
        return instance._dead_letter_metrics

    @classmethod
    def reset_instance(cls):
        """用于单元测试重置单例"""
        cls._instance = None

    def subscribe(self, agent_id: str, event_types: list[EventType],
                  handler: EventHandler) -> None:
        """Agent订阅感兴趣的事件类型"""
        for et in event_types:
            if et not in self._subscribers:
                self._subscribers[et] = []
            self._subscribers[et].append((agent_id, handler))

    def unsubscribe(self, agent_id: str, event_types: list[EventType]) -> None:
        """取消订阅"""
        for et in event_types:
            self._subscribers[et] = [
                (aid, h) for aid, h in self._subscribers.get(et, [])
                if aid != agent_id
            ]

    def _create_event(self, event_type: EventType, payload: dict,
                      source: str) -> Event:
        """创建事件并写入审计日志"""
        event = Event(
            type=event_type,
            payload=payload,
            source=source,
            timestamp=time.time(),
        )
        self._audit_log.append({
            "event_id": event.event_id,
            "type": event_type.value,
            "source": source,
            "timestamp": event.timestamp,
        })
        return event

    def _get_subscribers(self, event_type: EventType) -> list[tuple[str, EventHandler]]:
        return list(self._subscribers.get(event_type, []))

    def publish(self, event_type: EventType, payload: dict,
                source: str = "") -> list[Event]:
        """同步发布事件 — 仅触发返回 None/非 coroutine 的 handler

        若 handler 返回了 coroutine，会抛出 TypeError 提示使用 publish_async。
        """
        event = self._create_event(event_type, payload, source)

        for agent_id, handler in self._get_subscribers(event_type):
            try:
                result = handler(event)
                if result is not None:
                    raise TypeError(
                        f"Handler for {event_type.value}/{agent_id} returned a "
                        f"coroutine. Use `await bus.publish_async(...)` instead."
                    )
            except TypeError:
                raise  # 重新抛出类型错误
            except Exception as e:
                logger.error(
                    "Sync handler failed for %s/%s: %s",
                    event_type.value, agent_id, e
                )
                # 死信：异常吞掉但不丢失，供可观测性/重放消费
                self._record_dead_letter(event, agent_id, e, retry_count=0)
        return [event]

    async def publish_async(self, event_type: EventType, payload: dict,
                            source: str = "") -> list[Event]:
        """异步发布事件 — 支持同步/异步 handler，失败自动重试

        重试策略：指数退避，最多 max_retries 次
        """
        event = self._create_event(event_type, payload, source)

        for agent_id, handler in self._get_subscribers(event_type):
            attempt = 0
            while True:
                try:
                    result = handler(event)
                    if result is not None:
                        # 异步 handler — await 让它跑完或抛异常
                        await result
                    break  # 成功
                except Exception as e:
                    attempt += 1
                    if attempt > self.max_retries:
                        logger.error(
                            "Handler exhausted retries for %s/%s: %s",
                            event_type.value, agent_id, e
                        )
                        # 死信：重试耗尽，topic 不可静默丢失
                        self._record_dead_letter(event, agent_id, e,
                                                 retry_count=self.max_retries)
                        break
                    logger.warning(
                        "Handler failed for %s/%s (attempt %d/%d): %s",
                        event_type.value, agent_id, attempt,
                        1 + self.max_retries, e
                    )
                    await asyncio.sleep(
                        self.retry_base_delay * (2 ** (attempt - 1))
                    )
        return [event]

    def get_audit_log(self) -> list[dict]:
        return [dict(entry) for entry in self._audit_log]

    def clear_audit_log(self) -> None:
        self._audit_log.clear()

    def subscriber_count(self, event_type: EventType) -> int:
        return len(self._subscribers.get(event_type, []))

    # ============= Dead Letter Queue =============

    def _record_dead_letter(self, event: Event, agent_id: str,
                            error: Exception, retry_count: int) -> None:
        """将一条失败事件写入死信队列，并触发可选回调（回调异常不影响主流程）"""
        dl = DeadLetter(
            event_id=event.event_id,
            type=event.type,
            source=event.source,
            agent_id=agent_id,
            error=error,
            error_type=type(error).__name__,
            timestamp=time.time(),
            payload=event.payload,
            retry_count=retry_count,
        )
        self._dead_letters.append(dl)
        if self.on_dead_letter is not None:
            try:
                self.on_dead_letter(dl)
            except Exception as cb_e:  # 回调自身失败不能影响事件流
                logger.error("on_dead_letter callback raised: %s", cb_e)

    def get_dead_letters(self) -> list[DeadLetter]:
        """返回死信快照（拷贝，避免外部修改内部结构）"""
        return list(self._dead_letters)

    def dead_letter_count(self) -> int:
        """当前死信数量"""
        return len(self._dead_letters)

    def drain_dead_letters(self) -> list[DeadLetter]:
        """取出并清空死信队列 — 供外部重放/告警消费"""
        drained = list(self._dead_letters)
        self._dead_letters.clear()
        return drained

    def clear_dead_letters(self) -> None:
        """清空死信队列（如人工确认已处理）"""
        self._dead_letters.clear()
