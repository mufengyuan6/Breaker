"""ProfileEngine — 偏好引擎（MemoryManager 应用层）

职责：
1. 计算当前偏好向量（从长期记忆读取+加权计算）
2. 注入各 Screen 的默认选项
3. 管理三种偏好来源的权重
4. 维护 user_theme_context（全局主题上下文）
5. 动态加权（alpha 可配置）
6. 触发记忆渗透

设计决策：ProfileEngine 独立于 MemoryManager。
MemoryManager 是存储层（读写记忆），ProfileEngine 是应用层（计算偏好+注入推荐+维护主题上下文）。
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional


# ============================================================================
# Enums & Constants
# ============================================================================

class PreferenceSource(str, Enum):
    EXPLICIT = "explicit"      # 收藏/导入（用户显式意图）
    INFERRED = "inferred"      # 复盘数据（系统推断）
    INITIAL = "initial"        # 刷卡/问询（初始引导）


class UserStage(int, Enum):
    STAGE_1 = 1   # 有经验+有账号：数据复盘+选题辅助
    STAGE_2 = 2   # 有经验+新账号：视频生产为主
    STAGE_3 = 3   # 无经验：从选题开始全程帮


class PenetrationType(str, Enum):
    TOPIC_RECOMMEND = "topic_recommend"
    PRODUCTION_STYLE = "production_style"
    AI_COLOR = "ai_color"
    COVER_TEMPLATE = "cover_template"
    SCHEDULE_TIME = "schedule_time"
    COPYWRITING_STYLE = "copywriting_style"


# ============================================================================
# Data Models
# ============================================================================

@dataclass
class PreferenceVector:
    """用户偏好向量"""
    niche_weights: Dict[str, float] = field(default_factory=dict)
    style_weights: Dict[str, float] = field(default_factory=dict)
    time_weights: Dict[str, float] = field(default_factory=dict)
    color_weights: Dict[str, float] = field(default_factory=dict)
    copy_weights: Dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "niche_weights": dict(self.niche_weights),
            "style_weights": dict(self.style_weights),
            "time_weights": dict(self.time_weights),
            "color_weights": dict(self.color_weights),
            "copy_weights": dict(self.copy_weights),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "PreferenceVector":
        return cls(
            niche_weights=d.get("niche_weights", {}),
            style_weights=d.get("style_weights", {}),
            time_weights=d.get("time_weights", {}),
            color_weights=d.get("color_weights", {}),
            copy_weights=d.get("copy_weights", {}),
        )


@dataclass
class PenetrationTrigger:
    """渗透触发结果"""
    penetration_type: PenetrationType
    trigger_state: str   # "recommend" / "remind" / "info"
    content: str
    options: List[str] = field(default_factory=list)
    confidence: float = 0.5
    source: str = "inferred"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "penetration_type": self.penetration_type.value,
            "trigger_state": self.trigger_state,
            "content": self.content,
            "options": self.options,
            "confidence": self.confidence,
            "source": self.source,
        }


# ============================================================================
# ProfileEngine
# ============================================================================

class ProfileEngine:
    """偏好引擎（MemoryManager 应用层）

    职责：
    1. 计算当前偏好向量（从长期记忆读取+加权计算）
    2. 注入各 Screen 的默认选项
    3. 管理三种偏好来源的权重
    4. 维护 user_theme_context（全局主题上下文）
    5. 动态加权（alpha 可配置，默认 0.3）
    6. 触发记忆渗透
    """

    # 偏好来源权重系数
    SOURCE_WEIGHTS: Dict[PreferenceSource, float] = {
        PreferenceSource.EXPLICIT: 1.5,
        PreferenceSource.INFERRED: 1.0,
        PreferenceSource.INITIAL: 0.7,
    }

    DEFAULT_ALPHA: float = 0.3

    ALPHA_PRESETS: Dict[str, float] = {
        "conservative": 0.15,
        "balanced": 0.30,
        "aggressive": 0.50,
    }

    def __init__(
        self,
        memory_manager: Any = None,
        feature_flag: Any = None,
        llm_caller: Any = None,
    ):
        """
        Args:
            memory_manager: MemoryManager 实例（存储层）
            feature_flag: FeatureFlag 实例（控制渗透开关）
            llm_caller: LLM 调用函数（用于 describe_profile）
        """
        self.memory = memory_manager
        self.flags = feature_flag
        self._llm_caller = llm_caller
        self._alpha: float = self.DEFAULT_ALPHA

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def get_preference_vector(self, user_id: str) -> PreferenceVector:
        """计算当前偏好向量"""
        if not self.memory:
            return PreferenceVector()

        # 从长期记忆读取各维度偏好
        niche_prefs = self._safe_get_long_term(user_id, "niche_preferences")
        style_prefs = self._safe_get_long_term(user_id, "style_evolution")
        feedback_prefs = self._safe_get_long_term(user_id, "feedback_history")
        collection_prefs = self._safe_get_long_term(user_id, "collection_preferences")

        vector = PreferenceVector()

        # 赛道权重：合并 inferred + explicit
        for pref in niche_prefs:
            source = PreferenceSource(pref.get("source", "inferred"))
            weight = self.SOURCE_WEIGHTS.get(source, 1.0)
            niche = pref.get("niche", "")
            vector.niche_weights[niche] = (
                vector.niche_weights.get(niche, 0)
                + weight * pref.get("weight", 0.5)
            )

        for pref in style_prefs:
            source = PreferenceSource(pref.get("source", "inferred"))
            weight = self.SOURCE_WEIGHTS.get(source, 1.0)
            style = pref.get("style", "")
            vector.style_weights[style] = (
                vector.style_weights.get(style, 0)
                + weight * pref.get("weight", 0.5)
            )

        for pref in feedback_prefs:
            source = PreferenceSource(pref.get("source", "inferred"))
            weight = self.SOURCE_WEIGHTS.get(source, 1.0)
            key = pref.get("time_slot", pref.get("hour", ""))
            if key:
                vector.time_weights[str(key)] = (
                    vector.time_weights.get(str(key), 0)
                    + weight * pref.get("weight", 0.5)
                )

        for pref in collection_prefs:
            source = PreferenceSource(pref.get("source", "explicit"))
            weight = self.SOURCE_WEIGHTS.get(source, 1.5)
            color = pref.get("color_theme", "")
            theme = pref.get("theme", "")
            copywriting = pref.get("copywriting_style", "")
            if color:
                vector.color_weights[color] = (
                    vector.color_weights.get(color, 0)
                    + weight * pref.get("weight", 0.5)
                )
            if copywriting:
                vector.copy_weights[copywriting] = (
                    vector.copy_weights.get(copywriting, 0)
                    + weight * pref.get("weight", 0.5)
                )
            if theme and not color and not copywriting:
                vector.color_weights[theme] = (
                    vector.color_weights.get(theme, 0)
                    + weight * pref.get("weight", 0.5)
                )

        # Feed copywriting styles from feedback_history
        for pref in feedback_prefs:
            copy_style = pref.get("copywriting_style", "")
            if copy_style:
                source = PreferenceSource(pref.get("source", "inferred"))
                weight = self.SOURCE_WEIGHTS.get(source, 1.0)
                vector.copy_weights[copy_style] = (
                    vector.copy_weights.get(copy_style, 0)
                    + weight * pref.get("weight", 0.5)
                )

        return vector

    # ------------------------------------------------------------------

    def get_user_stage(self, user_id: str) -> UserStage:
        """获取用户阶段（渐进式诊断三阶段分流）"""
        if not self.memory:
            return UserStage.STAGE_3

        profile = self._safe_get_long_term(user_id, "user_profile")
        if not profile:
            return UserStage.STAGE_3

        # 取最新一条记录中的 stage 字段
        stage_val = profile[-1].get("stage", 3) if profile else 3
        return UserStage(stage_val)

    # ------------------------------------------------------------------

    def get_theme_context(self, user_id: str) -> Dict[str, Any]:
        """获取全局主题上下文"""
        vector = self.get_preference_vector(user_id)

        top_niches = sorted(
            vector.niche_weights.items(), key=lambda x: -x[1]
        )[:3]
        top_styles = sorted(
            vector.style_weights.items(), key=lambda x: -x[1]
        )[:2]

        return {
            "user_id": user_id,
            "top_niches": [n[0] for n in top_niches],
            "top_styles": [s[0] for s in top_styles],
            "primary_theme": top_niches[0][0] if top_niches else "general",
        }

    # ------------------------------------------------------------------
    # Penetration (记忆渗透)
    # ------------------------------------------------------------------

    def trigger_penetration(
        self,
        user_id: str,
        penetration_type: str,
        data: Optional[Dict[str, Any]] = None,
    ) -> Optional[PenetrationTrigger]:
        """触发记忆渗透"""
        if self.flags and hasattr(self.flags, "is_enabled"):
            if not self.flags.is_enabled("memory_penetration"):
                return None

        vector = self.get_preference_vector(user_id)

        if penetration_type == "topic_recommend":
            return self._penetrate_topic(vector, data or {})
        elif penetration_type == "production_style":
            return self._penetrate_style(vector, data or {})
        elif penetration_type == "schedule_time":
            return self._penetrate_schedule(vector, data or {})
        elif penetration_type == "ai_color":
            return self._penetrate_color(vector, data or {})
        elif penetration_type == "cover_template":
            return self._penetrate_cover(vector, data or {})
        elif penetration_type == "copywriting_style":
            return self._penetrate_copywriting(vector, data or {})

        return None

    # ------------------------------------------------------------------
    # Dynamic Weighting
    # ------------------------------------------------------------------

    def update_with_new_data(
        self,
        user_id: str,
        data_type: str,
        new_data: Dict[str, Any],
        source: PreferenceSource,
    ) -> None:
        """动态加权更新（防止爆款覆盖旧知识）

        使用 exp 指数衰减公式（参考 Temporal Dynamics 论文）：
        weight = exp(-decay_factor * days_diff / 365)
        """
        if not self.memory:
            return

        current = self._safe_get_long_term(user_id, data_type)
        decay_factor = self._alpha
        now = datetime.now()

        if current:
            for record in current:
                created_str = record.get("created_at")
                if created_str:
                    try:
                        created_dt = datetime.fromisoformat(created_str)
                        days_diff = (now - created_dt).days
                    except (ValueError, TypeError):
                        days_diff = 0
                else:
                    days_diff = 0

                decay_weight = math.exp(-decay_factor * days_diff / 365)
                for key in new_data:
                    old_val = record.get(key, 0)
                    if key not in new_data or new_data[key] == 0:
                        new_data[key] = old_val * decay_weight
                    else:
                        new_data[key] = (
                            0.6 * new_data[key] + 0.4 * old_val * decay_weight
                        )

        entry = {**new_data, "source": source.value, "created_at": now.isoformat()}
        has_save = hasattr(self.memory, "save_long_term")
        if has_save:
            self.memory.save_long_term(
                user_id=user_id,
                memory_type=data_type,
                data=entry,
            )

    # ------------------------------------------------------------------

    def update_from_feedback(
        self,
        user_id: str,
        topic_id: str,
        overall_score: float,
        level: str,
        style: Optional[str] = None,
    ) -> None:
        """从复盘反馈更新偏好（ReviewAgent 调用）

        高分内容 → inferred 偏好写入长期记忆
        """
        if not self.memory:
            return

        # 仅 excellent/good 级别写入偏好
        if level not in ("excellent", "good"):
            return

        feedback_data: Dict[str, Any] = {
            "topic_id": topic_id,
            "overall_score": overall_score,
            "level": level,
        }
        if style:
            feedback_data["style"] = style

        self.update_with_new_data(
            user_id=user_id,
            data_type="review_feedback",
            new_data=feedback_data,
            source=PreferenceSource.INFERRED,
        )

    def set_alpha_preset(self, preset: str) -> None:
        """设置动态加权档位"""
        self._alpha = self.ALPHA_PRESETS.get(preset, self.DEFAULT_ALPHA)

    @property
    def alpha(self) -> float:
        return self._alpha

    @classmethod
    def alpha_presets(cls) -> Dict[str, float]:
        return dict(cls.ALPHA_PRESETS)

    # ------------------------------------------------------------------
    # Profile Description
    # ------------------------------------------------------------------

    def describe_profile(self, user_id: str) -> str:
        """将偏好向量转化为自然语言画像描述（可解释性）

        单次 LLM 调用，展示在 Screen5 画像概览区。
        """
        vector = self.get_preference_vector(user_id)
        theme = self.get_theme_context(user_id)
        stage = self.get_user_stage(user_id)

        stage_label = {
            1: "有经验创作者",
            2: "AI赛道入门者",
            3: "新手创作者",
        }

        prompt = (
            f"基于以下偏好向量，用50-80字生成一段自然语言用户画像描述：\n"
            f"- 阶段：{stage_label.get(stage.value, '新手')}\n"
            f"- 主导赛道：{theme.get('primary_theme', '通用')}\n"
            f"- 赛道权重：{vector.niche_weights}\n"
            f"- 风格权重：{vector.style_weights}\n"
            f"- 时间权重：{vector.time_weights}\n"
            f"- alpha档位：{self._alpha}\n\n"
            f"要求：中文、一句话总结+2-3个细节、中性客观语气、不超过80字。"
        )

        if self._llm_caller:
            return self._llm_caller(prompt, max_tokens=120)

        # 无 LLM 时返回模板化描述
        primary = theme.get("primary_theme", "通用")
        top_style = (
            sorted(vector.style_weights.items(), key=lambda x: -x[1])[0][0]
            if vector.style_weights
            else "自然"
        )
        return (
            f"一位{stage_label.get(stage.value, '新手创作者')}，"
            f"专注{primary}赛道，偏好{top_style}风格。"
        )

    # ==================================================================
    # Internal Penetration Methods
    # ==================================================================

    def _penetrate_topic(
        self,
        vector: PreferenceVector,
        data: Dict[str, Any],
    ) -> Optional[PenetrationTrigger]:
        """选题渗透"""
        performance = data.get("performance", 0)
        avg = data.get("average", 0)

        if avg > 0 and performance > avg * 1.2:
            return PenetrationTrigger(
                penetration_type=PenetrationType.TOPIC_RECOMMEND,
                trigger_state="recommend",
                content=f"你上周{data.get('topic_type', 'XX')}表现好，要不要继续？",
                options=["采纳", "调整", "跳过"],
                confidence=0.85,
            )
        elif avg > 0 and performance < avg * 0.8:
            return PenetrationTrigger(
                penetration_type=PenetrationType.TOPIC_RECOMMEND,
                trigger_state="remind",
                content=f"你上周{data.get('topic_type', 'XX')}效果不太好，要不要试试别的？",
                options=["更换", "坚持", "看建议"],
                confidence=0.7,
            )

        # Fallback info trigger when topic_type is available
        if data.get("topic_type"):
            return PenetrationTrigger(
                penetration_type=PenetrationType.TOPIC_RECOMMEND,
                trigger_state="info",
                content="你之前在这个方向表现最好",
                confidence=0.5,
            )
        return None

    # ------------------------------------------------------------------

    def _penetrate_style(
        self,
        vector: PreferenceVector,
        data: Dict[str, Any],
    ) -> Optional[PenetrationTrigger]:
        """风格渗透"""
        if not vector.style_weights:
            return None

        top_style = max(vector.style_weights.items(), key=lambda x: x[1])
        return PenetrationTrigger(
            penetration_type=PenetrationType.PRODUCTION_STYLE,
            trigger_state="recommend",
            content=f"你上周用{top_style[0]}效果最好",
            options=["采纳", "跳过"],
            confidence=0.7,
        )

    # ------------------------------------------------------------------

    def _penetrate_schedule(
        self,
        vector: PreferenceVector,
        data: Dict[str, Any],
    ) -> Optional[PenetrationTrigger]:
        """排期渗透"""
        if vector.time_weights:
            top_time = max(vector.time_weights.items(), key=lambda x: x[1])
            return PenetrationTrigger(
                penetration_type=PenetrationType.SCHEDULE_TIME,
                trigger_state="info",
                content=f"你之前在{top_time[0]}发效果最好",
                confidence=0.6,
            )

        return PenetrationTrigger(
            penetration_type=PenetrationType.SCHEDULE_TIME,
            trigger_state="info",
            content="根据时令和热点推荐发布时间",
            confidence=0.3,
            source="generic",
        )

    # ------------------------------------------------------------------

    def _penetrate_color(
        self,
        vector: PreferenceVector,
        data: Dict[str, Any],
    ) -> Optional[PenetrationTrigger]:
        """AI 调色渗透"""
        if not vector.color_weights:
            return None

        top_color = max(vector.color_weights.items(), key=lambda x: x[1])
        return PenetrationTrigger(
            penetration_type=PenetrationType.AI_COLOR,
            trigger_state="recommend",
            content=f"你之前用{top_color[0]}调色风格效果最好",
            options=["采纳", "跳过"],
            confidence=0.65,
        )

    # ------------------------------------------------------------------

    def _penetrate_cover(
        self,
        vector: PreferenceVector,
        data: Dict[str, Any],
    ) -> Optional[PenetrationTrigger]:
        """封面模板渗透"""
        if not vector.time_weights:
            return None
        return PenetrationTrigger(
            penetration_type=PenetrationType.COVER_TEMPLATE,
            trigger_state="info",
            content="根据你的赛道推荐封面模板",
            confidence=0.5,
        )

    # ------------------------------------------------------------------

    def _penetrate_copywriting(
        self,
        vector: PreferenceVector,
        data: Dict[str, Any],
    ) -> Optional[PenetrationTrigger]:
        """文案风格渗透"""
        if not vector.copy_weights:
            return None
        top_copy = max(vector.copy_weights.items(), key=lambda x: x[1])
        return PenetrationTrigger(
            penetration_type=PenetrationType.COPYWRITING_STYLE,
            trigger_state="recommend",
            content=f"你之前用{top_copy[0]}文案风格效果最好",
            options=["采纳", "跳过"],
            confidence=0.65,
        )

    # ==================================================================
    # Helpers
    # ==================================================================

    def _safe_get_long_term(
        self,
        user_id: str,
        memory_type: str,
    ) -> list:
        """安全读取长期记忆，返回列表"""
        if not self.memory:
            return []
        try:
            result = self.memory.get_long_term(user_id, memory_type)
            return result if isinstance(result, list) else []
        except Exception as e:
            logger.warning("Failed to get long-term memory for %s/%s: %s", user_id, memory_type, e)
            return []