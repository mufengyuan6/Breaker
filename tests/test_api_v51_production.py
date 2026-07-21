"""v5.1 图文/文案生产 API 薄层测试"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.api.main import app, set_data_provider
from app.api.mem_provider import MemDataProvider


@pytest.fixture
def client():
    set_data_provider(MemDataProvider())
    return TestClient(app)


class TestProductionRun:
    def test_run_image_text_auto_confirm(self, client):
        resp = client.post("/api/production/run", json={
            "content_type": "image_text",
            "topic_id": "t_it",
            "keyword": "时间管理",
            "platform": "xiaohongshu",
            "page_count": 5,
            "auto_confirm_outline": True,
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["content_type"] == "image_text"
        assert data["production_id"]
        assert data["outline_ready"] is True
        assert data["page_count"] == 5
        assert data["status"] == "completed"
        assert data["export"] is not None
        assert data["export"]["content_type"] == "image_text"

    def test_run_image_alias(self, client):
        """content_type=image 归一为 image_text"""
        resp = client.post("/api/production/run", json={
            "content_type": "image",
            "keyword": "护肤",
            "auto_confirm_outline": True,
        })
        assert resp.status_code == 200
        assert resp.json()["content_type"] == "image_text"

    def test_run_text(self, client):
        resp = client.post("/api/production/run", json={
            "content_type": "text",
            "keyword": "早起习惯",
            "tone": "种草风",
            "render_cards": True,
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["content_type"] == "text"
        assert data["status"] == "completed"
        assert data["export"]["title"]
        assert data["export"]["content"] or data["export"]["caption"]

    def test_run_image_text_await_outline(self, client):
        resp = client.post("/api/production/run", json={
            "content_type": "image_text",
            "keyword": "健身",
            "page_count": 4,
            "auto_confirm_outline": False,
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "producing"
        assert data["handover"] == "draft_pending"
        assert data["outline_ready"] is True
        pid = data["production_id"]

        outline = client.get(f"/api/productions/{pid}/outline")
        assert outline.status_code == 200
        body = outline.json()
        assert len(body["outline"]) >= 3
        assert body["confirmed"] is False


class TestOutlineAndRetake:
    def test_seed_outline_and_retake(self, client):
        # 种子图文任务
        outline = client.get("/api/productions/prod_seed_i1/outline")
        assert outline.status_code == 200
        data = outline.json()
        assert data["content_type"] == "image_text"
        assert len(data["outline"]) >= 3
        assert data["style_anchor_url"]

        page_id = data["outline"][1]["page_id"]
        retake = client.post(
            f"/api/productions/prod_seed_i1/pages/{page_id}/retake",
            json={"new_prompt": "new angle", "keep_style": True},
        )
        assert retake.status_code == 200
        r = retake.json()
        assert r["status"] == "ready"
        assert "retake" in (r["image_url"] or "")
        assert "anchor=1" in (r["image_url"] or "")

    def test_retake_unknown_production(self, client):
        resp = client.post(
            "/api/productions/no_such/pages/p0/retake",
            json={"keep_style": True},
        )
        assert resp.status_code == 404

    def test_confirm_outline(self, client):
        run = client.post("/api/production/run", json={
            "content_type": "image_text",
            "keyword": "旅行",
            "page_count": 4,
            "auto_confirm_outline": False,
        }).json()
        pid = run["production_id"]
        outline = client.get(f"/api/productions/{pid}/outline").json()["outline"]
        put = client.put(f"/api/productions/{pid}/outline", json={
            "outline": outline,
            "confirm": True,
        })
        assert put.status_code == 200
        body = put.json()
        assert body["confirmed"] is True
        assert body["handover"] == "production_mode"


class TestCopyPack:
    def test_seed_text_copy_pack(self, client):
        resp = client.get("/api/productions/prod_seed_t1/copy-pack")
        assert resp.status_code == 200
        data = resp.json()
        assert data["content_type"] == "text"
        assert data["title"]
        assert data["content"] or data["caption"]
        assert data["compliance"].get("pass") is True

    def test_seed_image_copy_pack(self, client):
        resp = client.get("/api/productions/prod_seed_i1/copy-pack")
        assert resp.status_code == 200
        data = resp.json()
        assert data["content_type"] == "image_text"
        assert data["pages"]
        assert data["pages"][0]["role"] == "cover"

    def test_copy_pack_404(self, client):
        resp = client.get("/api/productions/no_such/copy-pack")
        assert resp.status_code == 404
