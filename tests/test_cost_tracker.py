"""CostTracker 测试 —— v6.1 费用追踪三级下钻"""
from __future__ import annotations

import pytest

from app.services.cost_tracker import (
    APICall,
    CostBreakdown,
    CostCategory,
    CostTracker,
    PhaseCost,
    PhaseName,
    create_call_record,
    estimate_llm_cost,
    estimate_video_cost,
)


# ============================================================================
# Test APICall
# ============================================================================

class TestAPICall:
    def test_basic_creation(self):
        call = APICall(
            call_id="call_001",
            timestamp="2024-01-01T12:00:00",
            category=CostCategory.LLM,
            provider="xfyun",
            model="astron-code",
            cost_cny=0.05,
        )
        assert call.call_id == "call_001"
        assert call.category == CostCategory.LLM
        assert call.cost_cny == 0.05

    def test_to_dict(self):
        call = APICall(
            call_id="call_001",
            timestamp="2024-01-01T12:00:00",
            category=CostCategory.TTS,
            provider="edge",
            model="default",
            input_tokens=100,
            output_tokens=50,
            cost_cny=0.01,
            duration_ms=500.0,
        )
        d = call.to_dict()
        assert d["call_id"] == "call_001"
        assert d["category"] == "tts"
        assert d["cost_cny"] == 0.01


# ============================================================================
# Test PhaseCost
# ============================================================================

class TestPhaseCost:
    def test_add_call(self):
        phase = PhaseCost(phase=PhaseName.PHASE_1_SCRIPT, phase_name="脚本生成")
        call = APICall(
            call_id="call_001",
            timestamp="2024-01-01T12:00:00",
            category=CostCategory.LLM,
            provider="xfyun",
            model="astron-code",
            cost_cny=0.05,
        )
        phase.add_call(call)

        assert phase.total_cost == 0.05
        assert phase.call_count == 1
        assert len(phase.api_calls) == 1

    def test_add_multiple_calls(self):
        phase = PhaseCost(phase=PhaseName.PHASE_2_TTS, phase_name="配音生成")
        phase.add_call(APICall(
            call_id="c1", timestamp="2024-01-01T12:00:00",
            category=CostCategory.TTS, provider="edge", model="default",
            cost_cny=0.01,
        ))
        phase.add_call(APICall(
            call_id="c2", timestamp="2024-01-01T12:01:00",
            category=CostCategory.TTS, provider="edge", model="default",
            cost_cny=0.02,
        ))

        assert phase.total_cost == 0.03
        assert phase.call_count == 2

    def test_get_cost_by_category(self):
        phase = PhaseCost(phase=PhaseName.PHASE_1_SCRIPT, phase_name="脚本生成")
        phase.add_call(APICall(
            call_id="c1", timestamp="2024-01-01T12:00:00",
            category=CostCategory.LLM, provider="xfyun", model="astron-code",
            cost_cny=0.05,
        ))
        phase.add_call(APICall(
            call_id="c2", timestamp="2024-01-01T12:01:00",
            category=CostCategory.TRANSLATION, provider="xfyun", model="default",
            cost_cny=0.02,
        ))

        by_cat = phase.get_cost_by_category()
        assert by_cat["llm"] == 0.05
        assert by_cat["translation"] == 0.02


# ============================================================================
# Test CostBreakdown (三级下钻)
# ============================================================================

class TestCostBreakdown:
    def test_creation(self):
        breakdown = CostBreakdown(
            production_id="prod_001",
            topic_id="topic_001",
        )
        assert breakdown.production_id == "prod_001"
        assert breakdown.total_cost == 0.0

    def test_add_call_and_drill_down(self):
        """测试三级下钻：总览 → Phase 详情 → 单次调用"""
        breakdown = CostBreakdown(production_id="prod_001", topic_id="topic_001")

        # 添加调用
        call1 = APICall(
            call_id="call_001", timestamp="2024-01-01T12:00:00",
            category=CostCategory.LLM, provider="xfyun", model="astron-code",
            cost_cny=0.05, input_tokens=1000, output_tokens=500,
        )
        breakdown.add_call(PhaseName.PHASE_1_SCRIPT, call1)

        # 一级总览
        summary = breakdown.get_summary()
        assert summary["total_cost"] == 0.05
        assert summary["total_calls"] == 1
        assert summary["cost_by_phase"]["phase_1_script"] == 0.05

        # 二级 Phase 详情
        phase_detail = breakdown.get_phase_detail(PhaseName.PHASE_1_SCRIPT)
        assert phase_detail is not None
        assert phase_detail["total_cost"] == 0.05
        assert phase_detail["call_count"] == 1
        assert phase_detail["cost_by_category"]["llm"] == 0.05

        # 三级单次调用详情
        call_detail = breakdown.get_api_call_detail(PhaseName.PHASE_1_SCRIPT, "call_001")
        assert call_detail is not None
        assert call_detail.call_id == "call_001"
        assert call_detail.input_tokens == 1000

    def test_multiple_phases(self):
        breakdown = CostBreakdown(production_id="prod_002", topic_id="topic_002")

        # Phase 1
        breakdown.add_call(PhaseName.PHASE_1_SCRIPT, APICall(
            call_id="c1", timestamp="2024-01-01T12:00:00",
            category=CostCategory.LLM, provider="xfyun", model="astron-code",
            cost_cny=0.05,
        ))
        # Phase 2
        breakdown.add_call(PhaseName.PHASE_2_TTS, APICall(
            call_id="c2", timestamp="2024-01-01T12:01:00",
            category=CostCategory.TTS, provider="edge", model="default",
            cost_cny=0.01,
        ))

        assert abs(breakdown.total_cost - 0.06) < 0.0001
        assert len(breakdown.phase_costs) == 2

        summary = breakdown.get_summary()
        assert abs(summary["cost_by_phase"]["phase_1_script"] - 0.05) < 0.0001
        assert abs(summary["cost_by_phase"]["phase_2_tts"] - 0.01) < 0.0001

    def test_get_cost_by_category(self):
        breakdown = CostBreakdown(production_id="prod_003", topic_id="topic_003")
        breakdown.add_call(PhaseName.PHASE_1_SCRIPT, APICall(
            call_id="c1", timestamp="2024-01-01T12:00:00",
            category=CostCategory.LLM, provider="xfyun", model="astron-code",
            cost_cny=0.05,
        ))
        breakdown.add_call(PhaseName.PHASE_4_VISUALS, APICall(
            call_id="c2", timestamp="2024-01-01T12:01:00",
            category=CostCategory.IMAGE_GENERATION, provider="doubao", model="pro",
            cost_cny=0.5,
        ))
        breakdown.add_call(PhaseName.PHASE_4_VISUALS, APICall(
            call_id="c3", timestamp="2024-01-01T12:02:00",
            category=CostCategory.IMAGE_GENERATION, provider="doubao", model="pro",
            cost_cny=0.5,
        ))

        by_cat = breakdown.get_cost_by_category()
        assert by_cat["llm"] == 0.05
        assert by_cat["image"] == 1.0

    def test_get_most_expensive_phase(self):
        breakdown = CostBreakdown(production_id="prod_004", topic_id="topic_004")
        breakdown.add_call(PhaseName.PHASE_1_SCRIPT, APICall(
            call_id="c1", timestamp="2024-01-01T12:00:00",
            category=CostCategory.LLM, provider="xfyun", model="astron-code",
            cost_cny=0.05,
        ))
        breakdown.add_call(PhaseName.PHASE_4_VISUALS, APICall(
            call_id="c2", timestamp="2024-01-01T12:01:00",
            category=CostCategory.VIDEO_GENERATION, provider="doubao", model="pro",
            cost_cny=5.0,
        ))

        most_expensive = breakdown.get_most_expensive_phase()
        assert most_expensive == PhaseName.PHASE_4_VISUALS

    def test_get_failed_calls(self):
        breakdown = CostBreakdown(production_id="prod_005", topic_id="topic_005")
        breakdown.add_call(PhaseName.PHASE_1_SCRIPT, APICall(
            call_id="c1", timestamp="2024-01-01T12:00:00",
            category=CostCategory.LLM, provider="xfyun", model="astron-code",
            cost_cny=0.05, status="success",
        ))
        breakdown.add_call(PhaseName.PHASE_1_SCRIPT, APICall(
            call_id="c2", timestamp="2024-01-01T12:01:00",
            category=CostCategory.LLM, provider="xfyun", model="astron-code",
            cost_cny=0.0, status="failed",
        ))

        failed = breakdown.get_failed_calls()
        assert len(failed) == 1
        assert failed[0].call_id == "c2"


# ============================================================================
# Test CostTracker
# ============================================================================

class TestCostTracker:
    def setup_method(self):
        """每个测试前清理"""
        CostTracker().clear()

    def test_singleton(self):
        t1 = CostTracker()
        t2 = CostTracker()
        assert t1 is t2

    def test_start_and_end_production(self):
        tracker = CostTracker()
        breakdown = tracker.start_production("prod_001", "topic_001")

        assert breakdown.production_id == "prod_001"
        assert breakdown.topic_id == "topic_001"
        assert breakdown.start_time is not None

        tracker.record_call("prod_001", PhaseName.PHASE_1_SCRIPT, APICall(
            call_id="c1", timestamp="2024-01-01T12:00:00",
            category=CostCategory.LLM, provider="xfyun", model="astron-code",
            cost_cny=0.05,
        ))

        final = tracker.end_production("prod_001")
        assert final is not None
        assert final.end_time is not None
        assert final.total_cost == 0.05

    def test_get_breakdown(self):
        tracker = CostTracker()
        tracker.start_production("prod_001", "topic_001")

        retrieved = tracker.get_breakdown("prod_001")
        assert retrieved is not None
        assert retrieved.production_id == "prod_001"

        not_found = tracker.get_breakdown("nonexistent")
        assert not_found is None

    def test_multiple_productions(self):
        tracker = CostTracker()
        tracker.start_production("prod_001", "topic_001")
        tracker.start_production("prod_002", "topic_002")

        all_breakdowns = tracker.get_all_breakdowns()
        assert len(all_breakdowns) == 2
        assert "prod_001" in all_breakdowns
        assert "prod_002" in all_breakdowns


# ============================================================================
# Test Utility Functions
# ============================================================================

class TestEstimateFunctions:
    def test_estimate_llm_cost_gpt4(self):
        cost = estimate_llm_cost(1000, 500, "gpt-4")
        assert cost > 0

    def test_estimate_llm_cost_xfyun(self):
        cost = estimate_llm_cost(1000, 500, "xfyun")
        assert cost > 0
        # 讯飞应该比 GPT-4 便宜
        assert cost < estimate_llm_cost(1000, 500, "gpt-4")

    def test_estimate_video_cost(self):
        cost = estimate_video_cost(30, "1080p", "doubao")
        assert cost == 15.0  # 30秒 * 0.5元/秒

    def test_estimate_video_cost_vimax(self):
        cost = estimate_video_cost(30, "1080p", "vimax")
        assert cost == 60.0  # 30秒 * 2元/秒

    def test_create_call_record(self):
        call = create_call_record(
            category=CostCategory.LLM,
            provider="xfyun",
            model="astron-code",
            cost_cny=0.05,
            input_tokens=1000,
            output_tokens=500,
        )
        assert call.category == CostCategory.LLM
        assert call.provider == "xfyun"
        assert call.input_tokens == 1000
        assert call.call_id.startswith("call_")
