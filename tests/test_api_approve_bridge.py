"""Task #11：approve / confirm_draft 经 AgentBridge 桥接 ScheduleAgent

覆盖:
- approve_and_schedule 触发排期并写回 Mem（scheduled_at）
- confirm_and_schedule 确认权力交接 + 触发排期
- API 端点 /approve 与 /draft-confirm 走桥
- 幂等（同 topic 不重复排期）
- 桥关闭回落 Mem
- fail-closed：未知平台不排期、不崩
"""
from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

from app.api.agent_bridge import AgentBridge
from app.api.main import app, set_data_provider
from app.api.mem_provider import MemDataProvider
from app.event_bus import EventBus


_MARKETS = {
    "domestic": {
        "xiaohongshu": {
            "enabled": True, "platform": "xiaohongshu",
            "timezone": "Asia/Shanghai",
            "golden_hours": ["07:00-09:00", "12:00-14:00", "20:00-22:00"],
            "max_daily_posts": 2, "min_interval_minutes": 180,
        },
        "douyin": {
            "enabled": True, "platform": "douyin",
            "timezone": "Asia/Shanghai",
            "golden_hours": ["12:00-14:00", "19:00-22:00"],
            "max_daily_posts": 3, "min_interval_minutes": 120,
        },
    },
    "overseas": {},
}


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


def _inject_production(provider, **kwargs) -> str:
    pid = kwargs.get("production_id", "prod_test_1")
    provider._productions[pid] = {
        "production_id": pid,
        "topic_id": kwargs.get("topic_id", pid),
        "topic_keyword": kwargs.get("topic_keyword", "测试选题"),
        "status": kwargs.get("status", "producing"),
        "phase": kwargs.get("phase", "IT-5"),
        "progress": kwargs.get("progress", 100),
        "format": kwargs.get("content_type", "image_text"),
        "content_type": kwargs.get("content_type", "image_text"),
        "handover": kwargs.get("handover", "production_mode"),
        "created_at": 0.0,
        "market": kwargs.get("market", "cn"),
    }
    if "platform" in kwargs:
        provider._productions[pid]["platform"] = kwargs["platform"]
    return pid


# ============== 桥方法级 ==============

class TestApproveAndSchedule:
    def test_approve_triggers_schedule_and_writes_back(self, client):
        from app.api.main import get_provider as gp
        bridge = AgentBridge.get_instance()
        bridge.configure(gp)
        bridge.configure_schedule(_MARKETS)
        prov = gp()
        pid = _inject_production(prov, topic_id="t_sched_1", content_type="image_text")

        result = bridge.approve_and_schedule(pid, "u1", "looks good")

        assert result["scheduled"] is True
        assert result["scheduled_at"]
        rec = prov._productions[pid]
        assert rec["status"] == "approved"
        assert rec["scheduled_at"] == result["scheduled_at"]
        assert rec["schedule_status"] == "scheduled"
        assert rec["scheduled_platform"] == "xiaohongshu"

    def test_confirm_triggers_schedule_and_power_handover(self, client):
        from app.api.main import get_provider as gp
        bridge = AgentBridge.get_instance()
        bridge.configure(gp)
        bridge.configure_schedule(_MARKETS)
        prov = gp()
        pid = _inject_production(
            prov, topic_id="t_sched_2", content_type="image_text",
            handover="draft_pending", status="producing",
        )

        result = bridge.confirm_and_schedule(pid, "u1", edits=[])

        assert result["status"] == "confirmed"
        assert result["mode"] == "production_mode"
        assert result["scheduled"] is True
        rec = prov._productions[pid]
        assert rec["handover"] == "production_mode"
        assert rec["scheduled_at"]

    def test_idempotent_same_topic_no_double_slot(self, client):
        from app.api.main import get_provider as gp
        bridge = AgentBridge.get_instance()
        bridge.configure(gp)
        bridge.configure_schedule(_MARKETS)
        prov = gp()
        pid_a = _inject_production(prov, topic_id="t_dedup", production_id="p_a",
                                    content_type="image_text")
        pid_b = _inject_production(prov, topic_id="t_dedup", production_id="p_b",
                                    content_type="image_text")

        bridge.approve_and_schedule(pid_a, "u", "")
        r_b = bridge.approve_and_schedule(pid_b, "u", "")

        # 第二个同 topic：ScheduleAgent 因 dedup 不新增槽位，但仍返回已排期
        assert r_b["scheduled"] is True
        assert r_b["scheduled_at"]
        slots = bridge._schedule_agent.timeline._slots
        assert sum(1 for s in slots if s.topic_id == "t_dedup") == 1

    def test_fail_closed_unknown_platform_no_schedule(self, client):
        from app.api.main import get_provider as gp
        bridge = AgentBridge.get_instance()
        bridge.configure(gp)
        bridge.configure_schedule(_MARKETS)
        prov = gp()
        pid = _inject_production(
            prov, topic_id="t_unknown", content_type="image_text",
            platform="no_such_platform",
        )

        result = bridge.approve_and_schedule(pid, "u", "")

        assert result["scheduled"] is False
        assert result["scheduled_at"] is None
        assert "scheduled" not in prov._productions[pid] or \
            prov._productions[pid].get("scheduled_at") is None


class TestBridgeDisabledFallback:
    def test_approve_disabled_method_raises(self, client):
        os.environ["BREAKER_AGENT_BRIDGE"] = "0"
        AgentBridge.reset_instance()
        EventBus.reset_instance()
        from app.api.main import get_provider as gp
        set_data_provider(MemDataProvider())
        prov = gp()
        pid = _inject_production(prov, topic_id="t_off", content_type="image_text")

        bridge = AgentBridge.get_instance()
        with pytest.raises(RuntimeError):
            bridge.approve_and_schedule(pid, "u", "")
        # 端点层会捕获并回落纯 Mem；此处仅验证桥方法在关闭时不偷偷排期
        assert "scheduled_at" not in prov._productions[pid]


# ============== API 端点级 ==============

class TestApproveEndpoint:
    def test_approve_endpoint_schedules_seed(self, client):
        # prod_seed_i1 是 image_text 种子，topic_id=t_002
        resp = client.post("/api/productions/prod_seed_i1/approve", json={
            "user_id": "u_api", "notes": "go",
        })
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"
        assert "已排期" in body["message"]

        from app.api.main import get_provider as gp
        rec = gp()._productions["prod_seed_i1"]
        assert rec["status"] == "approved"
        assert rec["scheduled_at"]

    def test_draft_confirm_endpoint_schedules(self, client):
        # 注入一条待确认记录
        from app.api.main import get_provider as gp
        prov = gp()
        pid = _inject_production(
            prov, topic_id="t_api_confirm", production_id="prod_api_c1",
            content_type="image_text", handover="draft_pending", status="producing",
        )
        resp = client.post("/api/production/draft-confirm", json={
            "production_id": pid, "user_id": "u_api", "confirmed": True, "edits": [],
        })
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "confirmed"
        assert "scheduled" in body["message"].lower() or "排期" in body["message"]

        rec = gp()._productions[pid]
        assert rec["handover"] == "production_mode"
        assert rec["scheduled_at"]


class TestDisabledEndpoints:
    def test_approve_endpoint_disabled_fallback(self, client):
        os.environ["BREAKER_AGENT_BRIDGE"] = "0"
        AgentBridge.reset_instance()
        EventBus.reset_instance()
        set_data_provider(MemDataProvider())
        from app.api.main import get_provider as gp
        pid = _inject_production(gp(), topic_id="t_api_off", content_type="image_text")

        resp = client.post(f"/api/productions/{pid}/approve", json={
            "user_id": "u", "notes": "",
        })
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"
        assert "排期" not in (body.get("message") or "")
