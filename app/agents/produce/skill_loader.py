"""SkillLoader — 技能热加载器

职责：
1. 管理 SkillDefinition（可热插拔的工作流规则模块）
2. 按任务类型+内容类型加载对应技能
3. 注入动态 Prompt（技能模板 + 用户上下文合并）
4. 将技能 DAG 展开为可执行步骤列表

配置文件目录：configs/skills/video-sop-v5.yaml 等
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Literal, Optional

logger = logging.getLogger(__name__)


# ============================================================================
# Data Models
# ============================================================================

class RetryBackoff(str, Enum):
    LINEAR = "linear"
    EXPONENTIAL = "exponential"


@dataclass
class RetryPolicy:
    """重试策略"""
    max_retries: int = 3
    backoff: str = "exponential"
    fallback_tool: Optional[str] = None  # 降级方案

    def to_dict(self) -> Dict[str, Any]:
        return {
            "max_retries": self.max_retries,
            "backoff": self.backoff,
            "fallback_tool": self.fallback_tool,
        }


@dataclass
class WorkflowStep:
    """工作流单步——可编程的最小执行单元"""
    step_id: str                    # "image_generation"
    name: str = ""
    depends_on: List[str] = field(default_factory=list)  # 依赖步骤
    tool: str = "llm"              # "llm" / "kling_api" / "tts_api" / "ffmpeg" / "vimax"
    input_schema: Dict[str, Any] = field(default_factory=dict)
    output_schema: Dict[str, Any] = field(default_factory=dict)
    retry_policy: RetryPolicy = field(default_factory=RetryPolicy)
    timeout_sec: int = 300

    def to_dict(self) -> Dict[str, Any]:
        return {
            "step_id": self.step_id,
            "name": self.name,
            "depends_on": self.depends_on,
            "tool": self.tool,
            "input_schema": self.input_schema,
            "output_schema": self.output_schema,
            "retry_policy": self.retry_policy.to_dict(),
            "timeout_sec": self.timeout_sec,
        }


@dataclass
class SkillDefinition:
    """技能定义：可热插拔的工作流规则模块"""
    skill_id: str                   # "video-sop-v5"
    name: str = ""                  # "视频成片SOP"
    description: str = ""
    trigger_conditions: Dict[str, Any] = field(default_factory=dict)
    workflow: List[WorkflowStep] = field(default_factory=list)
    prompt_injections: Dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "skill_id": self.skill_id,
            "name": self.name,
            "description": self.description,
            "trigger_conditions": self.trigger_conditions,
            "workflow": [s.to_dict() for s in self.workflow],
            "prompt_injections": self.prompt_injections,
        }


# ============================================================================
# SkillLoader
# ============================================================================

class SkillLoader:
    """技能热加载器

    职责：
    1. 预加载内置技能定义
    2. 按任务类型+内容类型加载对应技能
    3. 注入动态 Prompt
    4. 展开 DAG 步骤
    """

    def __init__(self, skills: Optional[Dict[str, SkillDefinition]] = None,
                 load_builtins: bool = True):
        self._skills: Dict[str, SkillDefinition] = skills if skills is not None else {}
        if load_builtins and not self._skills:
            self._load_builtin_skills()

    def _load_builtin_skills(self) -> None:
        """预加载内置技能定义"""
        # video-sop-v5: Audio-Driven 六阶段 SOP
        self._skills["video-sop-v5"] = SkillDefinition(
            skill_id="video-sop-v5",
            name="视频成片SOP（Audio-Driven）",
            description="TTS先行→音频驱动分镜→音画同步合成",
            trigger_conditions={"task_type": "video_sop", "content_type": "video"},
            workflow=[
                WorkflowStep(step_id="script_generation", name="脚本生成",
                             tool="llm", depends_on=[]),
                WorkflowStep(step_id="tts_generation", name="TTS配音",
                             tool="tts_api", depends_on=["script_generation"]),
                WorkflowStep(step_id="storyboard_split", name="分镜拆解",
                             tool="llm", depends_on=["script_generation", "tts_generation"]),
                WorkflowStep(step_id="image_generation", name="图片生成",
                             tool="kling_api", depends_on=["storyboard_split"]),
                WorkflowStep(step_id="video_generation", name="视频生成",
                             tool="kling_api", depends_on=["image_generation"]),
                WorkflowStep(step_id="post_composition", name="后期合成",
                             tool="ffmpeg", depends_on=["video_generation", "tts_generation"]),
            ],
            prompt_injections={
                "script_generation": "你是一个专业短视频编剧，请根据选题撰写脚本...",
                "storyboard_split": "按以下公式计算分镜时长：时长=音频对白+节奏缓冲...",
            },
        )

        # image-sop-v51: 图文 IT-1～IT-5（兼容旧 id image-sop）
        image_skill = SkillDefinition(
            skill_id="image-sop-v51",
            name="图文SOP（大纲驱动轮播）",
            description="IT-1策略→IT-2大纲→IT-3风格锚生图→IT-4配文→IT-5后处理+Harness",
            trigger_conditions={"task_type": "video_sop", "content_type": "image_text"},
            workflow=[
                WorkflowStep(step_id="it1_strategy", name="选题解构+页数策略",
                             tool="llm", depends_on=[]),
                WorkflowStep(step_id="it2_outline", name="页级大纲",
                             tool="llm", depends_on=["it1_strategy"]),
                WorkflowStep(step_id="it3_batch_gen", name="风格锚批量生图",
                             tool="kling_api", depends_on=["it2_outline"]),
                WorkflowStep(step_id="it4_copy_pack", name="配文包",
                             tool="llm", depends_on=["it3_batch_gen"]),
                WorkflowStep(step_id="it5_harness", name="后处理+图文Harness",
                             tool="internal", depends_on=["it4_copy_pack"]),
            ],
            prompt_injections={
                "it2_outline": "你是小红书轮播大纲编辑，先封面钩子再要点页再CTA...",
                "it4_copy_pack": "根据页大纲生成 title_variants×3 + caption + tags...",
            },
        )
        self._skills["image-sop-v51"] = image_skill
        self._skills["image-sop"] = image_skill  # 兼容旧 skill_id

        # text-sop-v51: 文案 C-1～C-4（兼容旧 id text-sop）
        text_skill = SkillDefinition(
            skill_id="text-sop-v51",
            name="文案SOP（合规+出口包）",
            description="C-1模板→C-2正文→合规闸→C-3精修→C-4可选卡片化",
            trigger_conditions={"task_type": "video_sop", "content_type": "text"},
            workflow=[
                WorkflowStep(step_id="c1_template", name="选题解构+模板",
                             tool="llm", depends_on=[]),
                WorkflowStep(step_id="c2_body", name="正文生成",
                             tool="llm", depends_on=["c1_template"]),
                WorkflowStep(step_id="c3_export", name="出口精修",
                             tool="llm", depends_on=["c2_body"]),
                WorkflowStep(step_id="c4_cards", name="可选卡片化",
                             tool="internal", depends_on=["c3_export"]),
            ],
            prompt_injections={
                "c2_body": "你是专业平台笔记写手，按结构槽位生成完整笔记...",
                "c3_export": "生成 title_variants×3 与 cover_text×2...",
            },
        )
        self._skills["text-sop-v51"] = text_skill
        self._skills["text-sop"] = text_skill

        # edit-sop: 对话式修改 SOP
        self._skills["edit-sop"] = SkillDefinition(
            skill_id="edit-sop",
            name="编辑SOP",
            description="对话式修改：解析→定位→局部重生成",
            trigger_conditions={"task_type": "edit"},
            workflow=[
                WorkflowStep(step_id="instruction_parse", name="指令解析",
                             tool="llm", depends_on=[]),
                WorkflowStep(step_id="locate_target", name="目标定位",
                             tool="internal", depends_on=["instruction_parse"]),
                WorkflowStep(step_id="regenerate", name="局部重生成",
                             tool="kling_api", depends_on=["locate_target"]),
            ],
            prompt_injections={
                "instruction_parse": "解析视频编辑指令，提取类型、时间、内容...",
            },
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def load_skill(self, task_type: str, content_type: str = "video") -> SkillDefinition:
        """按任务类型+内容类型加载对应技能

        匹配策略：
        1. 按 trigger_conditions 精确匹配
        2. 按 skill_id 拼接匹配
        3. fallback 到 video-sop-v5
        """
        # 1. 按 trigger_conditions 匹配
        for skill in self._skills.values():
            tc = skill.trigger_conditions
            if tc.get("task_type") == task_type:
                # skill 没有指定 content_type → 匹配任何 content_type
                if "content_type" not in tc:
                    return skill
                if tc.get("content_type") == content_type:
                    return skill

        # 2. 按 skill_id 拼接匹配
        skill_id = f"{task_type}-{content_type}"
        if skill_id in self._skills:
            return self._skills[skill_id]

        # 3. fallback 到 default
        skill_id = f"{task_type}-default"
        if skill_id in self._skills:
            return self._skills[skill_id]

        # 4. 最终 fallback 到 video-sop-v5
        if "video-sop-v5" in self._skills:
            return self._skills["video-sop-v5"]

        raise ValueError(f"No skill found for task_type={task_type}, content_type={content_type}")

    def inject_prompts(self, skill: SkillDefinition,
                       user_context: Dict[str, Any]) -> Dict[str, str]:
        """将技能定义的 prompt 片段 + 用户上下文合并为最终注入的 prompt"""
        resolved = {}
        for step_id, template in skill.prompt_injections.items():
            try:
                resolved[step_id] = template.format(**user_context)
            except (KeyError, IndexError):
                # 模板变量缺失 → 保留原文
                resolved[step_id] = template
        return resolved

    def expand_to_steps(self, skill: SkillDefinition) -> List[WorkflowStep]:
        """将技能定义的 DAG 展开为可执行的步骤列表（保留依赖关系）"""
        return list(skill.workflow)

    def register_skill(self, skill: SkillDefinition) -> None:
        """注册自定义技能"""
        self._skills[skill.skill_id] = skill
        logger.info("Registered skill: %s (%s)", skill.skill_id, skill.name)

    def list_skills(self) -> List[str]:
        """列出所有已注册技能"""
        return list(self._skills.keys())

    def get_skill(self, skill_id: str) -> Optional[SkillDefinition]:
        """获取指定技能"""
        return self._skills.get(skill_id)
