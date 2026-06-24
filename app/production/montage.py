"""蒙太奇拆解引擎 — 复杂动作拆小镜头 + 蒙太奇拼接

v6 新增（来源：与光AI「蒙太奇拆解」策略）。

与光 AI 观察：AI 做复杂连续动作极易"抽风"。
解法：把大动作拆成小镜头（特写→中景→全景交替），用蒙太奇拼接绕过 AI 能力瓶颈。

核心函数：
- detect_complex_motion: 检测脚本中是否包含需要拆解的复杂动作
- split_scene_montage: 将单场景拆为 n 个子镜头

设计参考：Design §2.2a.8
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


# ============================================================================
# Data Models
# ============================================================================

@dataclass
class SubShot:
    """蒙太奇子镜头"""
    parent_scene_id: str
    subshot_idx: int                       # 子镜头序号 (0, 1, 2, ...)
    duration_sec: float                    # 子镜头时长
    shot_type: str                         # 镜头类型：closeup_action/medium_reaction/wide_context/closeup_result
    prompt_extension: str = ""             # 追加到生成 prompt 的描述
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "parent_scene_id": self.parent_scene_id,
            "subshot_idx": self.subshot_idx,
            "duration_sec": self.duration_sec,
            "shot_type": self.shot_type,
            "prompt_extension": self.prompt_extension,
        }


# ============================================================================
# Constants
# ============================================================================

COMPLEX_MOTION_KEYWORDS: List[str] = [
    "转身拔剑", "跳起来", "打斗", "舞蹈", "奔跑追逐",
    "打开箱子取出", "组装", "操作仪器", "翻跟头",
    "挥舞", "摔跤", "攀爬", "跳跃", "旋转",
]

# 默认子镜头类型序列（4 个）
DEFAULT_SUBSHOT_TYPES = [
    "closeup_action",    # 动作关键部位特写
    "medium_reaction",   # 反应/结果中景
    "wide_context",      # 全景交代环境
    "closeup_result",    # 回到主体特写（动作完成态）
]

DEFAULT_SUBSHOT_PROMPTS = [
    "(closeup shot, action detail)",
    "(medium shot, reaction)",
    "(wide shot, full scene context)",
    "(closeup shot, final state)",
]


# ============================================================================
# Core Functions
# ============================================================================

def detect_complex_motion(scene_desc: str) -> int:
    """检测脚本场景是否包含需要拆解的复杂连续动作

    返回建议子镜头数：
    - 1 = 不需拆解（无复杂动作关键词）
    - 3-5 = 需要拆解（默认 4：特写→中景→全景→特写）

    可通过传入 n_subshots 覆盖默认值。
    """
    for kw in COMPLEX_MOTION_KEYWORDS:
        if kw in scene_desc:
            return 4  # 默认拆为 4 个子镜头
    return 1


def split_scene_montage(
    scene_id: str,
    duration_sec: float,
    n_subshots: int = 4,
    scene_desc: str = "",
) -> List[SubShot]:
    """单场景蒙太奇拆解：拆为 n 个子镜头

    子镜头规则（4 镜标准序列）：
    - subshot_0: 动作关键部位特写（如"手指叩桌面"）
    - subshot_1: 反应/结果中景
    - subshot_2: 全景交代环境
    - subshot_3: 回到主体特写（动作完成态）

    如果 n_subshots != 4，会自动适配镜头类型序列。
    """
    # 自动检测是否需要拆解
    if n_subshots <= 1 and scene_desc:
        n_subshots = detect_complex_motion(scene_desc)
    if n_subshots <= 1:
        n_subshots = 4  # fallback

    base_dur = duration_sec / n_subshots

    # 适配镜头类型序列
    if n_subshots == 4:
        shot_types = list(DEFAULT_SUBSHOT_TYPES)
        prompts = list(DEFAULT_SUBSHOT_PROMPTS)
    else:
        # 自定义 n 时循环复用类型
        shot_types = [
            DEFAULT_SUBSHOT_TYPES[i % len(DEFAULT_SUBSHOT_TYPES)]
            for i in range(n_subshots)
        ]
        prompts = [
            DEFAULT_SUBSHOT_PROMPTS[i % len(DEFAULT_SUBSHOT_PROMPTS)]
            for i in range(n_subshots)
        ]

    subshots = []
    for i in range(n_subshots):
        # 第一个特写多 0.3s 强调关键动作
        dur = base_dur + (0.3 if i == 0 else 0.0)
        # 最后一个镜头补齐剩余时长（避免浮点累计误差）
        if i == n_subshots - 1:
            used = sum(s.duration_sec for s in subshots)
            dur = duration_sec - used

        subshots.append(SubShot(
            parent_scene_id=scene_id,
            subshot_idx=i,
            duration_sec=round(dur, 2),
            shot_type=shot_types[i],
            prompt_extension=prompts[i],
        ))

    return subshots


def apply_montage_to_scenes(
    scenes: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """批量处理场景列表：检测复杂动作并拆解

    与 Audio-Driven Phase 3 分镜拆分集成点：
    for each scene in script:
        if detect_complex_motion(scene.description) > 1:
            subshots = split_scene_montage(scene.id, scene.duration, ...)
            storyboard.scenes.extend(subshots)
        else:
            storyboard.scenes.append(normal_shot)
    """
    result = []
    for scene in scenes:
        desc = scene.get("description", scene.get("dialogue", ""))
        sid = scene.get("scene_id", scene.get("id", ""))
        dur = scene.get("duration_sec", 5.0)

        if detect_complex_motion(desc) > 1:
            subshots = split_scene_montage(sid, dur, scene_desc=desc)
            result.extend(s.to_dict() for s in subshots)
        else:
            result.append(scene)

    return result