"""v5.1 WebSocket 进度推送：按 content_type 分流 + 图文 page_id"""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient
from starlette.testclient import TestClient as StarletteTestClient

from app.api.main import app, set_data_provider
from app.api.mem_provider import MemDataProvider


@pytest.fixture
def client():
    # 加速 WS 模拟（测试环境）
    os.environ["BREAKER_WS_PAGE_TICK"] = "0.01"
    os.environ["BREAKER_WS_PHASE_TICK"] = "0.01"
    set_data_provider(MemDataProvider())
    return TestClient(app)


def _drain_ws(ws, max_messages: int = 200):
    """收集直到 completed / error / cancelled 或达到上限。"""
    msgs = []
    for _ in range(max_messages):
        data = ws.receive_json()
        msgs.append(data)
        if data.get("type") in ("completed", "error", "cancelled"):
            break
    return msgs


class TestWsVideoLegacy:
    def test_unknown_id_defaults_video_phases(self, client):
        with client.websocket_connect("/ws/productions/unknown_xyz") as ws:
            msgs = _drain_ws(ws)
        types = [m["type"] for m in msgs]
        assert "hello" in types
        assert types[-1] == "completed"
        hello = next(m for m in msgs if m["type"] == "hello")
        assert hello["content_type"] == "video"
        progress = [m for m in msgs if m["type"] == "progress"]
        assert any(m.get("phase") == "phase1" for m in progress)
        done = msgs[-1]
        assert done["result"]["content_type"] == "video"
        assert "video_url" in done["result"]


class TestWsImageTextPageId:
    def test_seed_image_text_emits_page_events(self, client):
        with client.websocket_connect("/ws/productions/prod_seed_i1") as ws:
            msgs = _drain_ws(ws)

        assert msgs[0]["type"] == "hello"
        assert msgs[0]["content_type"] == "image_text"
        assert msgs[0]["page_count"] >= 5

        page_msgs = [m for m in msgs if m["type"] == "page"]
        assert len(page_msgs) >= 5

        page_ids = {m["page_id"] for m in page_msgs}
        assert "p0" in page_ids
        assert "p2" in page_ids

        # 至少有 generating 或 ready
        statuses = {m["status"] for m in page_msgs}
        assert "ready" in statuses

        ready_pages = [m for m in page_msgs if m["status"] == "ready"]
        for m in ready_pages:
            assert m.get("image_url")
            assert m.get("phase") == "IT-3"
            assert "page_count" in m
            assert "ready_count" in m

        progress = [m for m in msgs if m["type"] == "progress"]
        phases = {m.get("phase") for m in progress}
        assert "IT-1" in phases or "IT-2" in phases
        assert "IT-3" in phases

        done = msgs[-1]
        assert done["type"] == "completed"
        assert done["content_type"] == "image_text"
        assert done["result"]["content_type"] == "image_text"

    def test_page_ready_count_monotonic(self, client):
        with client.websocket_connect("/ws/productions/prod_seed_i1") as ws:
            msgs = _drain_ws(ws)
        ready_events = [
            m for m in msgs
            if m.get("type") == "page" and m.get("status") == "ready"
        ]
        counts = [m["ready_count"] for m in ready_events]
        assert counts
        # 就绪计数应非降
        for a, b in zip(counts, counts[1:]):
            assert b >= a


class TestWsTextCopy:
    def test_seed_text_c_phases(self, client):
        with client.websocket_connect("/ws/productions/prod_seed_t1") as ws:
            msgs = _drain_ws(ws)
        assert msgs[0]["type"] == "hello"
        assert msgs[0]["content_type"] == "text"
        progress = [m for m in msgs if m["type"] == "progress"]
        phases = {m.get("phase") for m in progress}
        assert "C-1" in phases or "C-2" in phases
        assert msgs[-1]["type"] == "completed"
        assert msgs[-1]["content_type"] == "text"
        # 文案不应出现 page 事件
        assert not any(m["type"] == "page" for m in msgs)


class TestWsMetaProvider:
    def test_get_production_meta_image(self):
        p = MemDataProvider()
        meta = p.get_production_meta("prod_seed_i1")
        assert meta["content_type"] == "image_text"
        assert len(meta["outline"]) >= 5
        assert "p0" in meta["assets"]

    def test_apply_page_asset(self):
        p = MemDataProvider()
        p.apply_page_asset("prod_seed_i1", "p3", "mock://x/p3.png", "ready")
        meta = p.get_production_meta("prod_seed_i1")
        assert meta["assets"]["p3"]["status"] == "ready"
        assert meta["assets"]["p3"]["image_url"] == "mock://x/p3.png"
