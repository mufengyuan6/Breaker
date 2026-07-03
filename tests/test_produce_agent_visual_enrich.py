"""ProduceAgent 图文 SOP 视觉增强接入冒烟测试（v5.1a）。

验证 _run_image_text_sop 在 IT-2 之后自动用 IllustrationEngine / VisualToolbox
增强 CONTENT / COVER 页的 visual_prompt，且开关可关闭、不影响 SOP 完成。
"""
import pytest

from app.agents.produce_agent import ProduceAgent
from app.agents.produce.router import UserIntent, ParsedParams
from app.event_bus import EventBus, Event, EventType
from app.harness.copy_compliance import CopyComplianceGuard
from app.overseas.compliance import ComplianceFilter
from app.production.image_text_project import PageRole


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


def _make_agent(bus):
    a = ProduceAgent(config={"templates": []}, compliance_filter=LENIENT_COMPLIANCE, bus=bus)
    a.compliance_guard = CopyComplianceGuard(lexicon={
        "categories": {"ad_absolute": ["国家级"], "medical_beauty": ["包治", "根治"],
                       "finance_promise": ["稳赚", "保本"]},
        "platforms": {"xiaohongshu": {"max_title_chars": 40, "max_body_chars": 5000,
                                       "require_no_external_contact": True}},
    })
    return a


def _run(agent, keyword="AI工具", page_count=5):
    intent = UserIntent(content_type="image_text", parsed_params=ParsedParams(topic=keyword))
    event = Event(type=EventType.TOPIC_SELECTED, payload={
        "topic_id": "it_enrich",
        "keyword": keyword,
        "content_type": "image_text",
        "page_count": page_count,
        "auto_confirm_outline": True,
    }, source="test")
    return agent._run_image_text_sop(event, intent)


def test_content_and_cover_prompts_enriched(bus):
    agent = _make_agent(bus)
    proj = _run(agent)
    assert proj is not None
    for page in proj.outline:
        if page.role == PageRole.CONTENT:
            assert "小黑" in page.visual_prompt or "16:9" in page.visual_prompt
        elif page.role == PageRole.COVER:
            assert "cover image" in page.visual_prompt.lower()


def test_switches_disable_enrichment(bus):
    agent = _make_agent(bus)
    agent._illustration_enabled = False
    agent._cover_enabled = False
    proj = _run(agent)
    # 关闭后 CONTENT 页应回到通用占位（不含观点配图特征）
    content = next(p for p in proj.outline if p.role == PageRole.CONTENT)
    assert "小黑" not in content.visual_prompt
    cover = next(p for p in proj.outline if p.role == PageRole.COVER)
    assert "cover image" not in cover.visual_prompt.lower()


def test_pipeline_still_completes_with_enrichment(bus):
    agent = _make_agent(bus)
    proj = _run(agent)
    # 增强不影响 SOP 完成与资产生成
    assert proj.style_anchor_url
    assert proj.all_pages_ready()
