"""ProduceAgent ImageText SOP + Copy SOP 集成 — v5.1"""

import pytest

from app.agents.produce_agent import ProduceAgent
from app.event_bus import EventBus, EventType
from app.harness.copy_compliance import CopyComplianceGuard
from app.production.image_text_project import ImageTextProject, PageRole
from app.production.copy_project import CopyProject
from app.overseas.compliance import ComplianceFilter


LENIENT_COMPLIANCE = ComplianceFilter(config={
    "ai_label_required": {
        "tiktok": False, "youtube": False, "us": False,
        "eu": False, "gulf": False, "sea": False, "india": False,
    },
})


@pytest.fixture(autouse=True)
def reset_bus():
    EventBus.reset_instance()
    yield
    EventBus.reset_instance()


@pytest.fixture
def bus():
    return EventBus.get_instance()


@pytest.fixture
def agent(bus):
    a = ProduceAgent(
        config={"templates": []},
        compliance_filter=LENIENT_COMPLIANCE,
        bus=bus,
    )
    # 测试用干净合规词库
    a.compliance_guard = CopyComplianceGuard(lexicon={
        "categories": {
            "ad_absolute": ["国家级"],
            "medical_beauty": ["包治", "根治"],
            "finance_promise": ["稳赚", "保本"],
        },
        "platforms": {
            "xiaohongshu": {
                "max_title_chars": 40,
                "max_body_chars": 5000,
                "require_no_external_contact": True,
            },
        },
    })
    return a


class TestImageTextSOP:
    def test_image_text_pipeline_completes(self, agent, bus):
        agent.start()
        completed = []
        outlines = []
        bus.subscribe("t", [EventType.PRODUCTION_COMPLETED], lambda e: completed.append(e))
        bus.subscribe("t2", [EventType.OUTLINE_READY], lambda e: outlines.append(e))

        bus.publish(EventType.TOPIC_SELECTED, {
            "topic_id": "it1",
            "keyword": "时间管理",
            "S_topic": 0.9,
            "content_type": "image_text",
            "platform": "xiaohongshu",
            "page_count": 5,
            "auto_confirm_outline": True,
        }, source="test")

        assert len(outlines) == 1
        assert outlines[0].payload["content_type"] == "image_text"
        assert len(completed) == 1
        payload = completed[0].payload
        assert payload["content_type"] == "image_text"
        assert payload["success"] is True
        export = payload["export"]
        assert export["content_type"] == "image_text"
        assert 3 <= len(export["pages"]) <= 15
        assert export["pages"][0]["role"] == "cover"
        assert isinstance(agent.current_project, ImageTextProject)
        assert agent.current_project.style_anchor_url
        assert agent.current_project.cover_ready()

    def test_outline_await_without_auto_confirm(self, agent, bus):
        agent.start()
        completed = []
        bus.subscribe("t", [EventType.PRODUCTION_COMPLETED], lambda e: completed.append(e))

        bus.publish(EventType.TOPIC_SELECTED, {
            "topic_id": "it2",
            "keyword": "护肤",
            "S_topic": 0.9,
            "content_type": "image_text",
            "auto_confirm_outline": False,
        }, source="test")

        assert len(completed) == 0
        proj = agent.current_project
        assert isinstance(proj, ImageTextProject)
        assert proj.production_mode == "draft_pending"
        assert len(proj.outline) >= 3

    def test_retake_page_keeps_style(self, agent):
        from app.event_bus import Event
        from app.agents.produce.router import UserIntent, ParsedParams

        intent = UserIntent(
            content_type="image_text",
            parsed_params=ParsedParams(topic="健身"),
        )
        event = Event(
            type=EventType.TOPIC_SELECTED,
            payload={
                "topic_id": "it3",
                "keyword": "健身",
                "S_topic": 0.9,
                "content_type": "image_text",
                "page_count": 4,
                "auto_confirm_outline": True,
            },
            source="test",
        )
        proj = agent._run_image_text_sop(event, intent)
        assert proj.style_anchor_url
        page_id = proj.outline[1].page_id
        asset = agent.retake_page(proj, page_id, new_prompt="new angle", keep_style=True)
        assert asset.status == "ready"
        assert "anchor=1" in (asset.image_url or "")
        assert proj.assets[page_id].image_url == asset.image_url

    def test_retake_requires_style_anchor(self, agent):
        proj = ImageTextProject(
            project_id="bare",
            outline=[],
            style_anchor_url=None,
        )
        from app.production.image_text_project import PageOutline
        proj.outline = [PageOutline(page_id="p0", role=PageRole.COVER, order=0)]
        with pytest.raises(ValueError, match="style_anchor"):
            agent.retake_page(proj, "p0", keep_style=True)

    def test_page_count_clamped(self, agent):
        from app.event_bus import Event
        from app.agents.produce.router import UserIntent, ParsedParams

        intent = UserIntent(
            content_type="image_text",
            parsed_params=ParsedParams(topic="旅行"),
        )
        event = Event(
            type=EventType.TOPIC_SELECTED,
            payload={
                "topic_id": "it4",
                "keyword": "旅行",
                "content_type": "image_text",
                "page_count": 99,
                "auto_confirm_outline": True,
            },
            source="test",
        )
        proj = agent._run_image_text_sop(event, intent)
        assert proj.page_count == 15
        assert len(proj.outline) <= 15


class TestCopySOP:
    def test_copy_pipeline_completes(self, agent, bus):
        agent.start()
        completed = []
        bus.subscribe("t", [EventType.PRODUCTION_COMPLETED], lambda e: completed.append(e))

        bus.publish(EventType.TOPIC_SELECTED, {
            "topic_id": "cp1",
            "keyword": "早起习惯",
            "S_topic": 0.88,
            "content_type": "text",
            "platform": "xiaohongshu",
        }, source="test")

        assert len(completed) == 1
        payload = completed[0].payload
        assert payload["content_type"] == "text"
        assert payload["success"] is True
        export = payload["export"]
        assert export["content_type"] == "text"
        assert export["title"]
        assert len(export["title_variants"]) >= 1
        assert export["content"] or export["caption"]
        assert isinstance(agent.current_project, CopyProject)

    def test_copy_compliance_blocked_on_banned_term(self, agent, bus):
        """注入会产出违禁词的 script_generator"""

        class BadScript:
            def generate_script(self, task):
                # 必须 >20 字，否则 _c2_generate_body 会走默认安全文案
                return (
                    "很多人都在找捷径，这个方法包治百病，"
                    "只要坚持一周就能看到神奇变化，人人都该试一试。"
                )

        agent.script_generator = BadScript()
        agent.start()
        blocked = []
        completed = []
        failed = []
        bus.subscribe("b", [EventType.COMPLIANCE_BLOCKED], lambda e: blocked.append(e))
        bus.subscribe("c", [EventType.PRODUCTION_COMPLETED], lambda e: completed.append(e))
        bus.subscribe("f", [EventType.PRODUCTION_FAILED], lambda e: failed.append(e))

        bus.publish(EventType.TOPIC_SELECTED, {
            "topic_id": "cp2",
            "keyword": "健康",
            "S_topic": 0.9,
            "content_type": "text",
            "platform": "xiaohongshu",
        }, source="test")

        assert len(blocked) >= 1
        assert len(completed) == 0
        assert any(e.payload.get("reason") == "compliance_blocked" for e in failed)

    def test_copy_render_cards_optional(self, agent, bus):
        agent.start()
        cards = []
        bus.subscribe("c", [EventType.COPY_CARD_RENDERED], lambda e: cards.append(e))

        bus.publish(EventType.TOPIC_SELECTED, {
            "topic_id": "cp3",
            "keyword": "阅读",
            "S_topic": 0.9,
            "content_type": "text",
            "render_cards": True,
        }, source="test")

        assert len(cards) == 1
        assert agent.current_project.card_pages
        assert len(agent.current_project.card_pages) >= 1


class TestContentTypeRouting:
    def test_legacy_without_content_type_still_legacy(self, bus):
        config = {
            "templates": [{
                "name": "AI工具教程_标准",
                "enabled": True,
                "render_engine": "hybrid",
                "duration_range": {"min": 25, "max": 34},
                "structure": ["hook", "opening", "demonstration", "result", "cta"],
            }],
        }
        agent = ProduceAgent(
            config=config,
            compliance_filter=LENIENT_COMPLIANCE,
            bus=bus,
        )
        agent.start()
        completed = []
        bus.subscribe("t", [EventType.PRODUCTION_COMPLETED], lambda e: completed.append(e))
        bus.publish(EventType.TOPIC_SELECTED, {
            "topic_id": "leg1",
            "keyword": "AI工具教程",
            "S_topic": 0.9,
        }, source="test")
        assert len(completed) == 1
        assert "template" in completed[0].payload

    def test_explicit_video_audio_driven(self, bus):
        agent = ProduceAgent(
            config={},
            compliance_filter=LENIENT_COMPLIANCE,
            bus=bus,
        )
        agent.start()
        completed = []
        bus.subscribe("t", [EventType.PRODUCTION_COMPLETED], lambda e: completed.append(e))
        bus.publish(EventType.TOPIC_SELECTED, {
            "topic_id": "v1",
            "keyword": "AI绘画教程",
            "S_topic": 0.9,
            "content_type": "video",
            "audio_driven": True,
        }, source="test")
        assert len(completed) == 1
        assert completed[0].payload.get("audio_driven") is True
