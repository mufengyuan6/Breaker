"""Harness Layer 5: 动作连贯性检查（Motion Continuity）

v6 新增（来源：与光AI「首尾针」启发）。
与光在生成侧用首尾针保证连贯，Breaker 在质检侧用 SSIM + 直方图 + 亮度对比兜底。

检测维度：
1. 画面突变（尾帧→首帧 SSIM）
2. 角色突变（颜色直方图 Bhattacharyya 距离）
3. 光影跳变（V 通道均值变化）
4. 景别跳切（连续 3 镜头不同景别）

设计参考：Design §3.2
"""

from __future__ import annotations

import logging
from typing import Optional, Protocol

from app.harness.base import RuleResult, RuleAction, HarnessResult

logger = logging.getLogger(__name__)


# ============================================================================
# Motion Inspector Protocol
# ============================================================================

class MotionInspector(Protocol):
    """动作连贯性检测器协议

    生产环境注入真实 CV/skimage 检测器，测试环境注入 Mock。
    """

    def calc_ssim(self, frame1_url: str, frame2_url: str) -> float:
        """计算两帧间的 SSIM（结构相似性）[0, 1]"""
        ...

    def calc_hist_diff(self, frame1_url: str, frame2_url: str) -> float:
        """颜色直方图 Bhattacharyya 距离 [0, 1]"""
        ...

    def calc_brightness_delta(self, frame1_url: str, frame2_url: str) -> float:
        """V 通道亮度均值差值 (0-255)"""
        ...

    def extract_boundary_frames(
        self, video_url: str, boundaries: list[dict]
    ) -> list[dict]:
        """提取每个 clip 边界的尾帧/首帧，返回含 frame_url 的列表"""
        ...


class DefaultMotionInspector:
    """默认检测器 — 无 CV 依赖，所有检测返回安全值"""

    def calc_ssim(self, frame1_url: str, frame2_url: str) -> float:
        return 1.0  # 无检测能力，默认通过

    def calc_hist_diff(self, frame1_url: str, frame2_url: str) -> float:
        return 0.0  # 无检测能力，默认通过

    def calc_brightness_delta(self, frame1_url: str, frame2_url: str) -> float:
        return 0.0  # 无检测能力，默认通过

    def extract_boundary_frames(
        self, video_url: str, boundaries: list[dict]
    ) -> list[dict]:
        return [
            {"index": b["index"],
             "tail_url": b.get("tail_url", ""),
             "head_url": b.get("head_url", "")}
            for b in boundaries
        ]


# 全局检测器实例
_motion_inspector: MotionInspector = DefaultMotionInspector()


def set_motion_inspector(inspector: MotionInspector) -> None:
    """设置全局动作连贯性检测器"""
    global _motion_inspector
    _motion_inspector = inspector


def get_motion_inspector() -> MotionInspector:
    """获取当前动作连贯性检测器"""
    return _motion_inspector


# ============================================================================
# Constants
# ============================================================================

SSIM_THRESHOLD = 0.6          # 画面突变阈值
HIST_DIFF_THRESHOLD = 0.3     # 角色突变阈值
BRIGHTNESS_DELTA = 30         # 光影跳变阈值（V 通道差值）
CONSECUTIVE_CUT_MAX = 3       # 连续景别跳切上限


# ============================================================================
# Helper
# ============================================================================

def _result(name: str, layer: str, action: str = "allow_with_warning",
            message: str = "") -> RuleResult:
    return RuleResult(
        rule_name=name,
        layer=layer,
        action=RuleAction(action),
        message=message,
    )


# ============================================================================
# L5 Rules
# ============================================================================

def _build_boundary_list(storyboard: dict) -> list[dict]:
    """从 storyboard 提取 clip 边界索引序列"""
    boundaries = []
    scenes = storyboard.get("scenes", storyboard.get("shots", []))
    for i, scene in enumerate(scenes):
        boundaries.append({
            "index": i,
            "scene_id": scene.get("scene_id", scene.get("id", f"s{i}")),
            "start_sec": scene.get("start_sec", 0.0),
            "end_sec": scene.get("end_sec", 5.0),
            "tail_url": scene.get("tail_frame_url", ""),
            "head_url": scene.get("head_frame_url", ""),
        })
    return boundaries


def L5_ssim_jump(ctx: dict) -> Optional[RuleResult]:
    """画面突变检测（尾帧→下一镜头首帧 SSIM）

    SSIM < SSIM_THRESHOLD → 标记画面突变，建议加过渡帧。
    """
    storyboard = ctx.get("storyboard", {})
    boundaries = _build_boundary_list(storyboard)
    if len(boundaries) < 2:
        return None

    inspector = get_motion_inspector()
    violations = []

    for i in range(len(boundaries) - 1):
        tail = boundaries[i]
        head = boundaries[i + 1]
        tail_url = tail.get("tail_url", "")
        head_url = head.get("head_url", "")

        if not tail_url or not head_url:
            continue

        try:
            ssim = inspector.calc_ssim(tail_url, head_url)
        except Exception:
            logger.warning("SSIM calculation failed for clips %d→%d", i, i + 1)
            continue

        if ssim < SSIM_THRESHOLD:
            violations.append(
                f"镜头{i}→{i+1}画面突变 SSIM={ssim:.2f}（阈值{SSIM_THRESHOLD}），建议加过渡帧"
            )

    if violations:
        return _result("画面突变检测", "L5_motion_continuity", "allow_with_warning",
                       "; ".join(violations))
    return None


def L5_character_jump(ctx: dict) -> Optional[RuleResult]:
    """角色突变检测（颜色直方图 Bhattacharyya 距离）

    HIST_DIFF > HIST_DIFF_THRESHOLD → 可能角色突变。
    """
    storyboard = ctx.get("storyboard", {})
    boundaries = _build_boundary_list(storyboard)
    if len(boundaries) < 2:
        return None

    inspector = get_motion_inspector()
    violations = []

    for i in range(len(boundaries) - 1):
        tail = boundaries[i]
        head = boundaries[i + 1]
        tail_url = tail.get("tail_url", "")
        head_url = head.get("head_url", "")

        if not tail_url or not head_url:
            continue

        try:
            hist_diff = inspector.calc_hist_diff(tail_url, head_url)
        except Exception:
            logger.warning("Histogram diff failed for clips %d→%d", i, i + 1)
            continue

        if hist_diff > HIST_DIFF_THRESHOLD:
            violations.append(
                f"镜头{i}→{i+1}颜色直方图差异 {hist_diff:.0%}"
                f"（阈值{HIST_DIFF_THRESHOLD:.0%}），可能角色突变"
            )

    if violations:
        return _result("角色突变检测", "L5_motion_continuity", "allow_with_warning",
                       "; ".join(violations))
    return None


def L5_brightness_jump(ctx: dict) -> Optional[RuleResult]:
    """光影跳变检测（V 通道亮度均值变化）

    abs(ΔV) > BRIGHTNESS_DELTA → 光影跳变，建议加转场。
    """
    storyboard = ctx.get("storyboard", {})
    boundaries = _build_boundary_list(storyboard)
    if len(boundaries) < 2:
        return None

    inspector = get_motion_inspector()
    violations = []

    for i in range(len(boundaries) - 1):
        tail = boundaries[i]
        head = boundaries[i + 1]
        tail_url = tail.get("tail_url", "")
        head_url = head.get("head_url", "")

        if not tail_url or not head_url:
            continue

        try:
            v_delta = inspector.calc_brightness_delta(tail_url, head_url)
        except Exception:
            logger.warning("Brightness delta failed for clips %d→%d", i, i + 1)
            continue

        v_delta_abs = abs(v_delta)
        if v_delta_abs > BRIGHTNESS_DELTA:
            violations.append(
                f"镜头{i}→{i+1}亮度跳变 ΔV={v_delta_abs:.0f}"
                f"（阈值{BRIGHTNESS_DELTA}），建议加转场"
            )

    if violations:
        return _result("光影跳变检测", "L5_motion_continuity", "allow_with_warning",
                       "; ".join(violations))
    return None


def L5_consecutive_cut(ctx: dict) -> Optional[RuleResult]:
    """景别跳切检测（连续三个镜头不同景别）

    从 storyboard 的 scene_type 字段判断，连续 3 镜头不同景别→建议合并或插过渡。
    """
    storyboard = ctx.get("storyboard", {})
    scenes = storyboard.get("scenes", storyboard.get("shots", []))

    if len(scenes) < 3:
        return None

    scene_types = [
        s.get("scene_type", s.get("shot_type", "unknown"))
        for s in scenes
    ]

    violations = []
    for i in range(len(scene_types) - 2):
        t0, t1, t2 = scene_types[i], scene_types[i + 1], scene_types[i + 2]
        if t0 != t1 and t1 != t2 and t0 != t2:
            violations.append(
                f"镜头{i}→{i+1}→{i+2}连续三个不同景别"
                f"（{t0}→{t1}→{t2}），建议合并或插入过渡"
            )

    if len(violations) > CONSECUTIVE_CUT_MAX:
        return _result("景别跳切检测", "L5_motion_continuity", "allow_with_warning",
                       f"检测到 {len(violations)} 处连续景别跳切（上限{CONSECUTIVE_CUT_MAX}）")
    return None


# ============================================================================
# L5 规则集
# ============================================================================

L5_RULES = [
    L5_ssim_jump,
    L5_character_jump,
    L5_brightness_jump,
    L5_consecutive_cut,
]


def run_l5(ctx: dict) -> HarnessResult:
    """运行全部 L5 规则

    L5 是 warn-only 层：所有违规都是 allow_with_warning，不 reject 视频。
    目的是给出改进建议给 Director Agent 或用户，而非阻断发布。
    """
    results = []
    for rule_fn in L5_RULES:
        try:
            r = rule_fn(ctx)
        except Exception:
            logger.exception("L5 rule %s crashed", rule_fn.__name__)
            r = _result(rule_fn.__name__, "L5_motion_continuity",
                       "REGENERATE",
                       f"规则 {rule_fn.__name__} 执行异常")
        if r is not None:
            results.append(r)

    warnings = []
    for r in results:
        if r.message:
            warnings.append(f"[{r.rule_name}] {r.message}")

    return HarnessResult(
        passed=True,  # L5 不 reject
        actions=[r.action for r in results],
        rule_results=results,
        rejected_at_layer=None,
        warnings=warnings,
    )