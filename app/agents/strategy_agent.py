"""StrategyAgent — 战略审核Agent（六维战略审核）

核心职责：
1. 订阅 DATA_COLLECTED 事件（热点数据就绪）
2. 六维战略审核：账号定位 / 受众匹配 / 内容调性 / 差异化 / 长期价值 / 风险合规
3. 输出战略审核报告，供 TopicAgent 评分参考
4. 发布 STRATEGY_REVIEWED 事件

v6新增：从"功能描述"升级为真实战略审核Agent
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Optional

from app.agents.base import BaseAgent
from app.event_bus import Event, EventType

logger = logging.getLogger(__name__)


# ============== 数据结构 ==============

@dataclass
class StrategyDimension:
    """战略维度评分"""
    name: str
    score: float  # 0-1
    weight: float
    reasoning: str = ""
    flags: list[str] = field(default_factory=list)


@dataclass
class StrategyReview:
    """战略审核结果"""
    topic_id: str
    keyword: str
    overall_score: float  # 加权总分
    dimensions: list[StrategyDimension]
    verdict: str  # "pass" / "review" / "reject"
    recommendations: list[str] = field(default_factory=list)
    risk_flags: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "topic_id": self.topic_id,
            "keyword": self.keyword,
            "overall_score": round(self.overall_score, 4),
            "dimensions": [
                {
                    "name": d.name,
                    "score": round(d.score, 4),
                    "weight": d.weight,
                    "reasoning": d.reasoning,
                    "flags": d.flags,
                }
                for d in self.dimensions
            ],
            "verdict": self.verdict,
            "recommendations": self.recommendations,
            "risk_flags": self.risk_flags,
        }


# ============== StrategyAgent ==============

class StrategyAgent(BaseAgent):
    """战略审核Agent — 六维战略审核

    用法:
        agent = StrategyAgent(config=strategy_config)
        agent.start()
        # 自动订阅 DATA_COLLECTED 事件并审核
    """

    agent_id = "strategy_agent"
    subscribed_events = [EventType.DATA_COLLECTED]

    def __init__(self, config: dict, bus=None):
        super().__init__(bus=bus)
        self.config = config or {}
        # 六维权重（可配置）
        self.weights = self.config.get("weights", {
            "positioning": 0.20,   # 账号定位匹配
            "audience": 0.20,      # 受众匹配度
            "tone": 0.15,          # 内容调性
            "differentiation": 0.20,  # 差异化
            "long_term": 0.15,     # 长期价值
            "risk": 0.10,          # 风险合规
        })
        # 审核阈值
        self.pass_threshold = self.config.get("pass_threshold", 0.65)
        self.review_threshold = self.config.get("review_threshold", 0.45)

    def handle_event(self, event: Event) -> None:
        """处理 DATA_COLLECTED 事件 — 对热点进行战略审核"""
        payload = event.payload
        topics = payload.get("topics", [])

        for topic in topics:
            review = self._review_topic(topic)
            logger.info(
                "Strategy review for '%s': %.3f (%s)",
                review.keyword, review.overall_score, review.verdict
            )

            # 发布战略审核结果（供TopicAgent参考）
            self.publish(EventType.STRATEGY_REVIEWED, {
                "topic_id": review.topic_id,
                "keyword": review.keyword,
                "strategy_score": review.overall_score,
                "verdict": review.verdict,
                "dimensions": review.to_dict()["dimensions"],
                "recommendations": review.recommendations,
                "risk_flags": review.risk_flags,
            })

    def _review_topic(self, topic: dict) -> StrategyReview:
        """对单个选题进行六维战略审核"""
        keyword = topic.get("keyword", "")
        topic_id = topic.get("topic_id", "")
        tags = topic.get("tags", [])
        description = topic.get("description", "")

        dimensions = []

        # D1: 账号定位匹配（AI知识传播赛道）
        d1 = self._evaluate_positioning(keyword, tags)
        dimensions.append(d1)

        # D2: 受众匹配度（18-35岁AI兴趣人群）
        d2 = self._evaluate_audience(keyword, tags, description)
        dimensions.append(d2)

        # D3: 内容调性（实用教程 > 概念科普 > 技术深度）
        d3 = self._evaluate_tone(keyword, tags, description)
        dimensions.append(d3)

        # D4: 差异化（是否已有大量同类内容）
        d4 = self._evaluate_differentiation(keyword, tags)
        dimensions.append(d4)

        # D5: 长期价值（是否可持续产出系列内容）
        d5 = self._evaluate_long_term(keyword, tags)
        dimensions.append(d5)

        # D6: 风险合规（版权/敏感/平台规则）
        d6 = self._evaluate_risk(keyword, tags, description)
        dimensions.append(d6)

        # 计算加权总分
        total_weight = sum(d.weight for d in dimensions)
        overall = sum(d.score * d.weight for d in dimensions) / total_weight if total_weight > 0 else 0.0

        # 判定 verdict
        if overall >= self.pass_threshold:
            verdict = "pass"
        elif overall >= self.review_threshold:
            verdict = "review"
        else:
            verdict = "reject"

        # 收集推荐和风险标记
        recommendations = []
        risk_flags = []
        for d in dimensions:
            if d.score < 0.5:
                recommendations.append(f"{d.name}: {d.reasoning}")
            risk_flags.extend(d.flags)

        return StrategyReview(
            topic_id=topic_id,
            keyword=keyword,
            overall_score=overall,
            dimensions=dimensions,
            verdict=verdict,
            recommendations=recommendations,
            risk_flags=list(set(risk_flags)),
        )

    # ============== 六维评估方法 ==============

    def _evaluate_positioning(self, keyword: str, tags: list[str]) -> StrategyDimension:
        """D1: 账号定位匹配 — AI知识传播赛道"""
        ai_keywords = {
            "ai", "人工智能", "chatgpt", "claude", "gpt", "llm", "大模型",
            "机器学习", "深度学习", "神经网络", "prompt", "提示词",
            "midjourney", "stable diffusion", "ai绘画", "ai工具",
            "agent", "智能体", "rag", "向量数据库", "fine-tuning",
            "openai", "anthropic", "google", "gemini", "copilot",
        }

        keyword_lower = keyword.lower()
        tags_lower = [t.lower() for t in tags]

        # 计算匹配度
        matches = 0
        for ak in ai_keywords:
            if ak in keyword_lower or any(ak in t for t in tags_lower):
                matches += 1

        # 归一化到 0-1（最多匹配10个得满分）
        score = min(matches / 3, 1.0)

        if score >= 0.7:
            reasoning = f"'{keyword}' 高度匹配AI知识传播赛道"
            flags = []
        elif score >= 0.4:
            reasoning = f"'{keyword}' 部分匹配AI赛道，建议补充AI相关标签"
            flags = ["partial_match"]
        else:
            reasoning = f"'{keyword}' 与AI知识传播赛道关联度低"
            flags = ["mismatch"]

        return StrategyDimension(
            name="positioning",
            score=score,
            weight=self.weights["positioning"],
            reasoning=reasoning,
            flags=flags,
        )

    def _evaluate_audience(self, keyword: str, tags: list[str],
                           description: str) -> StrategyDimension:
        """D2: 受众匹配度 — 18-35岁AI兴趣人群"""
        # 受众友好度关键词
        beginner_friendly = {
            "教程", "入门", "新手", "零基础", "简单", "快速", "3步",
            "5分钟", "一键", "自动", "傻瓜式", "手把手", "保姆级",
            "攻略", "指南", "测评", "对比", "推荐",
        }
        advanced = {
            "论文", "算法", "模型架构", "训练", "调参", "量化",
            "推理优化", "分布式", "kubernetes", "docker",
        }

        text = f"{keyword} {' '.join(tags)} {description}"

        beginner_count = sum(1 for w in beginner_friendly if w in text)
        advanced_count = sum(1 for w in advanced if w in text)

        # 受众匹配度：初学者友好内容得分高
        if beginner_count > 0:
            score = min(0.6 + beginner_count * 0.1, 1.0)
            reasoning = f"内容面向初学者，匹配大众受众（发现{beginner_count}个友好信号）"
        elif advanced_count > 0:
            score = max(0.3 - advanced_count * 0.05, 0.1)
            reasoning = f"内容偏技术深度，受众较窄（发现{advanced_count}个深度信号）"
        else:
            score = 0.5
            reasoning = "受众定位不明确，建议明确面向初学者或进阶者"

        return StrategyDimension(
            name="audience",
            score=score,
            weight=self.weights["audience"],
            reasoning=reasoning,
            flags=["beginner_friendly"] if beginner_count > 0 else [],
        )

    def _evaluate_tone(self, keyword: str, tags: list[str],
                       description: str) -> StrategyDimension:
        """D3: 内容调性 — 实用教程 > 概念科普 > 技术深度"""
        text = f"{keyword} {' '.join(tags)} {description}"

        # 调性识别
        tutorial_signals = ["教程", "how to", "guide", "步骤", "教学", "实操"]
        concept_signals = ["介绍", "是什么", "原理", "概念", "科普", "解读"]
        deep_signals = ["深度", "源码", "实现", "架构", "优化", "进阶"]

        tutorial_score = sum(1 for s in tutorial_signals if s in text)
        concept_score = sum(1 for s in concept_signals if s in text)
        deep_score = sum(1 for s in deep_signals if s in text)

        if tutorial_score > 0:
            score = 0.9
            reasoning = "实用教程调性，高互动率预期"
        elif concept_score > 0:
            score = 0.7
            reasoning = "概念科普调性，中等互动率"
        elif deep_score > 0:
            score = 0.5
            reasoning = "技术深度调性，受众较窄"
        else:
            score = 0.6
            reasoning = "调性不明确，建议明确内容类型"

        return StrategyDimension(
            name="tone",
            score=score,
            weight=self.weights["tone"],
            reasoning=reasoning,
            flags=[],
        )

    def _evaluate_differentiation(self, keyword: str, tags: list[str]) -> StrategyDimension:
        """D4: 差异化 — 是否已有大量同类内容"""
        # 常见低差异化关键词（红海词）
        red_sea = {
            "chatgpt教程", "ai绘画", "midjourney教程", "gpt4",
            "人工智能介绍", "什么是ai", "ai入门",
        }
        # 高差异化信号
        blue_ocean = {
            "冷门", "小众", "新工具", "首发", "独家", "实测",
            "对比", "避坑", "踩雷", "隐藏功能", "高级技巧",
        }

        keyword_lower = keyword.lower()

        # 检查红海词
        is_red_sea = any(rs in keyword_lower for rs in red_sea)
        is_blue_ocean = any(bo in keyword_lower for bo in blue_ocean)

        if is_blue_ocean:
            score = 0.9
            reasoning = "内容具有差异化角度，蓝海特征"
        elif is_red_sea:
            score = 0.3
            reasoning = "红海关键词，竞争激烈，需找到独特角度"
        else:
            score = 0.6
            reasoning = "差异化程度一般，建议寻找独特切入点"

        return StrategyDimension(
            name="differentiation",
            score=score,
            weight=self.weights["differentiation"],
            reasoning=reasoning,
            flags=["red_sea"] if is_red_sea else ["blue_ocean"] if is_blue_ocean else [],
        )

    def _evaluate_long_term(self, keyword: str, tags: list[str]) -> StrategyDimension:
        """D5: 长期价值 — 是否可持续产出系列内容"""
        # 可持续系列信号
        series_signals = {
            "系列", "第", "合集", "盘点", "排行榜", "周报", "日报",
            "工具", "软件", "应用", "插件", "扩展",
        }
        # 一次性内容信号
        one_shot = {
            "突发", "紧急", "快讯", "刚刚", "独家爆料",
        }

        keyword_lower = keyword.lower()

        has_series = any(s in keyword_lower for s in series_signals)
        has_one_shot = any(o in keyword_lower for o in one_shot)

        if has_series:
            score = 0.85
            reasoning = "可持续系列内容，长期价值高"
        elif has_one_shot:
            score = 0.4
            reasoning = "一次性热点内容，长期价值有限"
        else:
            score = 0.6
            reasoning = "可尝试发展为系列内容"

        return StrategyDimension(
            name="long_term",
            score=score,
            weight=self.weights["long_term"],
            reasoning=reasoning,
            flags=[],
        )

    def _evaluate_risk(self, keyword: str, tags: list[str],
                       description: str) -> StrategyDimension:
        """D6: 风险合规 — 版权/敏感/平台规则"""
        text = f"{keyword} {' '.join(tags)} {description}"

        # 风险关键词
        high_risk = {
            "破解", "盗版", "翻墙", "vpn", "代理", "免费账号",
            "共享", "白嫖", "薅羊毛", "漏洞", "攻击",
        }
        medium_risk = {
            "替代", "取代", "失业", "裁员", "威胁", "危险",
        }

        high_count = sum(1 for r in high_risk if r in text)
        medium_count = sum(1 for r in medium_risk if r in text)

        if high_count > 0:
            score = 0.1
            reasoning = f"发现{high_count}个高风险关键词，可能触发平台规则"
            flags = ["high_risk"] * high_count
        elif medium_count > 0:
            score = 0.5
            reasoning = f"发现{medium_count}个敏感关键词，需谨慎处理"
            flags = ["medium_risk"] * medium_count
        else:
            score = 0.9
            reasoning = "无明显风险关键词，合规性良好"
            flags = []

        return StrategyDimension(
            name="risk",
            score=score,
            weight=self.weights["risk"],
            reasoning=reasoning,
            flags=flags,
        )
