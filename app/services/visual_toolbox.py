"""VisualToolbox — 视觉工具箱（内化自 baoyu-skills）

核心能力：封面图、信息图、结构图、图解生成。
与 TemplateEngine 的 INFOGRAPH 类型互补：
  - InfoGraphDataBuilder 做数据驱动图表（ToolComparison/WeeklyDigest/KnowledgeCard）
  - VisualToolbox 做观点可视化（封面/结构图/概念图解）

支持平台：小红书 / 抖音 / 公众号
输出格式：visual_prompt（供 ImageGen 使用）或 HTML 模板数据（供 Remotion 使用）
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


# ============== 枚举定义 ==============

class VisualType(str, Enum):
    """视觉产出类型"""
    COVER = "cover"                 # 封面图
    INFOGRAPH = "infograph"         # 信息图
    STRUCTURE_DIAGRAM = "structure"  # 结构图
    CONCEPT_MAP = "concept_map"     # 概念图解
    COMPARISON = "comparison"       # 对比图
    FLOWCHART = "flowchart"         # 流程图


class PlatformSize(str, Enum):
    """平台尺寸规格"""
    XHS_3_4 = "xhs_3_4"           # 小红书 3:4 (1080x1440)
    XHS_1_1 = "xhs_1_1"           # 小红书 1:1 (1080x1080)
    DOUYIN_9_16 = "douyin_9_16"   # 抖音 9:16 (1080x1920)
    WECHAT_21_9 = "wechat_21_9"   # 公众号 21:9 (2100x900)
    WECHAT_1_1 = "wechat_1_1"     # 公众号 1:1 (1080x1080)
    GENERIC_16_9 = "generic_16_9"  # 通用 16:9


# ============== 数据结构 ==============

@dataclass
class VisualSpec:
    """视觉产出规格"""
    visual_type: VisualType
    platform_size: PlatformSize = PlatformSize.XHS_3_4
    title: str = ""
    subtitle: str = ""
    key_points: List[str] = field(default_factory=list)
    data_items: List[Dict[str, Any]] = field(default_factory=list)
    style: str = "editorial"       # editorial / swiss / minimal
    accent_color: str = ""         # 主题色
    visual_prompt: str = ""        # 生图 prompt


@dataclass
class VisualResult:
    """视觉产出结果"""
    spec: VisualSpec
    image_url: Optional[str] = None
    image_path: Optional[str] = None
    html_template_data: Optional[Dict[str, Any]] = None
    status: str = "pending"        # pending | generating | ready | failed
    error: Optional[str] = None


# ============== 平台尺寸映射 ==============

PLATFORM_SPECS: Dict[PlatformSize, Dict[str, Any]] = {
    PlatformSize.XHS_3_4: {
        "width": 1080, "height": 1440, "ratio": "3:4",
        "max_title_chars": 20, "max_body_chars": 200,
        "font_title": "Noto Sans SC", "font_body": "Noto Sans SC",
    },
    PlatformSize.XHS_1_1: {
        "width": 1080, "height": 1080, "ratio": "1:1",
        "max_title_chars": 15, "max_body_chars": 100,
    },
    PlatformSize.DOUYIN_9_16: {
        "width": 1080, "height": 1920, "ratio": "9:16",
        "max_title_chars": 25, "max_body_chars": 300,
    },
    PlatformSize.WECHAT_21_9: {
        "width": 2100, "height": 900, "ratio": "21:9",
        "max_title_chars": 30, "max_body_chars": 80,
    },
    PlatformSize.WECHAT_1_1: {
        "width": 1080, "height": 1080, "ratio": "1:1",
        "max_title_chars": 12, "max_body_chars": 50,
    },
    PlatformSize.GENERIC_16_9: {
        "width": 1920, "height": 1080, "ratio": "16:9",
        "max_title_chars": 30, "max_body_chars": 200,
    },
}


# ============== 风格预设 ==============

STYLE_PRESETS: Dict[str, Dict[str, Any]] = {
    "editorial": {
        "name": "电子杂志风",
        "desc": "像 Monocle/Kinfolk 那样克制的版面",
        "fonts": {"display": "Noto Serif SC", "body": "Noto Sans SC"},
        "colors": {
            "bg": "#FAFAF8", "text": "#1A1A1A", "accent": "#2B4C7E",
            "muted": "#8B8680", "highlight": "#C85A3A",
        },
        "suitable_for": ["叙事", "生活方式", "旅行", "阅读", "影视"],
    },
    "swiss": {
        "name": "瑞士国际主义",
        "desc": "网格、单一锚点色、直角发丝线、极致字号对比",
        "fonts": {"display": "Inter", "body": "Inter"},
        "colors": {
            "bg": "#FFFFFF", "text": "#000000", "accent": "#0047AB",
            "muted": "#666666", "highlight": "#0047AB",
        },
        "suitable_for": ["产品测评", "数据", "方法论", "教程", "AI工具"],
    },
    "minimal": {
        "name": "极简风",
        "desc": "大量留白、单色系、信息密度低",
        "fonts": {"display": "Noto Sans SC", "body": "Noto Sans SC"},
        "colors": {
            "bg": "#FFFFFF", "text": "#333333", "accent": "#E85D3A",
            "muted": "#999999", "highlight": "#E85D3A",
        },
        "suitable_for": ["品牌", "产品", "简洁表达"],
    },
}


# ============== 核心引擎 ==============

class VisualToolbox:
    """视觉工具箱

    用法:
        toolbox = VisualToolbox()
        # 1. 生成封面图 prompt
        spec = VisualSpec(visual_type=VisualType.COVER, title="...", platform_size=PlatformSize.XHS_3_4)
        prompt = toolbox.generate_cover_prompt(spec)
        # 2. 生成信息图模板数据
        data = toolbox.build_infograph_data(spec)
        # 3. 生成结构图 prompt
        prompt = toolbox.generate_structure_prompt(spec)
    """

    _prompt_templates: Optional[Dict[str, str]] = None

    @classmethod
    def _load_prompt_templates(cls) -> Dict[str, str]:
        """延迟加载 prompt 模板（从 configs/visual_templates.yaml）"""
        if cls._prompt_templates is not None:
            return cls._prompt_templates
        import yaml
        from pathlib import Path
        config_path = Path(__file__).parent.parent.parent / "configs" / "visual_templates.yaml"
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f)
            cls._prompt_templates = {
                "cover": data.get("cover_prompt", ""),
                "structure": data.get("structure_prompt", ""),
            }
        except Exception as e:
            logger.warning("Failed to load prompt templates, using hardcoded fallbacks: %s", e)
            cls._prompt_templates = {}  # 空字典 → 走回落
        return cls._prompt_templates

    def generate_cover_prompt(self, spec: VisualSpec) -> str:
        """生成封面图 visual prompt

        Args:
            spec: 视觉规格

        Returns:
            str: 可传给 ImageGen 的 prompt
        """
        platform = PLATFORM_SPECS.get(spec.platform_size, PLATFORM_SPECS[PlatformSize.XHS_3_4])
        style = STYLE_PRESETS.get(spec.style, STYLE_PRESETS["editorial"])

        ratio = platform["ratio"]
        width = platform["width"]
        height = platform["height"]

        title = spec.title[:platform["max_title_chars"]]
        subtitle = spec.subtitle[:50] if spec.subtitle else ""

        style_desc = style["desc"]
        accent = spec.accent_color or style["colors"]["accent"]

        # 从配置加载模板（失败时回落硬编码）
        templates = self._load_prompt_templates()
        tpl = templates.get("cover", "")
        if tpl:
            prompt = tpl.format(
                ratio=ratio, width=width, height=height,
                style_desc=style_desc, title=title,
                subtitle_line=f"Subtitle: {subtitle}" if subtitle else "",
                style_name=style["name"], accent=accent,
                display_font=style["fonts"]["display"],
                max_title_chars=platform["max_title_chars"],
                key_points_line=f"Key visual elements: {', '.join(spec.key_points[:3])}" if spec.key_points else "",
            )
        else:
            # 回落硬编码模板（与 visual_templates.yaml 保持同步）
            prompt = f"""Create a {ratio} ({width}x{height}) social media cover image.

Style: {style_desc}
Title text: "{title}"
{"Subtitle: " + subtitle if subtitle else ""}

Design rules:
- {style['name']} visual system
- Accent color: {accent}
- Clean typography with {style['fonts']['display']} for display text
- Maximum {platform['max_title_chars']} characters in title
- No stock photo look, no AI-generated face, no clip art
- High contrast, readable at thumbnail size
- Professional but not corporate

{"Key visual elements: " + ", ".join(spec.key_points[:3]) if spec.key_points else ""}

Output a polished, ship-ready cover image."""

        spec.visual_prompt = prompt.strip()
        return spec.visual_prompt

    def build_infograph_data(self, spec: VisualSpec) -> Dict[str, Any]:
        """构建信息图模板数据（供 Remotion/HTML 渲染使用）

        Args:
            spec: 视觉规格

        Returns:
            Dict: 模板数据
        """
        style = STYLE_PRESETS.get(spec.style, STYLE_PRESETS["editorial"])

        data: Dict[str, Any] = {
            "type": spec.visual_type.value,
            "platform": spec.platform_size.value,
            "title": spec.title,
            "subtitle": spec.subtitle,
            "style": spec.style,
            "colors": style["colors"],
            "fonts": style["fonts"],
            "items": [],
        }

        if spec.visual_type == VisualType.COMPARISON and spec.data_items:
            # 对比图数据
            data["items"] = spec.data_items
            data["layout"] = "side_by_side"

        elif spec.visual_type == VisualType.FLOWCHART and spec.key_points:
            # 流程图数据
            data["items"] = [
                {"step": i + 1, "label": point}
                for i, point in enumerate(spec.key_points)
            ]
            data["layout"] = "vertical_flow"

        elif spec.visual_type == VisualType.STRUCTURE_DIAGRAM and spec.key_points:
            # 结构图数据
            data["items"] = [
                {"layer": i + 1, "label": point}
                for i, point in enumerate(spec.key_points)
            ]
            data["layout"] = "stacked_layers"

        else:
            # 通用信息图
            data["items"] = [
                {"label": point}
                for point in spec.key_points
            ]
            data["layout"] = "grid"

        return data

    def generate_structure_prompt(self, spec: VisualSpec) -> str:
        """生成结构图 visual prompt

        Args:
            spec: 视觉规格

        Returns:
            str: 可传给 ImageGen 的 prompt
        """
        style = STYLE_PRESETS.get(spec.style, STYLE_PRESETS["swiss"])
        points_str = " → ".join(spec.key_points[:5]) if spec.key_points else spec.title
        labels_str = ", ".join(spec.key_points[:5])
        accent = spec.accent_color or style["colors"]["accent"]

        # 从配置加载模板（失败时回落硬编码）
        templates = self._load_prompt_templates()
        tpl = templates.get("structure", "")
        if tpl:
            prompt = tpl.format(
                style_desc=style["desc"], title=spec.title,
                points_str=points_str, accent=accent, labels=labels_str,
            )
        else:
            # 回落硬编码模板（与 visual_templates.yaml 保持同步）
            prompt = f"""Create a clean structure diagram image.

Style: {style['desc']}
Topic: {spec.title}
Structure: {points_str}

Design rules:
- Swiss-style grid layout with hairline rules
- Single accent color: {accent}
- Clear hierarchy with size contrast
- Minimal decoration, no 3D, no gradients
- Labels in Chinese: {labels_str}
- Professional diagram, not a cartoon

Output a clear, readable structure diagram."""

        spec.visual_prompt = prompt.strip()
        return spec.visual_prompt

    def suggest_style_for_content(self, content_type: str, category: str = "") -> str:
        """根据内容类型推荐视觉风格

        Args:
            content_type: 内容类型（video/image_text/text）
            category: 内容分类（旅行/职场/游戏/影视/美食/...）

        Returns:
            str: 推荐风格名
        """
        # 小红书图文 → editorial
        if content_type == "image_text":
            if category in ("旅行", "影视", "阅读", "生活方式"):
                return "editorial"
            if category in ("职场", "游戏", "AI工具", "教程"):
                return "swiss"
            return "editorial"

        # 视频封面 → swiss 或 minimal
        if content_type == "video":
            if category in ("产品测评", "数据", "方法论"):
                return "swiss"
            return "minimal"

        # 文案配图 → minimal
        return "minimal"

    def suggest_platform_size(self, platform: str, visual_type: VisualType) -> PlatformSize:
        """根据平台和类型推荐尺寸

        Args:
            platform: 平台名
            visual_type: 视觉类型

        Returns:
            PlatformSize: 推荐尺寸
        """
        if platform == "xiaohongshu":
            if visual_type == VisualType.COVER:
                return PlatformSize.XHS_3_4
            return PlatformSize.XHS_1_1
        elif platform == "douyin":
            return PlatformSize.DOUYIN_9_16
        elif platform == "wechat":
            if visual_type == VisualType.COVER:
                return PlatformSize.WECHAT_21_9
            return PlatformSize.WECHAT_1_1
        else:
            return PlatformSize.GENERIC_16_9
