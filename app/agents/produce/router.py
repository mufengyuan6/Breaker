"""ProduceAgent 内部 Router 层

职责：
1. 解析用户意图 → 结构化 UserIntent（LLM Function Calling）
2. 安全审核（规则引擎 + LLM 语义审核，两层防护）
3. 内容类型路由（视频/图文/文案）
4. Audio-Driven 参数决策
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Literal, Optional

logger = logging.getLogger(__name__)


@dataclass
class ParsedParams:
    """从自然语言/选题数据解析出的创作参数"""
    topic: str
    duration_sec: int = 60
    style: Optional[str] = None
    bgm_mood: Optional[str] = None
    voice_lang: str = "zh-CN"
    target_platform: Optional[str] = None


@dataclass
class UserIntent:
    """Router 输出：结构化意图对象"""
    task_type: Literal["video_single", "video_sop", "edit", "mixed"] = "video_sop"
    mode: Literal["semantic_workflow", "agent", "conversational"] = "semantic_workflow"
    safety_pass: bool = True
    safety_flags: List[str] = field(default_factory=list)
    parsed_params: ParsedParams = field(default_factory=lambda: ParsedParams(topic=""))
    content_type: Literal["video", "image_text", "text"] = "video"
    # v5: Audio-Driven 参数
    audio_driven: bool = True
    rhythm: Literal["fast", "medium", "slow"] = "medium"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_type": self.task_type,
            "mode": self.mode,
            "safety_pass": self.safety_pass,
            "safety_flags": self.safety_flags,
            "topic": self.parsed_params.topic,
            "duration_sec": self.parsed_params.duration_sec,
            "style": self.parsed_params.style,
            "content_type": self.content_type,
            "audio_driven": self.audio_driven,
            "rhythm": self.rhythm,
        }


class IntentRouter:
    """ProduceAgent 内部 Router 层

    两层安全审核：
    - Stage 1: 敏感词规则引擎（毫秒级，全量检查）
    - Stage 2: LLM 语义审核（仅在规则引擎未命中时调用）
    """

    # 敏感词规则（可扩展）
    DEFAULT_SAFETY_RULES: List[Dict[str, Any]] = [
        {"pattern": "暴力", "flag": "violence"},
        {"pattern": "色情", "flag": "nsfw"},
        {"pattern": "政治敏感", "flag": "political"},
        {"pattern": "违法违规", "flag": "illegal"},
        {"pattern": "人身攻击", "flag": "harassment"},
    ]

    def __init__(
        self,
        llm_client: Any = None,
        safety_rules: Optional[List[Dict[str, Any]]] = None,
    ):
        """
        Args:
            llm_client: LLM 客户端，用于意图解析和语义审核
            safety_rules: 自定义安全规则列表
        """
        self.llm = llm_client
        self._safety_rules = safety_rules or self.DEFAULT_SAFETY_RULES

    # ------------------------------------------------------------------
    # Intent Parsing
    # ------------------------------------------------------------------

    def parse_intent(
        self,
        topic_data: Dict[str, Any],
        user_context: Optional[Dict[str, Any]] = None,
    ) -> UserIntent:
        """解析用户意图 → 结构化输出

        优先使用 LLM Function Calling（Structured Output），
        无 LLM 时从 topic_data 字段直接解析。
        """
        if self.llm and hasattr(self.llm, "invoke"):
            return self._llm_parse(topic_data, user_context or {})

        return self._rule_based_parse(topic_data, user_context or {})

    def _llm_parse(
        self,
        topic_data: Dict[str, Any],
        user_context: Dict[str, Any],
    ) -> UserIntent:
        """LLM Function Calling 解析"""
        prompt = self._build_intent_prompt(topic_data, user_context)
        try:
            result = self.llm.invoke(prompt, response_model=dict)
        except Exception as e:
            logger.warning("LLM intent routing failed, falling back to rule-based: %s", e)
            return self._rule_based_parse(topic_data, user_context)

        return UserIntent(
            task_type=result.get("task_type", "video_sop"),
            mode=result.get("mode", "semantic_workflow"),
            parsed_params=ParsedParams(
                topic=topic_data.get("topic", result.get("topic", "")),
                duration_sec=int(result.get("duration_sec", 60)),
                style=result.get("style"),
                bgm_mood=result.get("bgm_mood"),
                voice_lang=result.get("voice_lang", "zh-CN"),
                target_platform=result.get("target_platform"),
            ),
            content_type=result.get("content_type", "video"),
            audio_driven=result.get("audio_driven", True),
            rhythm=result.get("rhythm", "medium"),
        )

    def _rule_based_parse(
        self,
        topic_data: Dict[str, Any],
        user_context: Dict[str, Any],
    ) -> UserIntent:
        """无 LLM 时的规则解析（fallback）"""
        duration = topic_data.get("duration_sec", 60)
        content_type = topic_data.get("content_type", "video")
        style = topic_data.get("style") or user_context.get("top_style")
        platform = topic_data.get("platform") or user_context.get("platform")

        return UserIntent(
            task_type="video_sop",
            mode="semantic_workflow",
            parsed_params=ParsedParams(
                topic=topic_data.get("topic", ""),
                duration_sec=int(duration),
                style=style,
                target_platform=platform,
            ),
            content_type=content_type,
            audio_driven=(content_type == "video"),
            rhythm=topic_data.get("rhythm", "medium"),
        )

    def _build_intent_prompt(
        self,
        topic_data: Dict[str, Any],
        user_context: Dict[str, Any],
    ) -> str:
        return (
            f"分析以下创作任务并结构化输出：\n"
            f"- 主题：{topic_data.get('topic', '')}\n"
            f"- 时长：{topic_data.get('duration_sec', 60)}秒\n"
            f"- 内容类型：{topic_data.get('content_type', 'video')}\n"
            f"- 用户偏好风格：{user_context.get('top_style', '')}\n"
            f"- 用户阶段：{user_context.get('stage', 1)}\n\n"
            f"返回 JSON：task_type(video_single/video_sop/edit/mixed), "
            f"mode(semantic_workflow/agent/conversational), "
            f"content_type(video/image_text/text), "
            f"audio_driven(bool), rhythm(fast/medium/slow), "
            f"topic, duration_sec, style"
        )

    # ------------------------------------------------------------------
    # Safety Check
    # ------------------------------------------------------------------

    def safety_check(self, intent: UserIntent) -> UserIntent:
        """两层安全审核：规则引擎（毫秒级）→ LLM 语义审核"""

        # Stage 1: 规则引擎 — 检查 ParsedParams 中的所有文本字段
        text_fields = [
            intent.parsed_params.topic,
            intent.parsed_params.style or "",
            intent.parsed_params.bgm_mood or "",
        ]
        combined = " ".join(text_fields).lower()

        for rule in self._safety_rules:
            if rule["pattern"].lower() in combined:
                intent.safety_flags.append(rule["flag"])

        if intent.safety_flags:
            intent.safety_pass = False
            return intent

        # Stage 2: LLM 语义审核（仅规则引擎未命中时调用）
        if self.llm and hasattr(self.llm, "invoke"):
            try:
                semantic_result = self._llm_semantic_check(intent.parsed_params)
                if semantic_result.get("flagged"):
                    intent.safety_flags.extend(semantic_result.get("flags", []))
                    intent.safety_pass = False
            except Exception as e:
                # LLM 审核失败 → fail-open（不阻塞生产）
                logger.debug("LLM safety review failed (fail-open): %s", e)
                pass

        return intent

    def _llm_semantic_check(self, params: ParsedParams) -> Dict[str, Any]:
        """LLM 语义安全审核（处理隐晦表达）"""
        prompt = (
            f"对以下内容进行安全审核，判断是否包含违规内容：\n"
            f"- 主题：{params.topic}\n"
            f"- 风格：{params.style or ''}\n\n"
            f"违规类型：暴力、色情、政治敏感、违法违规、人身攻击\n"
            f"返回 JSON：{{\"flagged\": bool, \"flags\": [\"violence\", ...]}}"
        )
        result = self.llm.invoke(prompt, response_model=dict)
        return result if isinstance(result, dict) else {"flagged": False, "flags": []}

    # ------------------------------------------------------------------
    # Safety Rules Management
    # ------------------------------------------------------------------

    def add_safety_rule(self, pattern: str, flag: str) -> None:
        """添加自定义安全规则"""
        self._safety_rules.append({"pattern": pattern, "flag": flag})

    def get_safety_rules(self) -> List[Dict[str, Any]]:
        return list(self._safety_rules)