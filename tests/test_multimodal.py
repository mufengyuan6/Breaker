"""MultimodalModelRouter + ImageProcessor + CostTracker 单元测试"""

import pytest
from app.agents.produce.model_router import (
    MultimodalModelRouter, ModalityType, ModelTier, ModelEntry, RouteDecision,
)
from app.agents.produce.image_processor import (
    ImageProcessor, ImageInput, ImageOutput, FilterParams,
)
from app.agents.produce.cost_tracker import MultimodalCostTracker, CostSummary


# ============== MultimodalModelRouter ==============

class TestMultimodalModelRouter:
    def test_default_models_loaded(self):
        router = MultimodalModelRouter()
        models = router.list_models()
        assert len(models) >= 9  # 3 modalities × 3 tiers

    def test_route_video_l1(self):
        router = MultimodalModelRouter()
        decision = router.route(ModalityType.VIDEO, trust_level="L1")
        assert decision.modality == ModalityType.VIDEO
        assert decision.tier == ModelTier.ECONOMY
        assert decision.model_id != ""

    def test_route_video_l2(self):
        router = MultimodalModelRouter()
        decision = router.route(ModalityType.VIDEO, trust_level="L2")
        assert decision.tier == ModelTier.STANDARD

    def test_route_video_l3(self):
        router = MultimodalModelRouter()
        decision = router.route(ModalityType.VIDEO, trust_level="L3")
        assert decision.tier == ModelTier.PREMIUM

    def test_route_image(self):
        router = MultimodalModelRouter()
        decision = router.route(ModalityType.IMAGE, trust_level="L2")
        assert decision.modality == ModalityType.IMAGE
        assert decision.model_id != ""

    def test_route_tts(self):
        router = MultimodalModelRouter()
        decision = router.route(ModalityType.TTS, trust_level="L1")
        assert decision.modality == ModalityType.TTS

    def test_route_prefer_tier(self):
        router = MultimodalModelRouter()
        decision = router.route(ModalityType.VIDEO, trust_level="L1",
                                prefer_tier=ModelTier.PREMIUM)
        assert decision.tier == ModelTier.PREMIUM

    def test_route_degradation(self):
        router = MultimodalModelRouter()
        # 禁用所有 premium 视频
        for m in router.list_models(ModalityType.VIDEO):
            if m.tier == ModelTier.PREMIUM:
                router.disable_model(m.model_id)
        decision = router.route(ModalityType.VIDEO, trust_level="L3")
        # 应降级到 standard
        assert decision.tier in (ModelTier.STANDARD, ModelTier.ECONOMY)

    def test_route_estimated_cost(self):
        router = MultimodalModelRouter()
        decision = router.route(ModalityType.VIDEO, trust_level="L3")
        assert decision.estimated_cost > 0

    def test_register_model(self):
        router = MultimodalModelRouter(models=[])
        custom = ModelEntry(
            model_id="custom-v1", modality=ModalityType.VIDEO,
            tier=ModelTier.PREMIUM, provider="custom",
            cost_per_call=0.01, latency_p50_ms=1000,
        )
        router.register_model(custom)
        models = router.list_models(ModalityType.VIDEO)
        assert any(m.model_id == "custom-v1" for m in models)

    def test_model_entry_to_dict(self):
        entry = ModelEntry(model_id="test", modality=ModalityType.IMAGE,
                           tier=ModelTier.PREMIUM)
        d = entry.to_dict()
        assert d["model_id"] == "test"
        assert d["modality"] == "image"

    def test_route_decision_to_dict(self):
        decision = RouteDecision(model_id="m1", modality=ModalityType.VIDEO,
                                 tier=ModelTier.PREMIUM, reason="test")
        d = decision.to_dict()
        assert d["model_id"] == "m1"


# ============== ImageProcessor ==============

class TestImageProcessor:
    def test_process_no_layers(self):
        processor = ImageProcessor()
        img = ImageInput(url="https://example.com/img.jpg")
        result = processor.process(img, skip_layers=[1, 2, 3])
        assert len(result.processing_applied) == 0
        assert result.url == img.url

    def test_process_l1_filter(self):
        processor = ImageProcessor()
        img = ImageInput(url="https://example.com/img.jpg")
        params = FilterParams(brightness=0.2, contrast=-0.1)
        result = processor.process(img, filter_params=params)
        assert "L1_filter" in result.processing_applied
        assert "filter=" in result.url

    def test_process_l2_style(self):
        processor = ImageProcessor()
        img = ImageInput(url="https://example.com/img.jpg")
        result = processor.process(img, style="cinematic")
        assert any("L2_style:cinematic" in p for p in result.processing_applied)

    def test_process_l2_unknown_style(self):
        processor = ImageProcessor()
        img = ImageInput(url="https://example.com/img.jpg")
        result = processor.process(img, style="nonexistent")
        # 未知风格 → 跳过 L2
        assert not any("L2_style" in p for p in result.processing_applied)

    def test_process_l3_ai_color(self):
        # Mock ProfileEngine
        class MockProfile:
            def get_preference_vector(self, user_id):
                from app.services.profile_engine import PreferenceVector
                v = PreferenceVector()
                v.color_weights = {"warm": 0.8, "cool": 0.3}
                return v

        processor = ImageProcessor(profile_engine=MockProfile())
        img = ImageInput(url="https://example.com/img.jpg")
        result = processor.process(img, user_id="u1")
        assert "L3_ai_color" in result.processing_applied

    def test_process_all_layers(self):
        class MockProfile:
            def get_preference_vector(self, user_id):
                from app.services.profile_engine import PreferenceVector
                return PreferenceVector()

        processor = ImageProcessor(profile_engine=MockProfile())
        img = ImageInput(url="https://example.com/img.jpg")
        params = FilterParams(brightness=0.1)
        result = processor.process(img, filter_params=params,
                                   style="vivid", user_id="u1")
        assert len(result.processing_applied) == 3

    def test_list_styles(self):
        processor = ImageProcessor()
        styles = processor.list_styles()
        assert "cinematic" in styles
        assert "vintage" in styles
        assert "vivid" in styles

    def test_image_input_output(self):
        img = ImageInput(url="test.jpg", width=1280, height=720)
        assert img.width == 1280
        out = ImageOutput(url="out.jpg", width=1280, height=720)
        assert out.url == "out.jpg"

    def test_filter_params_to_dict(self):
        params = FilterParams(brightness=0.5, contrast=-0.2, saturation=0.3)
        d = params.to_dict()
        assert d["brightness"] == 0.5
        assert d["contrast"] == -0.2


# ============== MultimodalCostTracker ==============

class TestMultimodalCostTracker:
    def test_record_and_summary(self):
        tracker = MultimodalCostTracker()
        tracker.record("kling-pro-v1", "video", 0.15, topic_id="t1")
        tracker.record("kling-image-std", "image", 0.02, topic_id="t1")
        tracker.record("xfyun-tts-std", "tts", 0.005, topic_id="t1")

        summary = tracker.get_summary()
        assert summary.total_usd == pytest.approx(0.175)
        assert summary.call_count == 3
        assert "video" in summary.by_modality
        assert "image" in summary.by_modality
        assert "tts" in summary.by_modality

    def test_summary_by_topic(self):
        tracker = MultimodalCostTracker()
        tracker.record("kling-pro-v1", "video", 0.15, topic_id="t1")
        tracker.record("kling-pro-v1", "video", 0.10, topic_id="t2")

        summary = tracker.get_summary(topic_id="t1")
        assert summary.total_usd == pytest.approx(0.15)
        assert summary.call_count == 1

    def test_summary_by_user(self):
        tracker = MultimodalCostTracker()
        tracker.record("kling-pro-v1", "video", 0.15, user_id="u1")
        tracker.record("kling-pro-v1", "video", 0.10, user_id="u2")

        summary = tracker.get_summary(user_id="u1")
        assert summary.total_usd == pytest.approx(0.15)

    def test_within_budget(self):
        tracker = MultimodalCostTracker(budget_limit_usd=1.0)
        tracker.record("kling-pro-v1", "video", 0.15)
        assert tracker.is_within_budget()

    def test_exceeds_budget(self):
        tracker = MultimodalCostTracker(budget_limit_usd=0.01)
        tracker.record("kling-pro-v1", "video", 0.15)
        assert not tracker.is_within_budget()

    def test_reset(self):
        tracker = MultimodalCostTracker()
        tracker.record("kling-pro-v1", "video", 0.15)
        tracker.reset()
        summary = tracker.get_summary()
        assert summary.call_count == 0
        assert summary.total_usd == 0.0

    def test_cost_record_to_dict(self):
        from app.agents.produce.cost_tracker import CostRecord
        record = CostRecord(model_id="m1", modality="video", cost_usd=0.15)
        d = record.to_dict()
        assert d["model_id"] == "m1"
        assert d["cost_usd"] == 0.15
