"""ReviewAgent — 复盘Agent（Tier1/2/3 指标 + 归因分析 + AB触发 + 搜索盲区）

核心逻辑:
1. 接收 CONTENT_PUBLISHED 事件
2. 计算 Tier 1/2/3 指标分层得分
3. 执行归因分析（多因子 + 置信度）
4. 检测搜索盲区
5. 触发 AB 实验（条件满足时）
6. 发布 REVIEW_COMPLETED + FEEDBACK_APPLIED 事件
"""
from __future__ import annotations
import logging
from dataclasses import dataclass, field
from typing import Optional

from app.agents.base import BaseAgent
from app.event_bus import Event, EventType
from app.harness.ab_test import ABTestEngine, ABExperiment, Group
from app.services.feature_flag import FeatureFlag
from app.services.memory_manager import MemoryManager       # v3 新增
from app.services.trace_manager import TraceManager          # v3 新增
from app.services.profile_engine import ProfileEngine        # v5 新增

logger = logging.getLogger(__name__)


# ============== 数据结构 ==============

@dataclass
class ReviewResult:
    """复盘结果"""
    topic_id: str
    overall_score: float
    tier1_score: float
    tier2_score: float
    tier3_score: float
    level: str  # excellent / qualified / poor
    attribution_factors: list[str] = field(default_factory=list)
    attribution_confidence: float = 0.0
    search_blind_spot: bool = False
    ab_test_triggered: bool = False

    def to_dict(self) -> dict:
        return {
            "topic_id": self.topic_id,
            "overall_score": round(self.overall_score, 4),
            "tier1_score": round(self.tier1_score, 4),
            "tier2_score": round(self.tier2_score, 4),
            "tier3_score": round(self.tier3_score, 4),
            "level": self.level,
            "attribution_factors": self.attribution_factors,
            "attribution_confidence": round(self.attribution_confidence, 4),
            "search_blind_spot": self.search_blind_spot,
            "ab_test_triggered": self.ab_test_triggered,
        }


# ============== Tier 指标计算器 ==============

class TierMetrics:
    """Tier 1/2/3 指标分层计算"""

    # 分级阈值
    EXCELLENT_THRESHOLD = 0.80
    QUALIFIED_THRESHOLD = 0.50

    def __init__(self, config: dict):
        self.config = config

    def calculate_tier(self, data: dict, tier: str) -> dict:
        """计算某 Tier 的得分

        评分逻辑:
        - 每个指标：达到 qualified → 基础分（0.5*weight）
                     达到 excellent → 满分（1.0*weight）
                     介于两者之间 → 线性插值
                     低于 qualified → 0
        - 总分 = 各指标加权得分之和 / 总权重
        """
        tier_config = self.config.get(tier, [])
        if not tier_config:
            return {"score": 0.0, "pass_count": 0, "details": {}}

        total_weight = sum(m.get("weight", 0) for m in tier_config)
        if total_weight == 0:
            return {"score": 0.0, "pass_count": 0, "details": {}}

        weighted_score = 0.0
        pass_count = 0
        details = {}

        for metric in tier_config:
            key = metric.get("key", "")
            value = data.get(key, 0)
            weight = metric.get("weight", 0)
            qualified = metric.get("qualified")
            excellent = metric.get("excellent")

            # Tier3 没有 qualified/excellent 阈值，仅按存在性打分
            if qualified is None or excellent is None:
                # Tier3: 有数据得满分，无数据得0
                metric_score = 1.0 if value > 0 else 0.0
            else:
                if value >= excellent:
                    metric_score = 1.0
                elif value >= qualified:
                    # 线性插值 [0.5, 1.0]
                    metric_score = 0.5 + 0.5 * (value - qualified) / (excellent - qualified)
                else:
                    # 低于 qualified 但大于 0
                    metric_score = max(0, 0.5 * value / qualified) if qualified > 0 else 0

            weighted_score += metric_score * weight

            if qualified is not None and value >= qualified:
                pass_count += 1

            details[key] = {
                "value": value,
                "score": round(metric_score, 4),
                "passed": value >= qualified if qualified is not None else value > 0,
            }

        overall = weighted_score / total_weight if total_weight > 0 else 0.0

        return {
            "score": round(overall, 4),
            "pass_count": pass_count,
            "details": details,
        }

    def classify_level(self, score: float) -> str:
        """根据综合分评级"""
        if score >= self.EXCELLENT_THRESHOLD:
            return "excellent"
        elif score >= self.QUALIFIED_THRESHOLD:
            return "qualified"
        else:
            return "poor"


# ============== 归因分析引擎 ==============

class AttributionEngine:
    """归因分析引擎 — 多因子分析 + 置信度"""

    def __init__(self, config: dict):
        self.enabled = config.get("enabled", True)
        self.factors = config.get("factors", [])
        self.min_confidence = config.get("min_confidence", 0.60)

    def analyze(self, data: dict) -> dict:
        """执行归因分析

        逻辑:
        - 根据数据与指标的偏离方向推断影响因素
        - 置信度 = 数据丰富度 × 指标一致性
        """
        if not self.enabled:
            return {"factors": [], "confidence": 0.0, "analysis": {}}

        identified_factors = []
        confidence_signals = 0
        total_signals = 0

        # 因子1: 脚本结构（5秒完播率低 → 钩子弱）
        completion = data.get("completion_rate_5s", 0)
        total_signals += 1
        if completion < 0.30:
            identified_factors.append("脚本结构（钩子弱，5秒完播率低）")
            confidence_signals += 1
        elif completion > 0.50:
            identified_factors.append("脚本结构（钩子强，5秒完播率高）")
            confidence_signals += 1

        # 因子2: 画面节奏（平均播放时长短 → 节奏问题）
        avg_duration = data.get("avg_play_duration", 0)
        total_signals += 1
        if 0 < avg_duration < 10:
            identified_factors.append("画面节奏（跳出快，平均时长短）")
            confidence_signals += 1
        elif avg_duration >= 25:
            identified_factors.append("画面节奏（节奏好，留存高）")
            confidence_signals += 1

        # 因子3: 选题热度
        topic_score = data.get("topic_score", 0)
        total_signals += 1
        if topic_score > 0.70:
            identified_factors.append("选题热度（高热度选题）")
            confidence_signals += 1
        elif topic_score < 0.40:
            identified_factors.append("选题热度（低热度选题）")
            confidence_signals += 1

        # 因子4: 发布时段
        golden_hour = data.get("golden_hour", None)
        total_signals += 1
        if golden_hour is True:
            identified_factors.append("发布时段（黄金时段发布）")
            confidence_signals += 1
        elif golden_hour is False:
            identified_factors.append("发布时段（非黄金时段发布）")
            confidence_signals += 1

        # 因子5: 互动质量
        save_rate = data.get("save_rate", 0)
        like_rate = data.get("like_rate", 0)
        total_signals += 1
        if save_rate > 0.03 or like_rate > 0.05:
            identified_factors.append("内容价值（高收藏/点赞）")
            confidence_signals += 1
        elif save_rate < 0.01 and like_rate < 0.02:
            identified_factors.append("内容价值（低互动）")
            confidence_signals += 1

        # 计算置信度
        confidence = confidence_signals / total_signals if total_signals > 0 else 0.0

        return {
            "factors": identified_factors,
            "confidence": round(confidence, 4),
            "analysis": {
                "identified_count": len(identified_factors),
                "total_signals": total_signals,
                "signals_matched": confidence_signals,
            },
        }


# ============== 搜索盲区检测 ==============

class SearchBlindSpotChecker:
    """搜索盲区检测器"""

    def __init__(self, config: dict):
        self.enabled = config.get("enabled", True)
        self.confidence_threshold = config.get("confidence_threshold", 0.50)
        self.flag_low = config.get("flag_low_confidence", True)

    def check(self, data: dict) -> dict:
        """检测搜索盲区

        返回:
            is_blind_spot: 是否为盲区
            confidence: 置信度
            recommendation: 建议
        """
        if not self.enabled:
            return {"is_blind_spot": False, "confidence": 1.0, "recommendation": ""}

        confidence = data.get("search_data_confidence")

        if confidence is None:
            # 没有搜索数据，标记为盲区
            return {
                "is_blind_spot": True,
                "confidence": 0.0,
                "recommendation": "缺少搜索数据，建议补充蝉妈妈/MediaCrawler采集",
            }

        is_blind = confidence < self.confidence_threshold

        recommendation = ""
        if is_blind and self.flag_low:
            recommendation = (
                f"搜索数据置信度仅 {confidence:.0%}，"
                f"低于阈值 {self.confidence_threshold:.0%}，"
                "建议启用双路径验证"
            )

        return {
            "is_blind_spot": is_blind,
            "confidence": confidence,
            "recommendation": recommendation,
        }


# ============== ReviewAgent ==============

class ReviewAgent(BaseAgent):
    """复盘Agent — 接收发布完成 → 指标计算 → 归因 → 反馈

    v6 升级：新增 REAL_METRICS_COLLECTED 事件处理，接入真实互动数据

    用法:
        agent = ReviewAgent(config=review_config, bus=bus)
        agent.start()
    """

    agent_id = "review_agent"
    subscribed_events = [
        EventType.CONTENT_PUBLISHED,
        EventType.REAL_METRICS_COLLECTED,  # v6: 真实互动数据
    ]

    # Tier 权重（在综合分中的占比）
    TIER_WEIGHTS = {"tier1": 0.50, "tier2": 0.35, "tier3": 0.15}

    def __init__(self, config: dict, bus=None,
                 ab_engine: Optional[ABTestEngine] = None,
                 flags: Optional[FeatureFlag] = None,
                 memory: Optional[MemoryManager] = None,       # v3
                 tracer: Optional[TraceManager] = None,        # v3
                 profile_engine: Optional[ProfileEngine] = None,  # v5: 偏好反馈
                 ):
        super().__init__(bus=bus)
        self.config = config
        self.tier_metrics = TierMetrics(config)
        self.attribution = AttributionEngine(config.get("attribution", {}))
        self.blind_spot_checker = SearchBlindSpotChecker(
            config.get("search_blind_spot", {})
        )
        self.ab_engine = ab_engine or ABTestEngine(
            config.get("ab_test", {})
        )
        self.flags = flags or FeatureFlag(
            trust_level=config.get("trust_level", "L1")
        )
        # v3 记忆与追踪
        self.memory = memory or MemoryManager()
        self.tracer = tracer or TraceManager()
        # v5 偏好反馈
        self.profile_engine = profile_engine
        self._review_count = 0
        self._scores: list[float] = []

    def handle_event(self, event: Event) -> None:
        """事件分发：CONTENT_PUBLISHED（复盘评分）或 REAL_METRICS_COLLECTED（真实数据更新）"""
        if event.type == EventType.CONTENT_PUBLISHED:
            self._handle_content_published(event)
        elif event.type == EventType.REAL_METRICS_COLLECTED:
            self._handle_real_metrics(event)

    def _handle_content_published(self, event: Event) -> None:
        """处理 CONTENT_PUBLISHED 事件 — 基于 metrics（可 mock 或真实）执行复盘"""
        payload = event.payload
        topic_id = payload.get("topic_id", "")
        metrics = payload.get("metrics", {})

        logger.info("ReviewAgent received content: topic=%s", topic_id)

        # 1. 计算 Tier 指标
        tier1_result = self.tier_metrics.calculate_tier(metrics, "tier1")
        tier2_result = self.tier_metrics.calculate_tier(metrics, "tier2")
        tier3_result = self.tier_metrics.calculate_tier(metrics, "tier3")

        # 2. 计算综合分
        overall_score = (
            tier1_result["score"] * self.TIER_WEIGHTS["tier1"]
            + tier2_result["score"] * self.TIER_WEIGHTS["tier2"]
            + tier3_result["score"] * self.TIER_WEIGHTS["tier3"]
        )

        level = self.tier_metrics.classify_level(overall_score)

        # 3. 归因分析
        attribution_result = self.attribution.analyze({
            **metrics,
            "topic_score": payload.get("topic_score", 0),
            "golden_hour": payload.get("golden_hour"),
        })

        # 4. 搜索盲区检测
        blind_spot_result = self.blind_spot_checker.check(payload)

        # 5. AB 实验触发检查
        self._review_count += 1
        self._scores.append(overall_score)
        ab_result = self._check_ab_trigger(topic_id)
        ab_triggered = ab_result["triggered"]

        # 6. 构建复盘结果
        review = ReviewResult(
            topic_id=topic_id,
            overall_score=overall_score,
            tier1_score=tier1_result["score"],
            tier2_score=tier2_result["score"],
            tier3_score=tier3_result["score"],
            level=level,
            attribution_factors=attribution_result["factors"],
            attribution_confidence=attribution_result["confidence"],
            search_blind_spot=blind_spot_result["is_blind_spot"],
            ab_test_triggered=ab_triggered,
        )

        # 7. 发布 REVIEW_COMPLETED（v6: 透传真实数据标记）
        review_dict = review.to_dict()
        if payload.get("is_real_data"):
            review_dict["is_real_data"] = True
            review_dict["metrics_source"] = payload.get("source", "data_sync_agent")
        self.publish(EventType.REVIEW_COMPLETED, review_dict)

        # 8. 发布 FEEDBACK_APPLIED（闭环反馈）
        feedback_payload = {
            "topic_id": topic_id,
            "keyword": payload.get("keyword", ""),  # 透传关键词，供知识闭环按词检索
            "platform": payload.get("platform"),
            "overall_score": overall_score,
            "level": level,
            "tier1_score": tier1_result["score"],
            "tier1_pass_count": tier1_result["pass_count"],
            "attribution_factors": attribution_result["factors"],
            "attribution_confidence": attribution_result["confidence"],
            "search_blind_spot": blind_spot_result["is_blind_spot"],
            "ab_test_triggered": ab_triggered,
            "recommendations": self._generate_recommendations(review),
            "is_real_data": payload.get("is_real_data", False),  # v6
        }

        if blind_spot_result["recommendation"]:
            feedback_payload["blind_spot_recommendation"] = blind_spot_result["recommendation"]

        # 附加 AB 实验信息到反馈，供 TopicAgent 参考
        if ab_result.get("triggered") and ab_result.get("experiment_id"):
            feedback_payload["ab_experiment_id"] = ab_result["experiment_id"]
            feedback_payload["ab_experiment_name"] = ab_result.get("experiment_name", "")

        self.publish(EventType.FEEDBACK_APPLIED, feedback_payload)

        # v5: 偏好反馈写入 ProfileEngine
        if self.profile_engine:
            try:
                user_id = payload.get("user_id", "default")
                self.profile_engine.update_from_feedback(
                    user_id=user_id,
                    topic_id=topic_id,
                    overall_score=overall_score,
                    level=level,
                    style=payload.get("style"),
                )
            except Exception as e:
                logger.warning("Failed to post update review for %s: %s", topic_id, e)
                pass

        logger.info("Review completed: topic=%s, score=%.2f, level=%s",
                     topic_id, overall_score, level)

    def _handle_real_metrics(self, event: Event) -> None:
        """处理 REAL_METRICS_COLLECTED 事件 — 用真实互动数据替换或增强已有复盘

        v6 新增：DataSyncAgent 拉取真实互动数据后触发，替代 mock 指标
        """
        payload = event.payload
        topic_id = payload.get("topic_id", "")
        real_metrics = payload.get("metrics", {})

        if not topic_id or not real_metrics:
            logger.warning("Real metrics event missing topic_id or metrics")
            return

        logger.info(
            "ReviewAgent received real metrics for topic=%s: %s",
            topic_id, list(real_metrics.keys())
        )

        # 用真实数据替换 mock 指标重新复盘
        mock_event = Event(
            type=EventType.CONTENT_PUBLISHED,
            payload={
                "topic_id": topic_id,
                "metrics": real_metrics,
                "is_real_data": True,
                "source": payload.get("source", "data_sync_agent"),
            },
        )
        self._handle_content_published(mock_event)

    def _check_ab_trigger(self, topic_id: str = "") -> dict:
        """检查是否应触发 AB 实验，如触发则创建实验

        Returns:
            dict with "triggered": bool, "experiment_id": Optional[str],
            "experiment_name": Optional[str]
        """
        ab_config = self.config.get("ab_trigger", {})
        min_reviews = ab_config.get("min_reviews", 5)
        score_gap = ab_config.get("score_gap_threshold", 0.15)

        if self._review_count < min_reviews:
            return {"triggered": False}

        if len(self._scores) < 2:
            return {"triggered": False}

        # 最近两条复盘分差 > 阈值时触发
        recent = self._scores[-2:]
        if abs(recent[0] - recent[1]) <= score_gap:
            return {"triggered": False}

        # 触发 AB 实验：通过 ABTestEngine.propose_test 创建
        name = f"auto-ab-topic-{topic_id or 'unknown'}"
        try:
            exp = self.ab_engine.propose_test(
                name=name,
                topic_id=topic_id,
                config={"min_sample_size": ab_config.get("min_sample_size", 5)},
            )
            # 记录当前结果作为 control 组基线
            control_group = Group.A
            self.ab_engine.record_result(
                exp.experiment_id, control_group,
                {"overall_score": recent[-2], "review_count": self._review_count}
            )
            logger.info(
                "AB test triggered: %s (id=%s, score_gap=%.3f)",
                name, exp.experiment_id, abs(recent[0] - recent[1])
            )
            return {
                "triggered": True,
                "experiment_id": exp.experiment_id,
                "experiment_name": name,
            }
        except Exception as e:
            logger.error("AB test creation failed: %s", e)
            return {"triggered": False}

    def _generate_recommendations(self, review: ReviewResult) -> list[str]:
        """生成改进建议"""
        recs = []

        if review.level == "poor":
            recs.append("整体表现低于合格线，建议重新审视选题方向和脚本结构")
        elif review.level == "qualified":
            recs.append("表现合格但有提升空间，关注低分指标优化")
        else:
            recs.append("表现优秀，保持当前策略")

        if review.tier1_score < 0.50:
            recs.append("Tier1 核心指标偏低，重点优化5秒完播率和收藏率")

        if review.search_blind_spot:
            recs.append("搜索数据存在盲区，建议补充数据采集")

        if review.attribution_confidence < 0.40:
            recs.append("归因置信度较低，建议增加数据维度")

        return recs
