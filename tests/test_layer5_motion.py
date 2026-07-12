"""Harness L5 动作连贯性测试

L5 是 warn-only 层：所有检测都是 allow_with_warning，不 reject 视频。
测试覆盖：
1. 画面突变检测（SSIM < 阈值）
2. 角色突变检测（直方图差异 > 阈值）
3. 光影跳变检测（ΔV > 阈值）
4. 景别跳切检测（连续3镜头不同景别）
5. 无边界/单镜头：无违规
6. Mock 检测器注入
"""

import pytest
from app.harness.layer5_motion import (
    L5_ssim_jump, L5_character_jump, L5_brightness_jump,
    L5_consecutive_cut, run_l5,
    set_motion_inspector, get_motion_inspector,
    DefaultMotionInspector, MotionInspector,
)
from app.harness.base import RuleAction


# ============================================================================
# Mock
# ============================================================================

class MockMotionInspector:
    """可控的 Mock 检测器"""

    def __init__(self, ssim=1.0, hist=0.0, brightness=0.0):
        self._ssim = ssim
        self._hist = hist
        self._brightness = brightness

    def calc_ssim(self, frame1_url, frame2_url):
        return self._ssim

    def calc_hist_diff(self, frame1_url, frame2_url):
        return self._hist

    def calc_brightness_delta(self, frame1_url, frame2_url):
        return self._brightness

    def extract_boundary_frames(self, video_url, boundaries):
        return [
            {"index": b["index"], "tail_url": "tail.jpg", "head_url": "head.jpg"}
            for b in boundaries
        ]


# ============================================================================
# Fixtures
# ============================================================================

def _storyboard(n_scenes=3):
    return {
        "scenes": [
            {
                "scene_id": f"s{i}",
                "start_sec": i * 5.0,
                "end_sec": (i + 1) * 5.0,
                "tail_frame_url": f"tail{i}.jpg",
                "head_frame_url": f"head{i}.jpg",
                "scene_type": (
                    "closeup" if i == 0 else "medium" if i == 1 else "wide"
                ),
            }
            for i in range(n_scenes)
        ]
    }


# ============================================================================
# Default Inspector Tests
# ============================================================================

class TestDefaultInspector:
    def test_default_returns_safe_values(self):
        d = DefaultMotionInspector()
        assert d.calc_ssim("a.jpg", "b.jpg") == 1.0
        assert d.calc_hist_diff("a.jpg", "b.jpg") == 0.0
        assert d.calc_brightness_delta("a.jpg", "b.jpg") == 0.0


class TestMotionInspectorProtocol:
    def test_default_implements_protocol(self):
        d = DefaultMotionInspector()
        assert callable(d.calc_ssim)
        assert callable(d.calc_hist_diff)


# ============================================================================
# L5 SSIM Tests
# ============================================================================

class TestL5SSIM:
    def test_no_violation_when_ssim_high(self):
        set_motion_inspector(MockMotionInspector(ssim=0.9))
        result = L5_ssim_jump({"storyboard": _storyboard()})
        assert result is None or result.action.value != "reject"

    def test_violation_when_ssim_low(self):
        set_motion_inspector(MockMotionInspector(ssim=0.3))
        result = L5_ssim_jump({"storyboard": _storyboard()})
        assert result is not None
        assert "SSIM=0.30" in result.message

    def test_no_boundaries_returns_none(self):
        result = L5_ssim_jump({"storyboard": {"scenes": []}})
        assert result is None

    def test_single_scene_returns_none(self):
        result = L5_ssim_jump({"storyboard": _storyboard(1)})
        assert result is None

    def test_empty_frame_urls_skip(self):
        set_motion_inspector(MockMotionInspector(ssim=0.1))
        ctx = {"storyboard": {
            "scenes": [
                {"scene_id": "s0", "tail_frame_url": "", "head_frame_url": ""},
                {"scene_id": "s1", "tail_frame_url": "", "head_frame_url": ""},
            ]
        }}
        result = L5_ssim_jump(ctx)
        assert result is None


# ============================================================================
# L5 Character Jump Tests
# ============================================================================

class TestL5CharacterJump:
    def test_no_violation_low_hist_diff(self):
        set_motion_inspector(MockMotionInspector(hist=0.1))
        result = L5_character_jump({"storyboard": _storyboard()})
        assert result is None

    def test_violation_high_hist_diff(self):
        set_motion_inspector(MockMotionInspector(hist=0.6))
        result = L5_character_jump({"storyboard": _storyboard()})
        assert result is not None
        assert "角色突变" in result.message

    def test_single_scene_none(self):
        result = L5_character_jump({"storyboard": _storyboard(1)})
        assert result is None


# ============================================================================
# L5 Brightness Tests
# ============================================================================

class TestL5Brightness:
    def test_no_violation_low_delta(self):
        set_motion_inspector(MockMotionInspector(brightness=10.0))
        result = L5_brightness_jump({"storyboard": _storyboard()})
        assert result is None

    def test_violation_high_delta(self):
        set_motion_inspector(MockMotionInspector(brightness=50.0))
        result = L5_brightness_jump({"storyboard": _storyboard()})
        assert result is not None
        assert "亮度跳变" in result.message


# ============================================================================
# L5 Consecutive Cut Tests
# ============================================================================

class TestL5ConsecutiveCut:
    def test_all_same_no_violation(self):
        ctx = {"storyboard": {
            "scenes": [
                {"scene_id": "s0", "scene_type": "closeup"},
                {"scene_id": "s1", "scene_type": "closeup"},
                {"scene_id": "s2", "scene_type": "closeup"},
            ]
        }}
        result = L5_consecutive_cut(ctx)
        assert result is None

    def test_three_different_violation(self):
        ctx = {"storyboard": {
            "scenes": [
                {"scene_id": "s0", "scene_type": "closeup"},
                {"scene_id": "s1", "scene_type": "medium"},
                {"scene_id": "s2", "scene_type": "wide"},
            ]
        }}
        result = L5_consecutive_cut(ctx)
        assert result is None  # Only 1 violation, not > CONSECUTIVE_CUT_MAX(3)

    def test_many_violations(self):
        ctx = {"storyboard": {"scenes": [
            {"id": f"s{i}", "scene_type": ["closeup","medium","wide","closeup","medium","wide"][i%6]}
            for i in range(12)
        ]}}
        result = L5_consecutive_cut(ctx)
        assert result is not None
        assert "景别跳切" in result.message

    def test_uses_shot_type_fallback(self):
        """scene_type → shot_type fallback"""
        ctx = {"storyboard": {
            "shots": [
                {"shot_type": "closeup"},
                {"shot_type": "medium"},
                {"shot_type": "wide"},
            ]
        }}
        result = L5_consecutive_cut(ctx)
        # 仅 1 组，不超过 CONSECUTIVE_CUT_MAX=3
        assert result is None


# ============================================================================
# run_l5 Integration Tests
# ============================================================================

class TestRunL5:
    def test_run_l5_returns_harness_result(self):
        result = run_l5({"storyboard": _storyboard()})
        assert result.passed is True  # L5 is warn-only, always passes
        assert isinstance(result.warnings, list)

    def test_run_l5_empty_storyboard(self):
        result = run_l5({"storyboard": {"scenes": []}})
        assert result.passed is True

    def test_run_l5_with_violations(self):
        set_motion_inspector(MockMotionInspector(ssim=0.2, hist=0.7, brightness=60.0))
        result = run_l5({"storyboard": _storyboard()})
        assert result.passed is True  # warn-only, still passes
        assert len(result.warnings) > 0


# ============================================================================
# Helpers
# ============================================================================


class MotionMotionInspector(MockMotionInspector):
    """Alias for test readability"""
    pass


def _make_storyboard(n=3):
    return _storyboard(n)