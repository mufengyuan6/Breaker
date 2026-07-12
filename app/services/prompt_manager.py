"""PromptManager — Prompt 模板管理（Design 17/32 + v3 InLLMGuard 集成）

统一封装脚本生成/场景设计等 Prompt，支持变量替换。
v3: 集成 InLLMGuard，render() 自动注入三层硬约束。
"""
from __future__ import annotations

import logging
from string import Template
from typing import Optional

from app.services.output_guard import InLLMGuard       # v3: 硬约束注入

logger = logging.getLogger(__name__)


class PromptManager:
    """Prompt 模板管理（Design 17/32 + v3 InLLMGuard）

    功能:
    1. 注册/获取 Prompt 模板
    2. 渲染模板（变量替换）+ v3 自动三层约束注入
    3. 列出所有可用模板
    """

    # Design 17/32 定义的默认模板
    DEFAULT_TEMPLATES: dict[str, Template] = {
        "script_generation": Template(
            "你是短视频脚本专家。请为以下选题生成一个30秒短视频脚本。\n\n"
            "选题: $title\n"
            "赛道: $niche\n"
            "目标受众: $audience\n\n"
            "要求:\n"
            "1. 开头3秒必须有钩子\n"
            "2. 中间18秒传递核心信息\n"
            "3. 结尾9秒引导互动\n\n"
            "输出JSON: {hook, main_content, cta, total_duration}"
        ),
        "scene_design_remotion": Template(
            "P2: 支持两种SceneGraph的渲染差异\n"
            "- Remotion: React组件 SceneGraph [{\"type\": \"text_card\", ...}]\n"
            "- ViMax: Diffusion调用 SceneGraph [{\"scene_seq\": [\"s1\"], \"prompts\": [\"prompt_1\"]}]\n\n"
            "请生成对应的JSON结构。"
        ),
        "topic_scoring": Template(
            "你是选题评分专家。请对以下选题进行六维评分。\n\n"
            "选题: $keyword\n"
            "赛道: $niche\n"
            "市场: $market\n\n"
            "评分维度:\n"
            "1. H_history: 历史维度分 (0-1)\n"
            "2. R_hot: 热度维度分 (0-1)\n"
            "3. T_match: 话题匹配分 (0-1)\n"
            "4. U_fit: 用户匹配分 (0-1)\n"
            "5. S_search: 搜索量维度 (0-1)\n"
            "6. S_localization: 本地化适配度 (0-1)\n\n"
            "输出JSON: {H_history, R_hot, T_match, U_fit, S_search, S_localization, confidence}"
        ),
        "review_analysis": Template(
            "你是内容复盘专家。请分析以下内容数据并生成复盘报告。\n\n"
            "内容ID: $content_id\n"
            "播放量: $play_count\n"
            "互动率: $engagement_rate\n"
            "完播率: $completion_rate\n"
            "赛道: $niche\n\n"
            "输出JSON: {performance_rating, strengths, weaknesses, suggestions}"
        ),
    }

    def __init__(self, templates: Optional[dict[str, str]] = None,
                 in_guard: Optional[InLLMGuard] = None):      # v3
        self._templates: dict[str, Template] = dict(self.DEFAULT_TEMPLATES)
        if templates:
            for name, text in templates.items():
                self._templates[name] = Template(text)
        # v3: InLLMGuard 自动约束注入
        self._in_guard = in_guard or InLLMGuard()

    def render(self, template_name: str, **kwargs) -> str:
        """渲染 Prompt 模板（v3: 自动注入 InLLMGuard 三层约束）

        Args:
            template_name: 模板名称
            **kwargs: 模板变量

        Returns:
            渲染 + 约束注入后的完整 Prompt 字符串

        Raises:
            ValueError: 模板不存在
            KeyError: 缺少必要变量
        """
        template = self._templates.get(template_name)
        if not template:
            raise ValueError(f"Prompt未知: {template_name}")

        try:
            base_prompt = template.safe_substitute(**kwargs)
        except (KeyError, ValueError) as e:
            logger.error("Prompt render failed: template=%s error=%s", template_name, e)
            raise

        # v3: InLLMGuard 三层硬约束自动注入
        agent_type = self._infer_agent_type(template_name)
        constrained = self._in_guard.inject_constraints(
            base_prompt=base_prompt,
            agent_type=agent_type,
            task_type=template_name,
        )
        return constrained

    def render_raw(self, template_name: str, **kwargs) -> str:
        """渲染模板但跳过 InLLMGuard 约束注入（调试/测试用）"""
        template = self._templates.get(template_name)
        if not template:
            raise ValueError(f"Prompt未知: {template_name}")
        return template.safe_substitute(**kwargs)

    def register(self, name: str, template_text: str) -> None:
        """注册新模板"""
        self._templates[name] = Template(template_text)
        logger.info("Prompt template registered: %s", name)

    def list_templates(self) -> list[str]:
        """列出所有可用模板"""
        return list(self._templates.keys())

    def has_template(self, name: str) -> bool:
        """检查模板是否存在"""
        return name in self._templates

    def _infer_agent_type(self, template_name: str) -> str:
        """根据模板名推断 Agent 类型（用于 InLLMGuard 业务约束选择）

        映射:
            script_generation → produce
            scene_design_*    → produce
            topic_scoring     → topic
            review_analysis   → review
            review_*          → review
            其他              → produce
        """
        if template_name.startswith("topic"):
            return "topic"
        if template_name.startswith("review"):
            return "review"
        return "produce"
