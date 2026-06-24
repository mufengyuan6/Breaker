"""ContentTypeRouter 测试 — v5.1"""

import pytest

from app.services.content_type_router import ContentType, ContentTypeRouter


class TestContentType:

    def test_values(self):
        assert ContentType.VIDEO.value == "video"
        assert ContentType.IMAGE_TEXT.value == "image_text"
        assert ContentType.TEXT.value == "text"

    def test_from_string(self):
        assert ContentTypeRouter.from_string("video") == ContentType.VIDEO
        assert ContentTypeRouter.from_string("IMAGE_TEXT") == ContentType.IMAGE_TEXT
        assert ContentTypeRouter.from_string("text") == ContentType.TEXT

    def test_from_unknown_falls_to_video(self):
        # 脏数据保护：非法串仍 VIDEO（产品缺省见 resolve）
        assert ContentTypeRouter.from_string("podcast") == ContentType.VIDEO
        assert ContentTypeRouter.from_string("") == ContentType.VIDEO

    def test_all_types(self):
        types = ContentTypeRouter.all_types()
        assert len(types) == 3
        assert ContentType.VIDEO in types
        assert ContentType.IMAGE_TEXT in types
        assert ContentType.TEXT in types

    def test_resolve_default_image_text(self):
        router = ContentTypeRouter()
        assert router.resolve({}) == ContentType.IMAGE_TEXT
        assert router.resolve({"content_type": None}) == ContentType.IMAGE_TEXT

    def test_resolve_explicit(self):
        router = ContentTypeRouter()
        assert router.resolve({"content_type": "video"}) == ContentType.VIDEO
        assert router.resolve({"content_type": "text"}) == ContentType.TEXT


class TestSOPConfig:

    def test_video_has_4_phases_compat(self):
        router = ContentTypeRouter()
        cfg = router.get_sop_config(ContentType.VIDEO)
        assert cfg["phases"] == [1, 2, 3, 4]
        assert cfg["audio_driven"] is True
        assert cfg["enable_timeline"] is True
        assert cfg["enable_ai_editor"] is False
        assert cfg["entry"] == "_run_audio_driven_sop"
        assert cfg["sop_id"] == "video-sop-v5"

    def test_image_text_has_5_phases(self):
        router = ContentTypeRouter()
        cfg = router.get_sop_config(ContentType.IMAGE_TEXT)
        assert cfg["phases"] == [1, 2, 3, 4, 5]
        assert cfg["enable_ai_color"] is True
        assert cfg["enable_timeline"] is False
        assert cfg["enable_page_outline"] is True
        assert cfg["enable_page_retake"] is True
        assert cfg["enable_style_anchor"] is True
        assert cfg["audio_driven"] is False
        assert cfg["entry"] == "_run_image_text_sop"
        assert cfg["phase_labels"] == ["IT-1", "IT-2", "IT-3", "IT-4", "IT-5"]

    def test_text_has_4_phases(self):
        router = ContentTypeRouter()
        cfg = router.get_sop_config(ContentType.TEXT)
        assert cfg["phases"] == [1, 2, 3, 4]
        assert cfg["enable_ai_editor"] is True
        assert cfg["audio_driven"] is False
        assert cfg["enable_compliance_guard"] is True
        assert cfg["entry"] == "_run_copy_sop"
        assert cfg["phase_labels"] == ["C-1", "C-2", "C-3", "C-4"]


class TestGetPhases:

    def test_video_phases(self):
        router = ContentTypeRouter()
        assert router.get_phases(ContentType.VIDEO) == [1, 2, 3, 4]

    def test_image_text_phases(self):
        router = ContentTypeRouter()
        assert router.get_phases(ContentType.IMAGE_TEXT) == [1, 2, 3, 4, 5]

    def test_text_phases(self):
        router = ContentTypeRouter()
        assert router.get_phases(ContentType.TEXT) == [1, 2, 3, 4]

    def test_get_max_phase(self):
        router = ContentTypeRouter()
        assert router.get_max_phase(ContentType.VIDEO) == 4
        assert router.get_max_phase(ContentType.IMAGE_TEXT) == 5
        assert router.get_max_phase(ContentType.TEXT) == 4

    def test_entry_method(self):
        router = ContentTypeRouter()
        assert router.entry_method(ContentType.VIDEO) == "_run_audio_driven_sop"
        assert router.entry_method(ContentType.IMAGE_TEXT) == "_run_image_text_sop"
        assert router.entry_method(ContentType.TEXT) == "_run_copy_sop"


class TestPhaseInclusion:

    def test_video_all_phases(self):
        router = ContentTypeRouter()
        assert router.is_phase_included(ContentType.VIDEO, 1) is True
        assert router.is_phase_included(ContentType.VIDEO, 4) is True

    def test_text_phases_1_to_4(self):
        router = ContentTypeRouter()
        assert router.is_phase_included(ContentType.TEXT, 1) is True
        assert router.is_phase_included(ContentType.TEXT, 4) is True
        assert router.is_phase_included(ContentType.TEXT, 5) is False

    def test_image_text_includes_5(self):
        router = ContentTypeRouter()
        assert router.is_phase_included(ContentType.IMAGE_TEXT, 5) is True


class TestAudioDriven:

    def test_video_is_audio_driven(self):
        router = ContentTypeRouter()
        assert router.is_audio_driven(ContentType.VIDEO) is True

    def test_text_not_audio_driven(self):
        router = ContentTypeRouter()
        assert router.is_audio_driven(ContentType.TEXT) is False

    def test_image_text_not_audio_driven(self):
        router = ContentTypeRouter()
        assert router.is_audio_driven(ContentType.IMAGE_TEXT) is False


class TestFeatureFlags:

    def test_video_flags(self):
        router = ContentTypeRouter()
        flags = router.get_feature_flags(ContentType.VIDEO)
        assert flags["timeline"] is True
        assert flags["audio_driven"] is True
        assert flags["ai_editor"] is False

    def test_image_text_flags(self):
        router = ContentTypeRouter()
        flags = router.get_feature_flags(ContentType.IMAGE_TEXT)
        assert flags["ai_color"] is True
        assert flags["audio_driven"] is False
        assert flags["page_retake"] is True
        assert flags["style_anchor"] is True
        assert flags["compliance_guard"] is True

    def test_text_flags(self):
        router = ContentTypeRouter()
        flags = router.get_feature_flags(ContentType.TEXT)
        assert flags["ai_editor"] is True
        assert flags["timeline"] is False
        assert flags["card_upgrade"] is True
        assert flags["compliance_guard"] is True


class TestDescribeFlow:

    def test_video_flow(self):
        router = ContentTypeRouter()
        desc = router.describe_flow(ContentType.VIDEO)
        assert "视频生产" in desc
        assert "Audio-Driven" in desc

    def test_image_text_flow(self):
        router = ContentTypeRouter()
        desc = router.describe_flow(ContentType.IMAGE_TEXT)
        assert "图文生产" in desc
        assert "IT-" in desc or "风格锚" in desc

    def test_text_flow(self):
        router = ContentTypeRouter()
        desc = router.describe_flow(ContentType.TEXT)
        assert "文案生产" in desc
        assert "合规" in desc or "AI编辑" in desc


class TestPhaseValidation:

    def test_valid_video_sequence(self):
        router = ContentTypeRouter()
        assert router.validate_phase_sequence(ContentType.VIDEO, [1, 2, 3, 4]) is True

    def test_invalid_video_sequence(self):
        router = ContentTypeRouter()
        assert router.validate_phase_sequence(ContentType.VIDEO, [1, 2]) is False
        assert router.validate_phase_sequence(ContentType.VIDEO, [1, 3]) is False

    def test_valid_text_sequence(self):
        router = ContentTypeRouter()
        assert router.validate_phase_sequence(ContentType.TEXT, [1, 2, 3, 4]) is True
        assert router.validate_phase_sequence(ContentType.TEXT, [1]) is False

    def test_valid_image_text_sequence(self):
        router = ContentTypeRouter()
        assert router.validate_phase_sequence(ContentType.IMAGE_TEXT, [1, 2, 3, 4, 5]) is True
