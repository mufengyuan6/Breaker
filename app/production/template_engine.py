"""模板匹配引擎 — 根据选题自动匹配最佳生产模板

设计决策:
- 从 templates.yaml 加载模板定义
- 按标签匹配 + 兴趣度打分选最佳模板
- 支持 6 种画面模板 + 3 种信息图模板
- render_engine 决定使用 VideoGenerator 还是 Remotion
- 海外市场自动选择海外配置
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

import yaml

logger = logging.getLogger(__name__)


class TemplateType(str, Enum):
    """模板类型"""
    VIDEO = "video"           # 画面型模板
    INFOGRAPH = "infograph"   # 信息图模板


@dataclass
class TemplateDefinition:
    """模板定义"""
    name: str
    enabled: bool = True
    render_engine: str = "video_generator"
    duration_range: dict = field(default_factory=lambda: {"min": 15, "max": 30})
    structure: list[str] = field(default_factory=list)
    hooks: dict = field(default_factory=dict)
    category_tags: list[str] = field(default_factory=list)
    template_type: TemplateType = TemplateType.VIDEO
    # Remotion 专用
    remotion_composition: Optional[str] = None
    remotion_schema: Optional[dict] = None
    # 海外配置
    overseas: dict = field(default_factory=dict)


@dataclass
class TemplateMatch:
    """模板匹配结果"""
    template: TemplateDefinition
    score: float         # 匹配分 0-1
    reason: str          # 匹配原因


class TemplateEngine:
    """模板匹配引擎

    核心方法:
    - match_template: 根据选题匹配最佳模板
    - get_template: 按 name 获取模板
    - select_render_engine: 确定渲染引擎
    - validate_remotion_data: 校验 Remotion 数据
    """

    # 类目→模板映射规则
    CATEGORY_MAPPING: dict[str, list[str]] = {
        "AI工具": ["AI工具教程_标准", "AI工具教程_短", "工具对比_InfoGraph"],
        "科技": ["AI工具教程_标准", "热点解读_标准", "周报速读_InfoGraph"],
        "观点": ["观点分析_标准", "知识卡片_InfoGraph"],
        "数据": ["数据故事_标准", "工具对比_InfoGraph"],
        "热点": ["热点解读_标准", "周报速读_InfoGraph"],
        "知识": ["知识卡片_InfoGraph", "AI工具教程_短"],
        "教程": ["AI工具教程_标准", "AI工具教程_短"],
        "展示": ["AI展示_标准"],
        "对比": ["工具对比_InfoGraph", "AI展示_标准"],
        "infographic": ["工具对比_InfoGraph", "知识卡片_InfoGraph", "周报速读_InfoGraph"],
        "宠物": ["情感宠物短剧_标准"],
        "宠物剧情": ["情感宠物短剧_标准"],
        "宠物情感": ["情感宠物短剧_标准", "情感小故事MV_标准"],
        "宠物日常": ["情感宠物短剧_标准"],
        "情感": ["情感小故事MV_标准"],
        "宠物图文": ["知识卡片_InfoGraph", "情感宠物短剧_标准"],
    }

    def __init__(self, config: Optional[dict] = None):
        """初始化模板引擎

        Args:
            config: templates.yaml 的完整内容
        """
        self._templates: dict[str, TemplateDefinition] = {}
        self._render_engine_mapping: dict[str, list[str]] = {}
        self._overseas_config: dict = {}

        if config:
            self._load_config(config)

    def _load_config(self, config: dict) -> None:
        """加载配置"""
        for tpl_cfg in config.get("templates", []):
            name = tpl_cfg.get("name", "")
            if not name:
                continue

            # 判断模板类型
            render_engine = tpl_cfg.get("render_engine", "video_generator")
            tpl_type = TemplateType.INFOGRAPH if render_engine == "remotion" else TemplateType.VIDEO

            self._templates[name] = TemplateDefinition(
                name=name,
                enabled=tpl_cfg.get("enabled", True),
                render_engine=render_engine,
                duration_range=tpl_cfg.get("duration_range", {"min": 15, "max": 30}),
                structure=tpl_cfg.get("structure", []),
                hooks=tpl_cfg.get("hooks", {}),
                category_tags=tpl_cfg.get("category_tags", []),
                template_type=tpl_type,
                remotion_composition=tpl_cfg.get("remotion_composition"),
                remotion_schema=tpl_cfg.get("remotion_schema"),
                overseas=tpl_cfg.get("overseas", {}),
            )

        self._render_engine_mapping = config.get("render_engine_mapping", {})
        self._overseas_config = config.get("overseas", {})

    def match_template(
        self,
        category: str = "",
        duration: float = 30.0,
        is_overseas: bool = False,
        prefer_type: Optional[TemplateType] = None,
    ) -> TemplateMatch:
        """根据选题匹配最佳模板

        Args:
            category: 选题类目
            duration: 目标时长
            is_overseas: 是否海外市场
            prefer_type: 偏好模板类型

        Returns:
            TemplateMatch 包含最佳模板和匹配分
        """
        candidates = self._get_candidates(category, prefer_type)
        if not candidates:
            # 无匹配时使用默认模板
            default = self._templates.get("AI工具教程_标准")
            if default:
                return TemplateMatch(
                    template=default, score=0.3,
                    reason="无匹配模板，使用默认"
                )
            # 真的没有任何模板
            raise ValueError("No templates available")

        # 打分
        scored = []
        for tpl in candidates:
            score = self._calculate_score(tpl, category, duration, is_overseas)
            scored.append((tpl, score))

        # 排序选最佳
        scored.sort(key=lambda x: x[1], reverse=True)
        best_tpl, best_score = scored[0]

        reason = self._explain_match(best_tpl, category, duration)
        return TemplateMatch(template=best_tpl, score=best_score, reason=reason)

    def get_template(self, name: str) -> Optional[TemplateDefinition]:
        """按名称获取模板"""
        return self._templates.get(name)

    def get_enabled_templates(self) -> list[TemplateDefinition]:
        """获取所有启用的模板"""
        return [t for t in self._templates.values() if t.enabled]

    def get_templates_by_engine(self, engine: str) -> list[TemplateDefinition]:
        """按渲染引擎获取模板"""
        return [
            t for t in self._templates.values()
            if t.enabled and t.render_engine == engine
        ]

    def select_render_engine(self, template_name: str) -> str:
        """确定模板的渲染引擎"""
        tpl = self._templates.get(template_name)
        if tpl:
            return tpl.render_engine
        return "video_generator"  # 默认

    def validate_remotion_data(
        self,
        template_name: str,
        data: dict,
    ) -> tuple[bool, list[str]]:
        """校验 Remotion 数据是否符合模板 schema

        Args:
            template_name: 模板名称
            data: 输入数据

        Returns:
            (是否通过, 错误列表)
        """
        tpl = self._templates.get(template_name)
        if not tpl or not tpl.remotion_schema:
            return False, [f"模板 {template_name} 不是 Remotion 模板"]

        errors = []
        schema = tpl.remotion_schema

        for field_name, field_def in schema.items():
            required = field_def.get("required", False)
            field_type = field_def.get("type", "string")

            # 必填检查
            if required and field_name not in data:
                errors.append(f"缺少必填字段: {field_name}")
                continue

            if field_name not in data:
                continue

            value = data[field_name]

            # 类型检查（精确匹配, 避免 "list[string]" 被误判为字符串）
            if field_type == "string":
                if not isinstance(value, str):
                    errors.append(f"字段 {field_name} 应为字符串")
            elif field_type == "int":
                if not isinstance(value, int) or isinstance(value, bool):
                    errors.append(f"字段 {field_name} 应为整数")
            elif field_type.startswith("list"):
                if not isinstance(value, list):
                    errors.append(f"字段 {field_name} 应为列表")
                else:
                    # 列表元素类型校验
                    item_type = field_type[field_type.index("[") + 1: field_type.rindex("]")]
                    if item_type == "object" and not all(isinstance(x, dict) for x in value):
                        errors.append(f"字段 {field_name} 列表元素应为对象")
                    elif item_type == "string" and not all(isinstance(x, str) for x in value):
                        errors.append(f"字段 {field_name} 列表元素应为字符串")
                    elif item_type == "int" and not all(
                        isinstance(x, int) and not isinstance(x, bool) for x in value
                    ):
                        errors.append(f"字段 {field_name} 列表元素应为整数")
                    # 数量校验
                    min_count = field_def.get("min_count", 0)
                    max_count = field_def.get("max_count", 100)
                    if len(value) < min_count:
                        errors.append(
                            f"字段 {field_name} 至少需要 {min_count} 项"
                        )
                    if len(value) > max_count:
                        errors.append(
                            f"字段 {field_name} 最多 {max_count} 项"
                        )

        return len(errors) == 0, errors

    def get_overseas_duration_range(
        self,
        template_name: str,
    ) -> Optional[dict]:
        """获取模板的海外时长范围"""
        tpl = self._templates.get(template_name)
        if tpl and tpl.overseas:
            return tpl.overseas.get("duration_range")
        return None

    # ─── 内部方法 ──────────────────────────────

    def _get_candidates(
        self,
        category: str,
        prefer_type: Optional[TemplateType] = None,
    ) -> list[TemplateDefinition]:
        """获取候选模板"""
        # 根据类目获取匹配的模板名
        matching_names = set()
        if category:
            for cat_key, names in self.CATEGORY_MAPPING.items():
                if cat_key in category or category in cat_key:
                    matching_names.update(names)

        candidates = []
        for name, tpl in self._templates.items():
            if not tpl.enabled:
                continue
            if prefer_type and tpl.template_type != prefer_type:
                continue
            if matching_names and name not in matching_names:
                continue
            candidates.append(tpl)

        # 如果类目匹配不到任何模板，返回所有启用的
        if not candidates and matching_names:
            candidates = [t for t in self._templates.values() if t.enabled]

        return candidates

    def _calculate_score(
        self,
        tpl: TemplateDefinition,
        category: str,
        duration: float,
        is_overseas: bool,
    ) -> float:
        """计算模板匹配分数"""
        score = 0.5  # 基础分

        # 类目匹配加成
        if category:
            for cat_key, names in self.CATEGORY_MAPPING.items():
                if cat_key in category or category in cat_key:
                    if tpl.name in names:
                        score += 0.3
                        break

        # 时长匹配加成
        dur_range = tpl.overseas.get("duration_range", tpl.duration_range) if is_overseas else tpl.duration_range
        min_dur = dur_range.get("min", 0)
        max_dur = dur_range.get("max", 999)
        if min_dur <= duration <= max_dur:
            score += 0.2

        return min(1.0, score)

    def _explain_match(
        self,
        tpl: TemplateDefinition,
        category: str,
        duration: float,
    ) -> str:
        """生成匹配原因说明"""
        reasons = [f"模板: {tpl.name}"]
        if category:
            for cat_key, names in self.CATEGORY_MAPPING.items():
                if cat_key in category and tpl.name in names:
                    reasons.append(f"类目匹配: {cat_key}")
                    break
        dur_range = tpl.duration_range
        if dur_range.get("min", 0) <= duration <= dur_range.get("max", 999):
            reasons.append("时长匹配")
        return ", ".join(reasons)

    @classmethod
    def from_yaml(cls, path: str) -> "TemplateEngine":
        """从 YAML 文件加载配置"""
        with open(path, "r", encoding="utf-8") as f:
            config = yaml.safe_load(f)
        return cls(config=config)
