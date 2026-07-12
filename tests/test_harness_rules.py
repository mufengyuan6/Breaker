"""Harness 内置规则测试（Design 21.2: L0-L4 五层结构）"""

import pytest
from app.harness.base import BaseHarness, RuleAction
from app.harness.rules import register_builtin_rules, DefaultVideoInspector


@pytest.fixture
def harness():
    h = BaseHarness()
    register_builtin_rules(h)
    return h


# ============== Layer 0: L0_asset — 资产完整性 ==============

class TestL0AssetRules:

    def test_max_duration_pass(self, harness):
        result = harness.run({
            "video": {"duration": 30},
            "config": {"max_duration": 60},
        })
        assert result.passed is True

    def test_max_duration_reject(self, harness):
        result = harness.run({
            "video": {"duration": 120},
            "config": {"max_duration": 60},
        })
        assert result.passed is False
        assert result.rejected_at_layer == "L0_asset"

    def test_aspect_ratio_pass(self, harness):
        result = harness.run({
            "video": {"duration": 30, "aspect_ratio": "9:16"},
            "config": {"max_duration": 60},
        })
        assert result.passed is True

    def test_aspect_ratio_reject(self, harness):
        result = harness.run({
            "video": {"duration": 30, "aspect_ratio": "16:9"},
            "config": {"max_duration": 60},
        })
        assert result.passed is False

    def test_file_size_pass(self, harness):
        result = harness.run({
            "video": {"file_size": 50 * 1024 * 1024},
            "config": {"max_duration": 60},
        })
        assert result.passed is True

    def test_file_size_reject(self, harness):
        result = harness.run({
            "video": {"file_size": 200 * 1024 * 1024},
            "config": {"max_duration": 60},
        })
        assert result.passed is False

    def test_file_exists_with_metadata(self, harness):
        """有 duration 元数据时不应触发文件不存在规则"""
        result = harness.run({
            "video": {"duration": 30, "aspect_ratio": "9:16", "file_size": 1024},
            "config": {"max_duration": 60},
        })
        assert result.passed is True

    def test_file_not_exists_no_metadata(self, harness):
        """无 URL/大小/时长 → 文件不存在"""
        result = harness.run({
            "video": {},
            "config": {"max_duration": 60},
        })
        assert result.passed is False
        assert result.rejected_at_layer == "L0_asset"


# ============== Layer 1: L1_render — 渲染健康 ==============

class TestL1RenderRules:

    def test_black_frames_with_mock_inspector(self, harness):
        """Mock 检测器返回黑帧 → reject"""
        class MockInspector(DefaultVideoInspector):
            capable = True  # Mock 具备真实检测能力
            def detect_black_frames(self, video_url):
                return 5

        result = harness.run({
            "video": {"url": "test.mp4", "duration": 30, "aspect_ratio": "9:16", "file_size": 1024},
            "config": {"max_duration": 60, "max_black_frames": 3},
            "video_inspector": MockInspector(),
        })
        assert result.passed is False
        assert result.rejected_at_layer == "L1_render"

    def test_silent_segments_with_mock_inspector(self, harness):
        """Mock 检测器返回静音段 → reject"""
        class MockInspector(DefaultVideoInspector):
            capable = True  # Mock 具备真实检测能力
            def detect_silent_segments(self, video_url):
                return [{"start": 1.0, "end": 2.0}, {"start": 3.0, "end": 4.0}, {"start": 5.0, "end": 6.0}]

        result = harness.run({
            "video": {"url": "test.mp4", "duration": 30, "aspect_ratio": "9:16", "file_size": 1024},
            "config": {"max_duration": 60, "max_silent_segments": 2},
            "video_inspector": MockInspector(),
        })
        assert result.passed is False
        assert result.rejected_at_layer == "L1_render"

    def test_duration_deviation_reject(self, harness):
        """时长偏差过大 → reject"""
        result = harness.run({
            "video": {"duration": 30, "aspect_ratio": "9:16", "file_size": 1024},
            "config": {"max_duration": 60, "expected_duration": 45, "max_duration_deviation": 5},
        })
        assert result.passed is False
        assert result.rejected_at_layer == "L1_render"

    def test_duration_deviation_pass(self, harness):
        """时长偏差在范围内 → pass"""
        result = harness.run({
            "video": {"duration": 43, "aspect_ratio": "9:16", "file_size": 1024},
            "config": {"max_duration": 60, "expected_duration": 45, "max_duration_deviation": 5},
        })
        assert result.passed is True

    def test_no_url_skips_cv_checks(self, harness):
        """无视频 URL 时跳过 CV/ffmpeg 检测"""
        result = harness.run({
            "video": {"duration": 30, "aspect_ratio": "9:16", "file_size": 1024},
            "config": {"max_duration": 60},
        })
        # L1_render 的 CV 规则全部跳过，应通过
        assert result.passed is True


# ============== Layer 2: L2_subtitle — 字幕质量 ==============

class TestL2SubtitleRules:

    def test_audio_video_sync_low_with_metadata(self, harness):
        """音画同步度低（从元数据读取）→ reject"""
        result = harness.run({
            "video": {
                "duration": 30, "aspect_ratio": "9:16", "file_size": 1024,
                "audio_video_sync_score": 0.7,
            },
            "config": {"max_duration": 60, "min_sync_score": 0.85},
        })
        assert result.passed is False
        assert result.rejected_at_layer == "L2_subtitle"

    def test_clarity_low_with_metadata(self, harness):
        """清晰度低（从元数据读取）→ reject"""
        result = harness.run({
            "video": {
                "duration": 30, "aspect_ratio": "9:16", "file_size": 1024,
                "clarity_score": 0.5,
            },
            "config": {"max_duration": 60, "min_clarity_score": 0.7},
        })
        assert result.passed is False
        assert result.rejected_at_layer == "L2_subtitle"

    def test_subtitle_language_mismatch(self, harness):
        result = harness.run({
            "video": {
                "duration": 30, "aspect_ratio": "9:16", "file_size": 1024,
                "subtitle_language": "zh",
            },
            "market": {"language": "en"},
            "config": {"max_duration": 60},
        })
        assert result.passed is True
        assert any("字幕" in w for w in result.warnings)

    def test_subtitle_language_match(self, harness):
        result = harness.run({
            "video": {
                "duration": 30, "aspect_ratio": "9:16", "file_size": 1024,
                "subtitle_language": "zh",
            },
            "market": {"language": "zh"},
            "config": {"max_duration": 60},
        })
        assert not any("字幕" in w for w in result.warnings)


# ============== Layer 3: L3_ai_taste — 去AI味 ==============

class TestL3AiTasteRules:

    def test_repetitive_phrases_reject(self, harness):
        """首先→然后→最后 → reject"""
        result = harness.run({
            "video": {
                "duration": 30, "aspect_ratio": "9:16", "file_size": 1024,
                "script": "首先我们来看这个问题。然后分析原因。最后给出建议。",
            },
            "config": {"max_duration": 60},
        })
        assert result.passed is False
        assert result.rejected_at_layer == "L3_ai_taste"

    def test_hollow_expression_reject(self, harness):
        """空洞表达 → reject"""
        result = harness.run({
            "video": {
                "duration": 30, "aspect_ratio": "9:16", "file_size": 1024,
                "script": "这是非常重要的一个问题。",
            },
            "config": {"max_duration": 60},
        })
        assert result.passed is False
        assert result.rejected_at_layer == "L3_ai_taste"

    def test_mechanical_rhythm_reject(self, harness):
        """机械化节奏 → reject"""
        short_sents = "短句。短句。短句。短句。短句。短句。"
        result = harness.run({
            "video": {
                "duration": 30, "aspect_ratio": "9:16", "file_size": 1024,
                "script": short_sents,
            },
            "config": {"max_duration": 60},
        })
        assert result.passed is False
        assert result.rejected_at_layer == "L3_ai_taste"

    def test_over_modification_reject(self, harness):
        """过度修饰 → reject"""
        result = harness.run({
            "video": {
                "duration": 30, "aspect_ratio": "9:16", "file_size": 1024,
                "script": "这个极其重要的发现改变了世界。",
            },
            "config": {"max_duration": 60},
        })
        assert result.passed is False
        assert result.rejected_at_layer == "L3_ai_taste"

    def test_formulaic_ending_reject(self, harness):
        """套路结尾 → reject"""
        result = harness.run({
            "video": {
                "duration": 30, "aspect_ratio": "9:16", "file_size": 1024,
                "script": "这就是今天的分享，谢谢观看",
            },
            "config": {"max_duration": 60},
        })
        assert result.passed is False
        assert result.rejected_at_layer == "L3_ai_taste"

    def test_natural_script_passes(self, harness):
        """自然脚本通过 L3"""
        result = harness.run({
            "video": {
                "duration": 30, "aspect_ratio": "9:16", "file_size": 1024,
                "script": "你有没有想过，为什么猫咪总喜欢推东西下桌？",
            },
            "config": {"max_duration": 60},
        })
        # 不应被 L3 拒绝
        assert result.rejected_at_layer != "L3_ai_taste"


# ============== Layer 4: L4_platform — 平台规则 ==============

class TestL4PlatformRules:

    def test_ai_label_warning(self, harness):
        """AI 标签没填 → warning"""
        result = harness.run({
            "video": {
                "duration": 30, "aspect_ratio": "9:16", "file_size": 1024,
                "script": "你有没有想过这个问题？",
                "ai_label_checked": False,
            },
            "config": {"max_duration": 60},
        })
        assert result.passed is True
        assert any("AI" in w for w in result.warnings)

    def test_retention_2s_low(self, harness):
        result = harness.run({
            "video": {
                "duration": 30, "aspect_ratio": "9:16", "file_size": 1024,
                "script": "你有没有想过这个问题？",
                "ai_label_checked": True,
            },
            "analysis": {"retention_2s": 0.3},
            "config": {"max_duration": 60, "retention_2s_threshold": 0.5},
        })
        assert any("留存" in w for w in result.warnings)

    def test_script_with_cta_passes(self, harness):
        result = harness.run({
            "video": {
                "duration": 30, "aspect_ratio": "9:16", "file_size": 1024,
                "script": "万万没想到！\n\n段2\n\n段3\n\n收藏关注哦",
                "ai_label_checked": True,
            },
            "config": {
                "max_duration": 60,
                "min_script_segments": 3,
                "cta_keywords": ["关注", "点赞", "收藏"],
            },
        })
        assert result.passed is True
        assert not any("CTA" in w for w in result.warnings)
        assert not any("钩子" in w for w in result.warnings)
        assert not any("信息密度" in w for w in result.warnings)

    def test_script_without_cta_warns(self, harness):
        result = harness.run({
            "video": {
                "duration": 30, "aspect_ratio": "9:16", "file_size": 1024,
                "script": "万万没想到！\n\n段2\n\n段3",
                "ai_label_checked": True,
            },
            "config": {
                "max_duration": 60,
                "min_script_segments": 3,
                "cta_keywords": ["关注", "点赞", "收藏"],
            },
        })
        assert any("CTA" in w for w in result.warnings)

    def test_script_missing_hook_warns(self, harness):
        result = harness.run({
            "video": {
                "duration": 30, "aspect_ratio": "9:16", "file_size": 1024,
                "script": "段1\n\n段2\n\n段3\n\n收藏关注哦",
                "ai_label_checked": True,
            },
            "config": {
                "max_duration": 60,
                "min_script_segments": 3,
                "cta_keywords": ["关注", "点赞", "收藏"],
            },
        })
        assert any("钩子" in w for w in result.warnings)

    def test_script_info_density_by_duration(self, harness):
        result = harness.run({
            "video": {
                "duration": 60, "aspect_ratio": "9:16", "file_size": 1024,
                "script": "万万没想到！\n\n段2\n\n段3\n\n收藏关注哦",
                "ai_label_checked": True,
            },
            "config": {
                "max_duration": 120,
                "min_script_segments": 3,
                "min_new_info_interval": 10,
                "cta_keywords": ["关注", "点赞", "收藏"],
            },
        })
        assert any("信息密度" in w for w in result.warnings)

    def test_low_resolution_reject(self, harness):
        result = harness.run({
            "video": {
                "duration": 30, "aspect_ratio": "9:16", "file_size": 1024,
                "script": "你有没有想过？",
                "resolution_height": 480,
            },
            "config": {"max_duration": 60},
        })
        assert result.passed is False
        assert result.rejected_at_layer == "L4_platform"

    def test_missing_required_field_reject(self, harness):
        result = harness.run({
            "video": {
                "duration": 30, "aspect_ratio": "9:16", "file_size": 1024,
                "script": "你有没有想过？",
                "resolution_height": 1080,
            },
            "output": {"title": "x"},
            "config": {
                "max_duration": 60,
                "required_fields": ["title", "script", "tags"],
            },
        })
        assert result.passed is False

    def test_all_required_fields_present(self, harness):
        result = harness.run({
            "video": {
                "duration": 30, "aspect_ratio": "9:16", "file_size": 1024,
                "script": "你有没有想过？",
                "resolution_height": 1080,
            },
            "output": {"title": "x", "script": "y", "tags": []},
            "config": {
                "max_duration": 60,
                "required_fields": ["title", "script", "tags"],
            },
        })
        assert result.passed is True

    def test_duration_outside_template_range(self, harness):
        result = harness.run({
            "video": {
                "duration": 90, "aspect_ratio": "9:16", "file_size": 1024,
                "script": "你有没有想过？",
                "resolution_height": 1080,
            },
            "template": {"min_duration": 30, "max_duration": 60},
            "config": {"max_duration": 120},
        })
        assert any("模板" in w for w in result.warnings)


# ============== 海外合规（L4_platform 子规则） ==============

class TestL4OverseasRules:

    def test_dress_code_passes_outside_sa(self, harness):
        result = harness.run({
            "video": {
                "duration": 30, "aspect_ratio": "9:16", "file_size": 1024,
                "script": "你有没有想过？",
                "resolution_height": 1080,
            },
            "market": {"code": "us"},
            "config": {"max_duration": 60},
        })
        assert result.passed is True

    def test_dress_code_reject_sa_no_check(self, harness):
        result = harness.run({
            "video": {
                "duration": 30, "aspect_ratio": "9:16", "file_size": 1024,
                "script": "你有没有想过？",
                "resolution_height": 1080,
            },
            "market": {"code": "sa"},
            "config": {"max_duration": 60},
        })
        assert result.passed is False
        assert result.rejected_at_layer == "L4_platform"

    def test_dress_code_pass_sa_with_compliance(self, harness):
        result = harness.run({
            "video": {
                "duration": 30, "aspect_ratio": "9:16", "file_size": 1024,
                "script": "你有没有想过？",
                "resolution_height": 1080,
            },
            "market": {"code": "sa"},
            "compliance": {"dress_code_pass": lambda: True},
            "config": {"max_duration": 60},
        })
        assert result.passed is True

    def test_religion_sensitive_reject_id_no_check(self, harness):
        result = harness.run({
            "video": {
                "duration": 30, "aspect_ratio": "9:16", "file_size": 1024,
                "script": "你有没有想过？",
                "resolution_height": 1080,
            },
            "market": {"code": "id"},
            "config": {
                "max_duration": 60,
                "religion_sensitive_markets": ["id", "my"],
            },
        })
        assert result.passed is False

    def test_gdpr_reject_de_no_check(self, harness):
        result = harness.run({
            "video": {
                "duration": 30, "aspect_ratio": "9:16", "file_size": 1024,
                "script": "你有没有想过？",
                "resolution_height": 1080,
            },
            "market": {"code": "de"},
            "config": {
                "max_duration": 60,
                "gdpr_markets": ["de", "fr", "uk"],
            },
        })
        assert result.passed is False


# ============== 整合 ==============

class TestIntegration:

    def test_full_pass(self, harness):
        """一个完全合规的视频应该一路通过"""
        result = harness.run({
            "video": {
                "duration": 30,
                "aspect_ratio": "9:16",
                "file_size": 1024,
                "resolution_height": 1080,
                "ai_label_checked": True,
                "subtitle_language": "zh",
                "script": "万万没想到！\n\n段2\n\n段3\n\n关注哦",
            },
            "market": {"code": "cn", "language": "zh"},
            "analysis": {
                "retention_2s": 0.7,
            },
            "output": {"title": "ok", "script": "...", "tags": []},
            "template": {"min_duration": 20, "max_duration": 60},
            "config": {
                "max_duration": 60,
                "required_fields": ["title", "script", "tags"],
                "min_script_segments": 3,
                "cta_keywords": ["关注"],
            },
        })
        assert result.passed is True
        assert len(result.warnings) == 0
