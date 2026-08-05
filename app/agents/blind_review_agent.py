"""BlindReviewAgent — 盲审机制 Agent（7 维度评分）

v6 新增：
- 盲审 = 评审者不知道脚本来源（ProducerAgent/SkillLoader/Router），防止路径依赖包庇
- 7 维度评分：clarity / engagement / compliance / originality / structure / pacing / value
- 输出 BLIND_REVIEW_COMPLETED 事件
- fail-closed：评审失败 → 默认阻断 + 记录原因

核心定位：
- ProduceAgent 成品 → BlindReviewAgent 盲审（不知道谁生产的）→ Harness 规则检
- 前端可查看盲审报告 → 决定是否跳过
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from app.agents.base import BaseAgent
from app.event_bus import Event, EventType

logger = logging.getLogger(__name__)


# ============== 违禁词列表 ==============

# 金融类违禁词
FINANCIAL_BANNED = [
    "保本", "稳赚", "无风险", "收益保证", "涨停", "内幕",
    "翻倍", "暴富", "理财必看", "炒股秘籍",
]

# 医疗类违禁词
MEDICAL_BANNED = [
    "治愈", "根治", "特效", "神药", "祖传秘方",
    "包治百病", "立竿见影", "不吃药", "不打针",
]

# 夸大/虚假类
EXAGGERATED_PATTERNS = [
    "必看", "震惊", "紧急通知", "千万别", "马上删",
    "月入", "日赚", "一夜暴富", "零风险",
]

# AI 套话模式词
AI_SLOP_PATTERNS = [
    "首先", "其次", "最后", "值得注意的是", "总的来说",
    "综上所述", "让我们来看看", "我们需要", "在这个",
    "以下是一些", "例如", "比如", "举个例子",
]


@dataclass
class BlindReviewReport:
    """盲审评审报告"""
    overall_score: float
    dimensions: list[dict]  # 7 维评分数组
    verdict: str            # "pass" / "review" / "fail"
    is_blind: bool = True   # 盲审标记
    details: dict = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "overall_score": round(self.overall_score, 4),
            "dimensions": self.dimensions,
            "verdict": self.verdict,
            "is_blind": self.is_blind,
            "details": self.details,
        }


class BlindReviewAgent(BaseAgent):
    """盲审 Agent——不知道脚本来源，7 维度评分"""

    agent_id: str = "blind_review_agent"
    subscribed_events: list[EventType] = [
        EventType.DATA_COLLECTED,
        EventType.PRODUCTION_COMPLETED,
    ]

    def __init__(self, bus=None):
        super().__init__(bus=bus)

    def review(self, script: dict) -> BlindReviewReport:
        """执行盲审评审

        Args:
            script: 脚本/内容 dict，含 title/body/format/word_count 等

        Returns:
            BlindReviewReport 7 维评审报告
        """
        title = script.get("title", "")
        body = script.get("body", "")
        content_type = script.get("format", "video")
        word_count = script.get("word_count", 0)

        # 空输入 → fail-closed
        if not title and not body:
            return BlindReviewReport(
                overall_score=0.0,
                dimensions=[
                    {"name": "clarity", "score": 0.0, "flags": ["内容为空"]},
                    {"name": "engagement", "score": 0.0, "flags": ["无交互吸引力"]},
                    {"name": "compliance", "score": 1.0, "flags": []},
                    {"name": "originality", "score": 0.0, "flags": ["无原创内容"]},
                    {"name": "structure", "score": 0.0, "flags": ["无结构"]},
                    {"name": "pacing", "score": 0.0, "flags": ["无节奏"]},
                    {"name": "value", "score": 0.0, "flags": ["无信息价值"]},
                ],
                verdict="fail",
                details={"reason": "empty_script", "error": "脚本内容为空"},
            )

        full_text = f"{title} {body}"

        # 7 维度评分
        clarity = self._score_clarity(title, word_count)
        engagement = self._score_engagement(title, full_text)
        compliance = self._score_compliance(full_text)
        originality = self._score_originality(full_text)
        structure = self._score_structure(body, content_type)
        pacing = self._score_pacing(word_count, content_type)
        value = self._score_value(full_text, word_count)

        dimensions = [clarity, engagement, compliance, originality, structure, pacing, value]

        # 加权总分
        weights = {
            "clarity": 0.15,
            "engagement": 0.20,
            "compliance": 0.20,   # 合规最重要
            "originality": 0.15,
            "structure": 0.10,
            "pacing": 0.10,
            "value": 0.10,
        }
        overall = sum(
            d["score"] * weights[d["name"]]
            for d in dimensions
        )

        # 判定
        if overall >= 0.7:
            verdict = "pass"
        elif overall >= 0.4:
            verdict = "review"
        else:
            verdict = "fail"

        # 提取 flag
        all_flags = []
        for d in dimensions:
            all_flags.extend(d["flags"])

        return BlindReviewReport(
            overall_score=overall,
            dimensions=dimensions,
            verdict=verdict,
            details={
                "title_length": len(title),
                "body_length": len(body),
                "word_count": word_count,
                "content_type": content_type,
                "flags": all_flags,
            },
        )

    def _score_clarity(self, title: str, word_count: int) -> dict:
        """维度 1：清晰度（标题明确 + 字数达标）"""
        flags = []
        score = 0.0

        if len(title) >= 5:
            score += 0.4
        else:
            flags.append("标题过短（<5字），建议明确表达主题")

        if word_count >= 50:
            score += 0.6
        elif word_count >= 20:
            score += 0.3
            flags.append("内容偏短，建议补充细节")
        else:
            flags.append("字数严重不足，难以表达完整信息")

        return {"name": "clarity", "score": score, "flags": flags}

    def _score_engagement(self, title: str, text: str) -> dict:
        """维度 2：吸引力（标题钩子 + 互动引导）"""
        flags = []
        score = 0.3  # 基础分

        # 标题钩子检测
        hook_indicators = ["?", "！", "揭秘", "必看", "秘籍", "技巧",
                          "指南", "教程", "如何", "为什么", "提升"]
        title_hooks = sum(1 for h in hook_indicators if h in title)
        if title_hooks >= 2:
            score += 0.3
        elif title_hooks >= 1:
            score += 0.15
        else:
            flags.append("标题缺少钩子元素，建议增加悬念/实用承诺")

        # 互动引导
        interaction_signals = ["评论", "点赞", "收藏", "关注", "转发",
                              "告诉我", "你觉得", "你怎么看"]
        if any(s in text for s in interaction_signals):
            score += 0.2
        if "?" in text[-200:]:
            score += 0.2

        return {"name": "engagement", "score": min(score, 1.0), "flags": flags}

    def _score_compliance(self, text: str) -> dict:
        """维度 3：合规性（违禁词检查）"""
        flags = []
        score = 1.0

        text_lower = text.lower()

        for word in FINANCIAL_BANNED:
            if word in text_lower:
                score -= 0.15
                if len(flags) < 3:
                    flags.append(f"含金融敏感词「{word}」")

        for word in MEDICAL_BANNED:
            if word in text_lower:
                score -= 0.15
                if len(flags) < 3:
                    flags.append(f"含医疗敏感词「{word}」")

        for pattern in EXAGGERATED_PATTERNS:
            if pattern in text:
                score -= 0.1
                if len(flags) < 3:
                    flags.append(f"含夸大用语「{pattern}」")

        score = max(score, 0.0)
        if score < 0.7 and not flags:
            flags.append("内容合规风险较高，建议人工审核")
        return {"name": "compliance", "score": score, "flags": flags}

    def _score_originality(self, text: str) -> dict:
        """维度 4：原创性（AI 套话检测）"""
        flags = []
        score = 1.0

        # AI 套话模式匹配
        slop_count = sum(1 for p in AI_SLOP_PATTERNS if p in text)
        if slop_count >= 3:
            score -= 0.4
            flags.append("AI套话模式明显，建议重写为口语化表达")
        elif slop_count >= 1:
            score -= 0.2
            flags.append("含少量AI套话模式，建议人工润色")

        # 重复句式检测
        sentences = [s.strip() for s in text.replace("！", "。").replace("？", "。").split("。") if s.strip()]
        if len(sentences) >= 3:
            from difflib import SequenceMatcher
            sims = []
            for i in range(len(sentences) - 1):
                sim = SequenceMatcher(None, sentences[i], sentences[i+1]).ratio()
                sims.append(sim)
            if sims and sum(sims) / len(sims) > 0.7:
                score -= 0.2
                flags.append("相邻句式结构相似度高，建议变化表达方式")

        return {"name": "originality", "score": max(score, 0.0), "flags": flags}

    def _score_structure(self, body: str, content_type: str) -> dict:
        """维度 5：结构性（层次清晰）"""
        flags = []
        score = 0.0

        if not body:
            return {"name": "structure", "score": 0.0, "flags": ["正文为空"]}

        # 段落结构
        paragraphs = [p.strip() for p in body.split("\n") if p.strip()]
        if len(paragraphs) >= 3:
            score += 0.4
        elif len(paragraphs) >= 1:
            score += 0.2
            flags.append("段落过少，建议分层组织")

        # 层次标记
        structure_markers = ["一、", "二、", "三、", "1.", "2.", "3.",
                            "第一", "第二", "第三", "首先", "其次",
                            "步骤", "方法", "方面"]
        if any(m in body for m in structure_markers):
            score += 0.3
        else:
            flags.append("缺少层次标记，建议使用序号或小标题")

        # 根据内容类型
        if content_type == "copy" and len(body) < 100:
            # 文案可以短
            score += 0.3

        return {"name": "structure", "score": min(score, 1.0), "flags": flags}

    def _score_pacing(self, word_count: int, content_type: str) -> dict:
        """维度 6：节奏感（篇幅适当）"""
        flags = []

        # 不同内容类型的理想字数范围
        ideal_ranges = {
            "video": (100, 800),
            "image_text": (50, 500),
            "copy": (30, 300),
        }
        lo, hi = ideal_ranges.get(content_type, (50, 500))

        if lo <= word_count <= hi:
            score = 1.0
        elif word_count < lo:
            score = word_count / lo * 0.7
            flags.append(f"内容偏短（{word_count}字），建议扩充至{lo}字以上")
        else:
            score = max(0, 1 - (word_count - hi) / hi)
            flags.append(f"内容偏长（{word_count}字），建议精简至{hi}字以内")

        return {"name": "pacing", "score": score, "flags": flags}

    def _score_value(self, text: str, word_count: int) -> dict:
        """维度 7：价值感（信息密度 + 实用度）"""
        flags = []
        score = 0.2  # 基础分

        if word_count >= 100:
            score += 0.2

        # 价值信号词
        value_signals = ["教程", "技巧", "方法", "指南", "经验",
                        "心得", "总结", "干货", "避坑", "注意事项",
                        "区别", "对比", "选择", "推荐", "最佳实践"]
        signal_count = sum(1 for s in value_signals if s in text)
        if signal_count >= 3:
            score += 0.3
        elif signal_count >= 1:
            score += 0.15
        else:
            flags.append("缺少价值信号词，建议突出内容实用性")

        # 可操作信号
        actionable = ["可以", "能够", "建议", "推荐", "试试",
                     "按照", "使用", "操作", "步骤"]
        if any(a in text for a in actionable):
            score += 0.3

        return {"name": "value", "score": min(score, 1.0), "flags": flags}

    def handle_event(self, event: Event) -> None:
        """事件处理——收到内容后执行盲审"""
        script = event.payload.get("script", {})
        report = self.review(script)
        self.publish(EventType.BLIND_REVIEW_COMPLETED, {
            "correlation_id": event.event_id,
            "report": report.to_dict(),
            "source_event": event.type.value,
        })
        logger.info("BlindReview completed: verdict=%s score=%.2f",
                     report.verdict, report.overall_score)

    async def handle_event_async(self, event: Event) -> None:
        """异步事件处理"""
        self.handle_event(event)
