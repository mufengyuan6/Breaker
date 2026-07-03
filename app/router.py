"""Router — Agent 编排路由器 [DEPRECATED]

⚠️ 此模块已废弃。端到端编排已迁移到 app.pipeline.PipelineRunner。
保留此文件仅为向后兼容参考，新代码请勿使用。

废弃原因:
- AgentRouter.orchestrate_pipeline() 与 pipeline.run_once() 职责重叠
- router.py 是早期原型（硬编码 topic_id），pipeline.py 是正式实现
- Design v2 明确 pipeline 为唯一编排入口

废弃时间: 2026-07-11
"""
import warnings

import logging
from dataclasses import dataclass
from typing import Optional, Protocol, Callable, Coroutine, TYPE_CHECKING

from app.event_bus import EventBus, EventType, Event
from app.agents.topic_agent import TopicAgent
from app.agents.produce_agent import ProduceAgent
from app.agents.schedule_agent import ScheduleAgent
from app.agents.review_agent import ReviewAgent
from app.data.protocols import AsyncDataCollector

logger = logging.getLogger(__name__)


@dataclass
class TopicData:
    """选题数据结构（标准化，与多源采集器对齐）"""
    name: str
    description: str = ""
    category: str = ""
    heat_score: float = 0.0
    trend: str = "stable"
    platform_tag: str = ""
    source: str = "chanmama"
    region: str = "cn"
    weight: float = 1.0
    proceed_to: str = "produce"  # 下一步骤: topic/produce/schedule/review

    # 采集器原生字段(保留供 Sanity 检查)
    likes: int = 0
    comments: int = 0
    searches: int = 0
    category_data: Optional[dict] = None
    account_data: Optional[dict] = None


# ============== Agent 选择策略 ==============

# 简单路由表（未来可做成 GridPatch 策略表或机器学习模型）
def _resolve_agent_routing(topic: TopicData, platform: str, region: str) -> str:
    """根据 platform+region 返回 Agent selector 名字"""
    # 海外优先使用 overseas 的通道
    if region in ("us", "eu", "gulf", "sea", "india"):
        if platform in ("tiktok", "youtube_shorts"):
            return f"{platform}.overseas"
    # 国内回退到 domestic 渠道
    return f"{platform}.domestic"


@dataclass
class ValidationResult:
    """路由结果验证"""
    agent_type: str  # topic.produce.schedule.review
    is_valid: bool
    reason: str = ""


# ============== Agent 策略协议 ==============

class AgentStrategy(Protocol):
    """Agent 策略包装协议

    支持:
    - sync: 同步路由 + 返回结果
    - async: 异步流程编排（async 就必须彻底全 async）
    """
    def select_agent(
        self,
        topic: TopicData,
        platform: str,
        region: str,
        bus: EventBus,
    ) -> Callable[[TopicData], Coroutine]:
        ...


# ============== Orchestrator ==============

class AgentRouter:
    """Agent 编排路由器 — 4 Agent 统一入口 [DEPRECATED]

    ⚠️ 已废弃，请使用 app.pipeline.PipelineRunner。

    职责:
    1. select_agent: 路由到具体 Agent（topic/produce/schedule/review）
    2. orchestrate_pipeline: 原子化端到端流程（含数据采集预热）
    3. validate_routing: 在投产前验证 Agent 可用性
    """

    # 支持的平台
    SUPPORTED_PLATFORMS = ["douyin", "xiaohongshu", "tiktok", "youtube_shorts"]

    def __init__(
        self,
        topics_collector: Optional[AsyncDataCollector] = None,
        harness_config: Optional[dict] = None,
        overseas_config: Optional[dict] = None,
        router_config: Optional[dict] = None,
    ):
        """初始化路由器

        Args:
            topics_collector: 选题数据采集器（用于 preprocess 数据）
            harness_config: Harness 配置（规范化关键词/模板匹配）
            overseas_config: 海外市场配置（时区/语言/合规）
            router_config: 路由器自身配置（默认策略、fallback 等）
        """
        warnings.warn(
            "AgentRouter 已废弃，请使用 app.pipeline.PipelineRunner",
            DeprecationWarning, stacklevel=2,
        )
        self._collector = topics_collector
        self._harness_config = harness_config or {}
        self._overseas_config = overseas_config or {}
        self._router_config = router_config or {}

    # ─── 路由分发 ────────────────────────────────────

    def select_agent(
        self,
        topic: TopicData,
        platform: str,
        region: str,
    ) -> str:
        """选择要执行步骤的 Agent 类型

        返回 topic / produce / schedule / review 其中之一，表示当前步骤继续给谁。
        """
        routing_key = _resolve_agent_routing(topic, platform, region)
        logger.info("AgentRouter routing: topic=%s, platform=%s, region=%s → %s",
                    topic.name, platform, region, routing_key)

        # 简单网关: topic_agent 始终处理 TOPIC_SELECTED
        if not hasattr(topic, "proceed_to"):
            return "topic"

        # absorb 采集器数据到 topic（首次同步）
        if self._collector is not None and topic.platform_tag == "":
            topic = self._enrich_with_tracker(topic, platform, region)

        # 根据 topic.proceed_to 继续路由
        return topic.proceed_to.lower()

    # ─── 流程编排 ─────────────────────────────────

    async def orchestrate_pipeline(
        self,
        topic_data_raw: dict,
        platform: str,
        region: str,
        bus: EventBus = None,
    ) -> dict:
        """原子化串联端到端流程（含数据预热）

        Args:
            topic_data_raw: 不规范的话题 dict（来自任意采集器）
            platform: 平台
            region: 区域 (cn | us | eu | gulf | sea | india)
            bus: 事件总线（默认单例）

        Returns:
            Pipeline 总结:
            - topic_id: 选出的 topic_id
            - platform: 已采用的平台
            - region: 已采用的区域
            - proceed_to: 继续执行的步骤 (topic/produce/schedule/review)
            - success: 全流程是否成功
            - error: 失败时记录 error 消息
        """
        events = bus or EventBus.get_instance()

        # 1. 数据预热（数据采集器对齐 topic 格式）
        if self._collector:
            topic_data = await self._preprocess(topic_data_raw)
        else:
            topic_data = TopicData(**topic_data_raw)

        # 2. TOPIC_SELECTED → 选出 video_id → topic.proceed_to
        events.publish(EventType.TOPIC_SELECTED, {
            "topic_id": "T4399",  # TDD mock
            "data": topic_data,
            "platform": platform,
            "region": region,
        })

        # 3. 等待 TopicAgent 事件（含 proceed_to 标记）
        # 注意: 同步 publish 本身不触发 handler, 需要异步稍等或 round-trip 再订阅
        # 这里简化为「采购员拿到」直接下发到下一步（Phase 2 已协调查调用链）
        # 更严谨做法: await bus.wait_for_event(...)

        return {
            "topic_id": topic_data.name[:16],
            "platform": platform,
            "region": region,
            "proceed_to": topic_data.proceed_to,
            "success": True,
        }

    # ─── 内部辅助 ──────────────────────────────────

    async def _preprocess(self, raw: dict) -> TopicData:
        """把采集器 raw 格式转 TopicData"""
        category = raw.get("category", "")
        embed_data = self._collect_embedded(category) if self._collector else None
        return TopicData(
            name=raw.get("name", "unknown"),
            description=raw.get("description", ""),
            category=category,
            heat_score=raw.get("heat_score", 0),
            trend=raw.get("trend", "stable"),
            platform_tag=raw.get("platform", ""),
            source=raw.get("source", "unknown"),
            region=raw.get("region", "cn"),
        )

    def _enrich_with_tracker(self, topic: TopicData, platform: str, region: str) -> TopicData:
        """补充采集器元数据（source/platform_tag）"""
        if not hasattr(topic, "proc"):
            topic.proc = {}
        topic.proc["source"] = self._collector.source_name
        topic.proc["platform_tag"] = platform  # pre-mark
        return topic

    async def _collect_embedded(self, category: str) -> Optional[dict]:
        """尝试采集 category_data/account_data（可选）"""
        try:
            return await self._collector.collect_category_trend(category, days=30)
        except Exception as e:
            logger.warning("embed collection failed: %s", e)
            return None
