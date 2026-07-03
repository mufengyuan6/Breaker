"""ImageProcessor — 三层图片处理

L1: 基础滤镜（亮度/对比度/饱和度/锐化）
L2: 风格迁移（预设风格 + 参数微调）
L3: AI 调色（ProfileEngine 偏好驱动 + 色彩一致性）

参考 Design v5 §2.2a.7
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


# ============================================================================
# Data Models
# ============================================================================

@dataclass
class ImageInput:
    """图片输入"""
    url: str
    width: int = 1920
    height: int = 1080
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ImageOutput:
    """图片输出"""
    url: str
    width: int = 1920
    height: int = 1080
    processing_applied: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class FilterParams:
    """L1 基础滤镜参数"""
    brightness: float = 0.0     # -1.0 ~ 1.0
    contrast: float = 0.0       # -1.0 ~ 1.0
    saturation: float = 0.0     # -1.0 ~ 1.0
    sharpness: float = 0.0      # 0.0 ~ 2.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "brightness": self.brightness,
            "contrast": self.contrast,
            "saturation": self.saturation,
            "sharpness": self.sharpness,
        }


@dataclass
class StylePreset:
    """L2 风格预设"""
    style_id: str
    name: str
    strength: float = 0.8       # 0.0 ~ 1.0
    params: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "style_id": self.style_id,
            "name": self.name,
            "strength": self.strength,
            "params": self.params,
        }


# ============================================================================
# ImageProcessor
# ============================================================================

class ImageProcessor:
    """三层图片处理

    L1: 基础滤镜 → 快速调整
    L2: 风格迁移 → 艺术效果
    L3: AI 调色 → ProfileEngine 偏好驱动
    """

    # 内置风格预设
    BUILTIN_STYLES: Dict[str, StylePreset] = {
        "cinematic": StylePreset(style_id="cinematic", name="电影感",
                                  strength=0.8, params={"warm_shift": 0.2}),
        "vintage": StylePreset(style_id="vintage", name="复古",
                                strength=0.7, params={"fade": 0.3}),
        "vivid": StylePreset(style_id="vivid", name="鲜艳",
                              strength=0.6, params={"sat_boost": 0.3}),
        "minimalist": StylePreset(style_id="minimalist", name="极简",
                                   strength=0.5, params={"desat": 0.2}),
        "cyberpunk": StylePreset(style_id="cyberpunk", name="赛博朋克",
                                  strength=0.8, params={"neon_shift": 0.4}),
    }

    def __init__(self, profile_engine: Any = None,
                 render_fn: Optional[Any] = None):
        """
        Args:
            profile_engine: ProfileEngine 实例（L3 AI 调色用）
            render_fn: 图片渲染回调
        """
        self.profile_engine = profile_engine
        self.render_fn = render_fn

        # 🆕 v6: 场景级调色盘（主题→场景→专属色调）
        self.scene_color_themes: Dict[str, Dict[str, Dict[str, Any]]] = {
            "美食": {
                "烘焙厨房": {"h_range": [20, 35], "s_scale": 1.3, "v_scale": 1.15, "desc": "暖黄"},
                "日料餐厅": {"h_range": [180, 200], "s_scale": 0.9, "v_scale": 1.05, "desc": "冷青"},
                "夜市排档": {"h_range": [10, 30], "s_scale": 1.4, "v_scale": 1.0, "desc": "浓暖"},
                "咖啡店":   {"h_range": [15, 25], "s_scale": 0.85, "v_scale": 0.95, "desc": "暖棕"},
            },
            "科技": {
                "实验室":     {"h_range": [220, 250], "s_scale": 0.8, "v_scale": 1.1, "desc": "冷白"},
                "服务器机房": {"h_range": [210, 230], "s_scale": 0.7, "v_scale": 0.85, "desc": "冷暗"},
                "产品发布会": {"h_range": [0, 0], "s_scale": 1.2, "v_scale": 1.2, "desc": "高亮"},
            },
            "旅行": {
                "海滩日落": {"h_range": [10, 30], "s_scale": 1.3, "v_scale": 1.0, "desc": "金橙"},
                "山林徒步": {"h_range": [80, 130], "s_scale": 1.2, "v_scale": 0.95, "desc": "青绿"},
                "城市夜景": {"h_range": [240, 280], "s_scale": 1.3, "v_scale": 0.7, "desc": "霓虹暗"},
            },
        }

    def process(self, image: ImageInput,
                filter_params: Optional[FilterParams] = None,
                style: Optional[str] = None,
                user_id: Optional[str] = None,
                skip_layers: Optional[List[int]] = None) -> ImageOutput:
        """三层图片处理

        Args:
            image: 输入图片
            filter_params: L1 滤镜参数
            style: L2 风格 ID
            user_id: L3 AI 调色用的用户 ID
            skip_layers: 跳过的层（如 [3] 跳过 AI 调色）
        """
        skip = skip_layers or []
        applied = []
        current_url = image.url

        # L1: 基础滤镜
        if 1 not in skip and filter_params:
            current_url = self._apply_l1_filter(current_url, filter_params)
            applied.append("L1_filter")

        # L2: 风格迁移
        if 2 not in skip and style:
            new_url = self._apply_l2_style(current_url, style)
            if new_url != current_url:
                current_url = new_url
                applied.append(f"L2_style:{style}")

        # L3: AI 调色
        if 3 not in skip and user_id and self.profile_engine:
            current_url = self._apply_l3_ai_color(current_url, user_id)
            applied.append("L3_ai_color")

        return ImageOutput(
            url=current_url,
            width=image.width,
            height=image.height,
            processing_applied=applied,
        )

    # ------------------------------------------------------------------
    # L1: 基础滤镜
    # ------------------------------------------------------------------

    def _apply_l1_filter(self, url: str, params: FilterParams) -> str:
        """L1 基础滤镜（亮度/对比度/饱和度/锐化）"""
        if self.render_fn:
            try:
                return self.render_fn(url, "filter", params.to_dict())
            except Exception as e:
                logger.warning("L1 filter render failed for %s: %s", url, e)
                pass
        # Mock fallback: 附加查询参数
        return f"{url}?filter=b{params.brightness}_c{params.contrast}_s{params.saturation}"

    # ------------------------------------------------------------------
    # L2: 风格迁移
    # ------------------------------------------------------------------

    def _apply_l2_style(self, url: str, style_id: str) -> str:
        """L2 风格迁移"""
        preset = self.BUILTIN_STYLES.get(style_id)
        if not preset:
            logger.warning("Unknown style preset: %s, skipping L2", style_id)
            return url

        if self.render_fn:
            try:
                return self.render_fn(url, "style", preset.to_dict())
            except Exception as e:
                logger.warning("L2 style render failed for %s (style=%s): %s", url, style_id, e)
                pass
        # Mock fallback
        return f"{url}?style={style_id}&strength={preset.strength}"

    # ------------------------------------------------------------------
    # L3: AI 调色
    # ------------------------------------------------------------------

    def _apply_l3_ai_color(self, url: str, user_id: str) -> str:
        """L3 AI 调色（ProfileEngine 偏好驱动）"""
        try:
            vector = self.profile_engine.get_preference_vector(user_id)
            # 取 top color 权重
            top_colors = sorted(
                vector.color_weights.items(),
                key=lambda x: x[1],
                reverse=True,
            )[:3] if vector.color_weights else []
            color_hint = ",".join(f"{c}:{w:.2f}" for c, w in top_colors)
        except Exception as e:
            logger.warning("Color vector extraction failed, using default: %s", e)
            color_hint = "default"

        if self.render_fn:
            try:
                return self.render_fn(url, "ai_color", {"color_hint": color_hint})
            except Exception as e:
                logger.warning("L3 AI color render failed for %s: %s", url, e)
                pass
        return f"{url}?ai_color={color_hint}"

    def list_styles(self) -> Dict[str, str]:
        """列出所有可用风格"""
        return {sid: s.name for sid, s in self.BUILTIN_STYLES.items()}

    # ------------------------------------------------------------------
    # v6: 场景级调色
    # ------------------------------------------------------------------

    def resolve_scene_color(
        self, topic: str, scene: str,
    ) -> Optional[Dict[str, Any]]:
        """场景级配色查询：主题→场景→专属色调

        Args:
            topic: 内容主题（美食/科技/旅行）
            scene: 场景描述（烘焙厨房/实验室/海滩日落）

        Returns:
            色调参数 dict 或 None（无匹配场景时 fallback 主题级）
        """
        if topic not in self.scene_color_themes:
            return None

        scenes = self.scene_color_themes[topic]
        for scene_name, params in scenes.items():
            if scene_name in scene or scene in scene_name:
                return dict(params)

        return None

    def list_scenes(self, topic: Optional[str] = None) -> Dict[str, Dict[str, str]]:
        """列出所有场景配色（供 UI 使用）"""
        if topic and topic in self.scene_color_themes:
            return {
                scene: {"desc": p["desc"]}
                for scene, p in self.scene_color_themes[topic].items()
            }
        result: Dict[str, Dict[str, str]] = {}
        for t, scenes in self.scene_color_themes.items():
            for s, p in scenes.items():
                result[f"{t}/{s}"] = {"desc": p["desc"]}
        return result
