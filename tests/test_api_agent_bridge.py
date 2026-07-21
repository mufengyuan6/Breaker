"""AgentBridge：select_topic / production/run → EventBus → ProduceAgent"""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

from app.api.agent_bridge import AgentBridge
from app.api.main import app, set_data_provider
from app.api.mem_provider import MemDataProvider
from app.event_bus import EventBus


@pytest.fixture(autouse=True)
def _reset_bridge_and_bus():
    os.environ["BREAKER_AGENT_BRIDGE"] = "1"
    EventBus.reset_instance()
    AgentBridge.reset_instance()
    yield
    AgentBridge.reset_instance()
    EventBus.reset_instance()


@pytest.fixture
def client():
    set_data_provider(MemDataProvider())
    return TestClient(app)


class TestBridgeRunImageText:
    def test_run_via_bridge_completes(self, client):
        resp = client.post("/api/production/run", json={
            "content_type": "image_text",
            "keyword": "时间管理桥接",
            "platform": "xiaohongshu",
            "page_count": 5,
            "auto_confirm_outline": True,
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["content_type"] == "image_text"
        assert data["production_id"]
        assert data["status"] == "completed"
        assert data["outline_ready"] is True
        assert data["page_count"] >= 3
        assert data["export"] is not None
        # 队列中应有 completed 记录且 bridged 产物可查
        pid = data["production_id"]
        outline = client.get(f"/api/productions/{pid}/outline")
        assert outline.status_code == 200
        body = outline.json()
        assert len(body["outline"]) >= 3
        pack = client.get(f"/api/productions/{pid}/copy-pack")
        assert pack.status_code == 200
        assert pack.json().get("title") or pack.json().get("caption")

    def test_run_await_outline_via_bridge(self, client):
        resp = client.post("/api/production/run", json={
            "content_type": "image_text",
            "keyword": "护肤桥接",
            "page_count": 4,
            "auto_confirm_outline": False,
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "producing"
        assert data["outline_ready"] is True
        assert data["handover"] == "draft_pending"
        pid = data["production_id"]
        outline = client.get(f"/api/productions/{pid}/outline")
        assert outline.status_code == 200
        assert outline.json()["confirmed"] is False
        assert len(outline.json()["outline"]) >= 3


class TestBridgeRunText:
    def test_run_text_via_bridge(self, client):
        resp = client.post("/api/production/run", json={
            "content_type": "text",
            "keyword": "早起习惯桥接",
            "tone": "种草风",
            "render_cards": False,
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["content_type"] == "text"
        assert data["status"] == "completed"
        assert data["export"]
        assert data["export"].get("title") or data["export"].get("content")


class TestBridgeSelectTopic:
    def test_select_image_topic_triggers_produce(self, client):
        # t_002 是 image_text 种子选题
        resp = client.post("/api/topics/select", json={
            "topic_id": "t_002",
            "user_id": "u_bridge",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["production_id"]
        assert "AgentBridge" in (data.get("message") or "") or data["status"] == "ok"
        pid = data["production_id"]
        queue = client.get("/api/productions/queue")
        assert queue.status_code == 200
        q = queue.json()
        all_items = (q.get("active") or []) + (q.get("completed") or []) + (q.get("queue") or [])
        found = next((x for x in all_items if x.get("id") == pid or x.get("production_id") == pid), None)
        assert found is not None
        # 桥接后应 completed 或至少 producing（图文 auto_confirm）
        assert found.get("content_type") in ("image_text", "image")
        assert found.get("status") in ("completed", "active", "producing")


class TestBridgeDisabled:
    def test_disabled_falls_back_to_mem(self, client):
        os.environ["BREAKER_AGENT_BRIDGE"] = "0"
        AgentBridge.reset_instance()
        EventBus.reset_instance()
        set_data_provider(MemDataProvider())
        resp = client.post("/api/production/run", json={
            "content_type": "image_text",
            "keyword": "纯Mem",
            "auto_confirm_outline": True,
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["production_id"]
        assert data["content_type"] == "image_text"
        # Mem mock 仍可用
        assert data["status"] in ("completed", "producing")
