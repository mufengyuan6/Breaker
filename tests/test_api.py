"""FastAPI 端点测试"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.api.main import app, set_data_provider
from app.api.data_provider import DataProvider


@pytest.fixture
def client():
    """TestClient with in-memory DataProvider"""
    provider = DataProvider()
    set_data_provider(provider)
    return TestClient(app)


@pytest.fixture
def client_with_data():
    """TestClient with pre-populated DataProvider"""
    class MockProvider(DataProvider):
        def __init__(self):
            self._users = {"u1": {"niche": "AI工具", "style": "极简", "trust_level": "L2",
                                   "interests": ["ChatGPT", "Cursor"]}}
            self._topics = [
                {"topic_id": "T1", "keyword": "AI工具推荐", "score": 0.85},
                {"topic_id": "T2", "keyword": "热点解读", "score": 0.78},
            ]
            self._queue = {
                "active": [
                    {"id": "P1", "production_id": "P1", "topic_id": "T1", "topic_keyword": "AI工具推荐", "status": "producing", "phase": "phase3", "progress": 65, "created_at": 99999},
                ],
                "completed": [
                    {"id": "P0", "production_id": "P0", "topic_id": "T0", "topic_keyword": "已完成选题", "status": "completed", "result": {"video_url": "/mock.mp4", "duration_sec": 45, "resolution": "1080p"}},
                ],
                "queue": [
                    {"id": "P2", "production_id": "P2", "topic_id": "T2", "topic_keyword": "热点解读", "status": "queued", "progress": 0, "created_at": 99999},
                ],
                "total": 3,
            }

        def get_user_identity(self, user_id):
            return self._users.get(user_id)

        def get_topic_strategy(self, date):
            return self._topics

        def get_production_queue(self):
            return self._queue

        def approve_production(self, prod_id, user_id, notes):
            return prod_id.startswith("P")

        def get_style_registry(self):
            return {
                "engines": [{"name": "remotion", "available": True},
                            {"name": "vimax", "available": True}],
                "styles": [{"name": "极简白", "engine": "remotion"},
                           {"name": "丰富动感", "engine": "vimax"}],
            }

        def get_weekly_review(self, start, end):
            return {
                "metrics": {"total_produced": 7, "avg_play_rate": 0.32},
                "top_topics": [{"keyword": "AI工具", "plays": 1200}],
                "suggestions": [{"id": "s1", "text": "增加AI工具类选题"}],
            }

        def apply_suggestions(self, suggestion_ids, user_id):
            return len(suggestion_ids)

        def get_data_sources(self):
            return [
                {"name": "蝉妈妈", "type": "hot_search", "status": "ok",
                 "circuit": "CLOSED", "failure_count": 0,
                 "last_call_latency_ms": 312, "since": 1752670000},
                {"name": "百度热搜", "type": "hot_search", "status": "degraded",
                 "circuit": "HALF_OPEN", "failure_count": 2,
                 "last_call_latency_ms": 1520, "since": 1752700000},
                {"name": "小红书趋势", "type": "social_trend", "status": "ok",
                 "circuit": "CLOSED", "failure_count": 0,
                 "last_call_latency_ms": 198, "since": 1752650000},
            ]

        def get_lineage(self, task_id):
            if not task_id.startswith("prod_"):
                return {"task_id": task_id, "records": [], "total_steps": 0}
            return {
                "task_id": task_id,
                "records": [
                    {"phase": 1, "step": "topic_deconstruction",
                     "inputs": {"topic_id": "T1"}, "output": "script:prod_001",
                     "metadata": {}, "timestamp": "2026-07-13T10:00:00"},
                    {"phase": 2, "step": "storyboard",
                     "inputs": {"script": "..."}, "output": "scene_graph:prod_001",
                     "metadata": {}, "timestamp": "2026-07-13T10:01:00"},
                ],
                "total_steps": 2,
            }

    set_data_provider(MockProvider())
    return TestClient(app)


# ============== 健康检查 ==============

class TestHealthCheck:
    def test_health_ok(self, client):
        resp = client.get("/api/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"
        assert resp.json()["service"] == "breaker-api"


# ============== 用户兴趣 ==============

class TestUserInterest:
    def test_submit_interest(self, client):
        resp = client.post("/api/user/interest", json={
            "user_id": "u1",
            "interests": ["AI", "编程"],
            "swipe_likes": ["card1"],
            "swipe_dislikes": ["card2"],
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert "identity_id" in data

    def test_submit_interest_minimal(self, client):
        resp = client.post("/api/user/interest", json={
            "user_id": "u2",
        })
        assert resp.status_code == 200


# ============== 身份配置 ==============

class TestUserIdentity:
    def test_get_identity_found(self, client_with_data):
        resp = client_with_data.get("/api/user/identity?user_id=u1")
        assert resp.status_code == 200
        data = resp.json()
        assert data["niche"] == "AI工具"
        assert data["trust_level"] == "L2"

    def test_get_identity_not_found(self, client_with_data):
        resp = client_with_data.get("/api/user/identity?user_id=unknown")
        assert resp.status_code == 404


# ============== 选题策略 ==============

class TestTopicStrategy:
    def test_get_strategy(self, client_with_data):
        resp = client_with_data.get("/api/topics/strategy?date=2026-07-11")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["topics"]) == 2
        assert data["topics"][0]["keyword"] == "AI工具推荐"

    def test_select_topic(self, client_with_data):
        resp = client_with_data.post("/api/topics/select", json={
            "topic_id": "T1",
            "user_id": "u1",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert "production_id" in data


# ============== 生产队列 ==============

class TestProductionQueue:
    def test_get_queue(self, client_with_data):
        resp = client_with_data.get("/api/productions/queue")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 3
        assert len(data["active"]) == 1
        assert len(data["completed"]) == 1
        assert len(data["queue"]) == 1
        assert data["active"][0]["phase"] == "phase3"

    def test_approve_production(self, client_with_data):
        resp = client_with_data.post("/api/productions/P1/approve", json={
            "user_id": "u1",
            "notes": "looks good",
        })
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"

    def test_approve_production_fail(self, client_with_data):
        resp = client_with_data.post("/api/productions/INVALID/approve", json={
            "user_id": "u1",
        })
        assert resp.status_code == 400

    def test_style_registry(self, client_with_data):
        resp = client_with_data.get("/api/productions/style-registry")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["engines"]) == 2
        assert len(data["styles"]) == 2


# ============== 复盘 ==============

class TestReviews:
    def test_weekly_review(self, client_with_data):
        resp = client_with_data.get("/api/reviews/weekly?start=2026-07-04&end=2026-07-10")
        assert resp.status_code == 200
        data = resp.json()
        assert data["metrics"]["total_produced"] == 7
        assert len(data["suggestions"]) == 1

    def test_apply_suggestions(self, client_with_data):
        resp = client_with_data.post("/api/reviews/apply", json={
            "suggestion_ids": ["s1", "s2"],
            "user_id": "u1",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["applied"] == 2


# ============== 数据源状态（V2 新增） ==============

class TestDataSourceStatus:
    def test_get_data_sources_ok(self, client_with_data):
        resp = client_with_data.get("/api/topics/data-sources")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["sources"]) == 3
        assert data["ok_count"] == 2
        assert data["degraded_count"] == 1
        assert data["sources"][0]["name"] == "蝉妈妈"
        assert data["sources"][0]["status"] == "ok"

    def test_get_data_sources_degraded_detail(self, client_with_data):
        resp = client_with_data.get("/api/topics/data-sources")
        data = resp.json()
        degraded = [s for s in data["sources"] if s["status"] == "degraded"]
        assert len(degraded) == 1
        assert degraded[0]["name"] == "百度热搜"
        assert degraded[0]["circuit"] == "HALF_OPEN"

    def test_get_data_sources_empty(self, client):
        """默认 DataProvider 返回空数据源"""
        resp = client.get("/api/topics/data-sources")
        assert resp.status_code == 200
        data = resp.json()
        assert data["sources"] == []
        assert data["ok_count"] == 0
        assert data["degraded_count"] == 0


# ============== 生产溯源（V2 新增） ==============

class TestLineage:
    def test_get_lineage_ok(self, client_with_data):
        resp = client_with_data.get("/api/reviews/lineage/prod_001")
        assert resp.status_code == 200
        data = resp.json()
        assert data["task_id"] == "prod_001"
        assert data["total_steps"] == 2
        assert len(data["records"]) == 2
        assert data["records"][0]["phase"] == 1
        assert data["records"][0]["step"] == "topic_deconstruction"

    def test_get_lineage_not_found(self, client_with_data):
        resp = client_with_data.get("/api/reviews/lineage/unknown_task")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total_steps"] == 0
        assert data["records"] == []

    def test_get_lineage_empty_default(self, client):
        resp = client.get("/api/reviews/lineage/prod_xxx")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total_steps"] == 0


@pytest.fixture
def client_with_mem():
    """TestClient with MemDataProvider（含真实 v6.1 逻辑）"""
    from app.api.mem_provider import MemDataProvider
    provider = MemDataProvider()
    set_data_provider(provider)
    return TestClient(app)


# ============== v6.1 互操作模块 ==============


class TestExportTimeline:
    """POST /api/productions/{prod_id}/export-timeline"""

    def test_export_timeline_ok(self, client_with_mem):
        resp = client_with_mem.post(
            "/api/productions/prod_seed_i1/export-timeline",
            json={"format": "standard", "include_scenes": True},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["production_id"] == "prod_seed_i1"
        assert data["format"] == "standard"
        assert data["status"] == "exported"
        assert isinstance(data["scene_count"], int)

    def test_export_timeline_unknown_prod(self, client_with_mem):
        resp = client_with_mem.post(
            "/api/productions/unknown_prod/export-timeline",
            json={"format": "standard"},
        )
        assert resp.status_code == 404

    def test_export_timeline_default_format(self, client_with_mem):
        resp = client_with_mem.post(
            "/api/productions/prod_seed_i1/export-timeline",
            json={},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["format"] == "standard"
        assert data["status"] == "exported"


class TestRetakeFromPhase:
    """POST /api/productions/{prod_id}/retake-from-phase"""

    def test_retake_from_phase_ok(self, client_with_mem):
        resp = client_with_mem.post(
            "/api/productions/prod_seed_i1/retake-from-phase",
            json={"phase_id": "IT-2", "user_id": "u1"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["production_id"] == "prod_seed_i1"
        assert data["phase_id"] == "IT-2"
        assert data["status"] == "retake_started"
        assert data["checkpoint_restored"] is True
        assert len(data["affected_phases"]) >= 1

    def test_retake_from_phase_not_found(self, client_with_mem):
        resp = client_with_mem.post(
            "/api/productions/unknown/retake-from-phase",
            json={"phase_id": "IT-1"},
        )
        assert resp.status_code == 404

    def test_retake_from_phase_invalid_phase(self, client_with_mem):
        resp = client_with_mem.post(
            "/api/productions/prod_seed_i1/retake-from-phase",
            json={"phase_id": "INVALID_PHASE"},
        )
        assert resp.status_code == 404

    def test_retake_from_phase_image_text(self, client_with_mem):
        """图文 production 的 phase 级 retake"""
        resp = client_with_mem.post(
            "/api/productions/prod_seed_i1/retake-from-phase",
            json={"phase_id": "IT-4"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["phase_id"] == "IT-4"
        assert data["affected_phases"] == ["IT-4", "IT-5"]


class TestCostBreakdown:
    """GET /api/productions/{prod_id}/cost-breakdown"""

    def test_cost_breakdown_ok(self, client_with_mem):
        resp = client_with_mem.get("/api/productions/prod_seed_i1/cost-breakdown")
        assert resp.status_code == 200
        data = resp.json()
        assert data["production_id"] == "prod_seed_i1"
        assert isinstance(data["total_cost"], float)
        assert data["currency"] == "CNY"
        assert len(data["phase_costs"]) >= 0
        assert len(data["api_calls"]) >= 0

    def test_cost_breakdown_not_found(self, client_with_mem):
        resp = client_with_mem.get("/api/productions/unknown/cost-breakdown")
        assert resp.status_code == 404

    def test_cost_breakdown_structure(self, client_with_mem):
        resp = client_with_mem.get("/api/productions/prod_seed_i1/cost-breakdown")
        assert resp.status_code == 200
        data = resp.json()
        # 检查 phase_costs 结构
        for pc in data["phase_costs"]:
            assert "phase_id" in pc
            assert "phase_name" in pc
            assert "cost" in pc
        # 检查 api_calls 结构
        for ac in data["api_calls"]:
            assert "call_id" in ac
            assert "model" in ac
            assert "cost" in ac
