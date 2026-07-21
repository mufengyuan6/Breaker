"""v6.1 互操作模块单元测试

测试路径：
- MemDataProvider.export_timeline()
- MemDataProvider.retake_from_phase()
- MemDataProvider.get_cost_breakdown()
- AgentBridge.export_timeline()
- AgentBridge.retake_from_phase()
"""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from app.api.mem_provider import MemDataProvider
from app.api.data_provider import DataProvider


@pytest.fixture
def provider():
    p = MemDataProvider()
    # 预置一个 production 记录
    p._productions["test_prod"] = {
        "production_id": "test_prod",
        "content_type": "image_text",
        "topic_keyword": "测试选题",
        "status": "completed",
        "phase": "IT-5",
        "progress": 100,
        "outline": [
            {"page_id": "p1", "title": "第一页", "text": "内容1", "visual_prompt": "一只猫"},
            {"page_id": "p2", "title": "第二页", "text": "内容2", "visual_prompt": "一只狗"},
        ],
    }
    p._productions["video_prod"] = {
        "production_id": "video_prod",
        "content_type": "video",
        "topic_keyword": "视频选题",
        "status": "completed",
        "phase": "phase6",
        "progress": 100,
    }
    p._productions["text_prod"] = {
        "production_id": "text_prod",
        "content_type": "text",
        "topic_keyword": "文案选题",
        "status": "completed",
        "phase": "C-4",
        "progress": 100,
    }
    return p


# ============================================================================
# _get_phases_for_ct
# ============================================================================


class TestGetPhasesForCt:
    def test_video_phases(self, provider):
        phases = provider._get_phases_for_ct("video")
        assert phases == ["phase1", "phase2", "phase3", "phase4", "phase5", "phase6"]

    def test_image_text_phases(self, provider):
        phases = provider._get_phases_for_ct("image_text")
        assert phases == ["IT-1", "IT-2", "IT-3", "IT-4", "IT-5"]

    def test_text_phases(self, provider):
        phases = provider._get_phases_for_ct("text")
        assert phases == ["C-1", "C-2", "C-3", "C-4"]

    def test_unknown_phases(self, provider):
        phases = provider._get_phases_for_ct("unknown")
        assert phases == []


# ============================================================================
# export_timeline
# ============================================================================


class TestExportTimeline:
    def test_export_ok(self, provider):
        result = provider.export_timeline("test_prod", "standard")
        assert result is not None
        assert result["production_id"] == "test_prod"
        assert result["format"] == "standard"
        assert result["status"] == "exported"
        assert result["scene_count"] == 2
        assert result["total_duration"] == 6.0
        timeline = result["timeline"]
        assert timeline["scene_count"] == 2
        assert len(timeline["scenes"]) == 2

    def test_export_scene_structure(self, provider):
        result = provider.export_timeline("test_prod")
        timeline = result["timeline"]
        scene = timeline["scenes"][0]
        assert scene["scene_id"] == "p1"
        assert scene["duration"] == 3.0
        assert scene["type"] == "image_text"
        assert scene["content"]["title"] == "第一页"
        assert scene["content"]["image_prompt"] == "一只猫"

    def test_export_unknown_prod(self, provider):
        result = provider.export_timeline("unknown_prod")
        assert result is None

    def test_export_video_prod_no_outline(self, provider):
        """视频 production 无 outline 时返回空场景列表"""
        result = provider.export_timeline("video_prod")
        assert result is not None
        assert result["scene_count"] == 0
        assert result["total_duration"] == 0.0
        assert result["timeline"]["scenes"] == []


# ============================================================================
# retake_from_phase
# ============================================================================


class TestRetakeFromPhase:
    def test_retake_image_text(self, provider):
        result = provider.retake_from_phase("test_prod", "IT-3")
        assert result is not None
        assert result["phase_id"] == "IT-3"
        assert result["status"] == "retake_started"
        assert result["checkpoint_restored"] is True
        assert result["affected_phases"] == ["IT-3", "IT-4", "IT-5"]

    def test_retake_first_phase(self, provider):
        """从头 retake 影响所有 phases"""
        result = provider.retake_from_phase("test_prod", "IT-1")
        assert result is not None
        assert result["affected_phases"] == ["IT-1", "IT-2", "IT-3", "IT-4", "IT-5"]

    def test_retake_last_phase(self, provider):
        """最后一个 phase 只影响自己"""
        result = provider.retake_from_phase("test_prod", "IT-5")
        assert result is not None
        assert result["affected_phases"] == ["IT-5"]

    def test_retake_clears_downstream(self, provider):
        """retake 后清除下游产出（outline/copy_pack）"""
        provider.retake_from_phase("test_prod", "IT-3")
        rec = provider._productions["test_prod"]
        assert rec["status"] == "retaking"
        assert rec["phase"] == "IT-3"
        assert "outline" not in rec

    def test_retake_unknown_prod(self, provider):
        result = provider.retake_from_phase("unknown_prod", "IT-1")
        assert result is None

    def test_retake_invalid_phase(self, provider):
        result = provider.retake_from_phase("test_prod", "INVALID")
        assert result == {"error": "phase_not_found"}

    def test_retake_video_phase(self, provider):
        result = provider.retake_from_phase("video_prod", "phase3")
        assert result is not None
        assert result["affected_phases"] == ["phase3", "phase4", "phase5", "phase6"]
        assert result["status"] == "retake_started"

    def test_retake_text_phase(self, provider):
        result = provider.retake_from_phase("text_prod", "C-2")
        assert result is not None
        assert result["affected_phases"] == ["C-2", "C-3", "C-4"]
        assert result["status"] == "retake_started"


# ============================================================================
# get_cost_breakdown
# ============================================================================


class TestCostBreakdown:
    def test_cost_breakdown_ok(self, provider):
        result = provider.get_cost_breakdown("test_prod")
        assert result is not None
        assert result["production_id"] == "test_prod"
        assert isinstance(result["total_cost"], float)
        assert result["currency"] == "CNY"
        assert len(result["phase_costs"]) >= 1
        assert len(result["api_calls"]) >= 1

    def test_cost_breakdown_structure(self, provider):
        result = provider.get_cost_breakdown("test_prod")
        # phase_costs 结构
        for pc in result["phase_costs"]:
            assert "phase_id" in pc
            assert "phase_name" in pc
            assert "cost" in pc
            assert "api_count" in pc
        # api_calls 结构
        for ac in result["api_calls"]:
            assert "call_id" in ac
            assert "phase_id" in ac
            assert "model" in ac
            assert "cost" in ac
            assert "status" in ac

    def test_cost_breakdown_total_matches(self, provider):
        result = provider.get_cost_breakdown("test_prod")
        total = sum(pc["cost"] for pc in result["phase_costs"])
        assert result["total_cost"] == total

    def test_cost_breakdown_unknown(self, provider):
        result = provider.get_cost_breakdown("unknown_prod")
        assert result is None


# ============================================================================
# AgentBridge v6.1 方法（回退到 Provider）
# ============================================================================


class TestBridgeV61:
    """AgentBridge v6.1 方法 — 需要完全隔离（单例 + env）"""

    @pytest.fixture(autouse=True)
    def isolate_bridge(self, monkeypatch):
        """每个测试前完全重置 bridge 状态"""
        monkeypatch.setenv("BREAKER_AGENT_BRIDGE", "1")
        # 清除 agent_bridge 模块缓存 + 单例
        import app.api.agent_bridge as ab_mod
        ab_mod.AgentBridge._instance = None
        ab_mod.AgentBridge._started = False
        ab_mod.AgentBridge._agent = None
        yield
        # 清理
        ab_mod.AgentBridge._instance = None
        ab_mod.AgentBridge._started = False
        ab_mod.AgentBridge._agent = None

    def test_bridge_disabled_returns_none(self):
        """bridge_enabled=False 时返回 None"""
        with patch("app.api.agent_bridge.bridge_enabled", return_value=False):
            from app.api.agent_bridge import AgentBridge
            bridge = AgentBridge.get_instance()
            result = bridge.export_timeline("test_prod")
            assert result is None
            result2 = bridge.retake_from_phase("test_prod", "IT-1")
            assert result2 is None

    def test_bridge_export_fallsback(self, provider):
        """bridge 启用时回退到 provider"""
        from app.api.agent_bridge import AgentBridge
        bridge = AgentBridge.get_instance()
        # 设置 provider getter
        bridge.configure(lambda: provider)
        result = bridge.export_timeline("test_prod")
        assert result is not None
        assert result["status"] == "exported"

    def test_bridge_retake(self, provider):
        from app.api.agent_bridge import AgentBridge
        bridge = AgentBridge.get_instance()
        bridge.configure(lambda: provider)
        result = bridge.retake_from_phase("test_prod", "IT-2")
        assert result is not None
        assert result["status"] == "retake_started"
        # 验证写回 producation 记录
        rec = provider._productions["test_prod"]
        assert rec["status"] == "retaking"
        assert rec["phase"] == "IT-2"
