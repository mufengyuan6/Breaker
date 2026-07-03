"""KnowledgeAgent — 知识沉淀 Agent（闭合数据反馈闭环）

核心职责:
- 订阅复盘 Agent 发出的 FEEDBACK_APPLIED 事件（含完整复盘经验：评分/归因/建议/盲区）
- 把经验持久化到 KnowledgeRepository（内存 / SQLite），供后续选题复用
- 暴露 is_prior_winner(keyword, market)：历史曾达 excellent 的选题 → 下次选题加分

为什么需要它（grill-me G1）:
ReviewAgent 一直发布 FEEDBACK_APPLIED，但全代码**没有任何订阅者**，复盘经验发到
事件总线后凭空消失，知识库永远为空，所谓"数据驱动 + 知识反馈闭环"实际是开环。
KnowledgeAgent 是唯一消费者，把开环补成闭环。
"""
from __future__ import annotations

import logging
from typing import Callable, Optional

from app.agents.base import BaseAgent
from app.event_bus import Event, EventType
from app.knowledge import KnowledgeProvider, KnowledgeRecord, KnowledgeRepository
from app.services.memory_manager import MemoryManager       # v3 新增

logger = logging.getLogger(__name__)


class KnowledgeAgent(BaseAgent):
    """知识沉淀 Agent — 消费复盘反馈，沉淀为可检索经验"""

    agent_id = "knowledge_agent"
    subscribed_events = [
        EventType.FEEDBACK_APPLIED,
        EventType.REAL_METRICS_COLLECTED,  # v6: 真实互动数据
    ]

    def __init__(
        self,
        config: dict,
        bus=None,
        repo: Optional[KnowledgeRepository] = None,
        memory: Optional[MemoryManager] = None,     # v3: 分层记忆管理器
    ):
        super().__init__(bus=bus)
        self.config = config or {}
        self.repo = repo
        self.provider = KnowledgeProvider(repo) if repo else None
        self.enabled = self.config.get("enabled", True)
        self._stored = 0
        # v3: 分层记忆管理器（知识写入长期记忆 + 语义去重）
        self.memory = memory or MemoryManager()

    def handle_event(self, event: Event) -> None:
        if not self.enabled or self.repo is None:
            logger.debug("KnowledgeAgent disabled or no repo; skip %s", event.type)
            return
        if event.type == EventType.FEEDBACK_APPLIED:
            self._store_feedback(event.payload)
        elif event.type == EventType.REAL_METRICS_COLLECTED:
            self._store_real_metrics(event.payload)

    def _store_feedback(self, payload: dict) -> None:
        """把一条复盘反馈沉淀为知识记录（v3: 语义去重 + 分层记忆写入）"""
        # 先写入 KnowledgeRepository（保持兼容）
        rec = KnowledgeRecord(
            type="review_feedback",
            payload={
                "topic_id": payload.get("topic_id"),
                "overall_score": payload.get("overall_score"),
                "level": payload.get("level"),
                "attribution_factors": payload.get("attribution_factors"),
                "attribution_confidence": payload.get("attribution_confidence"),
                "search_blind_spot": payload.get("search_blind_spot"),
                "ab_test_triggered": payload.get("ab_test_triggered"),
                "recommendations": payload.get("recommendations"),
                "blind_spot_recommendation": payload.get("blind_spot_recommendation"),
            },
            metadata={
                "agent": self.agent_id,
                "topic_id": payload.get("topic_id"),
                "keyword": payload.get("keyword"),
                "level": payload.get("level"),
                "platform": payload.get("platform"),
            },
        )
        self.repo.upsert(rec)
        self._stored += 1

        # v3: 语义去重 → 写入 MemoryManager 长期记忆
        insight_text = (
            (payload.get("attribution_factors") or []) +
            (payload.get("recommendations") or [])
        )
        if isinstance(insight_text, list):
            insight_text = " ".join(str(i) for i in insight_text)

        memory_data = {
            "topic_id": payload.get("topic_id"),
            "keyword": payload.get("keyword"),
            "overall_score": payload.get("overall_score"),
            "level": payload.get("level"),
            "attribution_factors": payload.get("attribution_factors"),
            "recommendations": payload.get("recommendations"),
            "platform": payload.get("platform"),
        }

        # 语义去重：检查是否已有相似经验
        similar = self.memory.search_similar(
            text=insight_text,
            memory_type="knowledge",
            threshold=0.7,
            limit=3,
        )
        if similar:
            # 已有相似经验，合并而非重复存储
            self.memory.merge_long_term(similar[0]["id"], memory_data)
            logger.debug("Knowledge merged into existing record: id=%s", similar[0]["id"])
            return

        # 新经验写入分层记忆
        self.memory.save_long_term(
            user_id=payload.get("user_id", "default"),
            memory_type="knowledge",
            data=memory_data,
        )

        logger.info(
            "Knowledge persisted: topic=%s, keyword=%s, level=%s (total=%d)",
            payload.get("topic_id"), payload.get("keyword"),
            payload.get("level"), self._stored,
        )

    def _store_real_metrics(self, payload: dict) -> None:
        """处理 REAL_METRICS_COLLECTED 事件 — 沉淀真实互动数据为知识

        v6 新增：DataSyncAgent 拉取的真实互动数据 → 知识沉淀
        """
        topic_id = payload.get("topic_id", "")
        metrics = payload.get("metrics", {})
        source = payload.get("source", "data_sync_agent")

        if not topic_id or not metrics:
            logger.warning("Real metrics event missing topic_id or metrics")
            return

        logger.info("KnowledgeAgent ingesting real metrics for %s", topic_id)

        rec = KnowledgeRecord(
            type="real_metrics",
            payload={
                "topic_id": topic_id,
                "metrics": metrics,
                "source": source,
                "collected_at": payload.get("collected_at", ""),
            },
            metadata={
                "agent": self.agent_id,
                "topic_id": topic_id,
                "source": source,
            },
        )
        self.repo.upsert(rec)
        self._stored += 1

    def is_prior_winner(self, keyword: str, market: str = "cn") -> bool:
        """该关键词是否曾产出 excellent 复盘（用于选题加分，闭合反馈环）"""
        if self.repo is None or not keyword:
            return False
        recs = self.repo.query(
            type="review_feedback",
            metadata_filter={"keyword": keyword, "level": "excellent"},
            limit=1,
        )
        return len(recs) > 0

    def stored_count(self) -> int:
        return self._stored
