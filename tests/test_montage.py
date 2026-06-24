"""蒙太奇拆解引擎测试

Tests:
- detect_complex_motion 检测复杂动作
- split_scene_montage 拆为 4 个子镜头（标准）
- apply_montage_to_scenes 批量处理
- SubShot 数据结构
"""

from app.production.montage import (
    detect_complex_motion, split_scene_montage,
    apply_montage_to_scenes, SubShot,
    COMPLEX_MOTION_KEYWORDS,
)


class TestDetectComplexMotion:
    def test_no_motion_returns_1(self):
        assert detect_complex_motion("主角坐在桌前看书") == 1

    def test_complex_motion_returns_4(self):
        for kw in ["转身拔剑", "打斗", "跳跃", "旋转"]:
            assert detect_complex_motion(kw) == 4, f"failed for {kw}"

    def test_partial_match_returns_4(self):
        assert detect_complex_motion("主角突然转身拔剑刺向敌人") == 4


class TestSplitSceneMontage:
    def test_standard_4_subshots(self):
        result = split_scene_montage("s1", duration_sec=10.0)
        assert len(result) == 4

    def test_subshot_types_sequence(self):
        result = split_scene_montage("s1", 10.0)
        assert result[0].shot_type == "closeup_action"
        assert result[1].shot_type == "medium_reaction"
        assert result[2].shot_type == "wide_context"
        assert result[3].shot_type == "closeup_result"

    def test_first_shot_extra_duration(self):
        """第一个特写多 0.3s"""
        result = split_scene_montage("s1", 10.0)
        base = 10.0 / 4  # 2.5
        assert result[0].duration_sec == round(base + 0.3, 2)

    def test_last_shot_fills_remainder(self):
        result = split_scene_montage("s1", 10.0)
        total = sum(s.duration_sec for s in result)
        assert abs(total - 10.0) < 0.02, f"total={total}"

    def test_auto_detect(self):
        result = split_scene_montage("s1", 10.0,
                                     scene_desc="打斗场面")
        assert len(result) == 4  # detected → 4

    def test_custom_n_subshots(self):
        result = split_scene_montage("s1", 12.0, n_subshots=3)
        assert len(result) == 3
        total = sum(s.duration_sec for s in result)
        assert abs(total - 12.0) < 0.02

    def test_prompt_extensions(self):
        result = split_scene_montage("s1", 8.0)
        assert "action detail" in result[0].prompt_extension
        assert "reaction" in result[1].prompt_extension


class TestSubShot:
    def test_dataclass(self):
        sub = SubShot(
            parent_scene_id="s1", subshot_idx=0,
            duration_sec=3.0, shot_type="closeup_action",
        )
        assert sub.parent_scene_id == "s1"
        assert sub.duration_sec == 3.0

    def test_to_dict(self):
        s = SubShot(parent_scene_id="s1", subshot_idx=0,
                    duration_sec=3.0, shot_type="closeup",
                    prompt_extension="(closeup)")
        d = s.to_dict()
        assert d["parent_scene_id"] == "s1"
        assert d["subshot_idx"] == 0


class TestApplyMontageToScenes:
    def test_simple_scene_passes_through(self):
        scenes = [{"id": "s0", "description": "简单叙述", "duration_sec": 5.0}]
        result = apply_montage_to_scenes(scenes)
        assert len(result) == 1
        assert result[0]["id"] == "s0"

    def test_complex_scene_splits(self):
        scenes = [{"id": "s0", "description": "一场舞蹈表演",
                    "duration_sec": 10.0}]
        result = apply_montage_to_scenes(scenes)
        assert len(result) == 4  # split into 4

    def test_mixed(self):
        scenes = [
            {"id": "s0", "description": "普通场景", "duration_sec": 3.0},
            {"id": "s1", "description": "打斗", "duration_sec": 8.0},
            {"id": "s2", "description": "结束", "duration_sec": 2.0},
        ]
        result = apply_montage_to_scenes(scenes)
        # s0(1) + s1(4) + s2(1) = 6
        assert len(result) == 6


class TestKeywords:
    def test_all_keywords_detected(self):
        for kw in COMPLEX_MOTION_KEYWORDS:
            assert detect_complex_motion(kw) == 4, \
                f"Keyword '{kw}' should trigger detection"