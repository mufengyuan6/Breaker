"""端到端集成测试 — 串联 Topic→Produce→Schedule→Review 全链路

通过真实 EventBus 单例，加载真实配置文件，验证：
- DATA_COLLECTED → TOPIC_SELECTED → PRODUCTION_COMPLETED → CONTENT_PUBLISHED → REVIEW_COMPLETED
- 事件 payload 在链路中正确传递（topic_id / market / platform 等）
- 外部依赖（视频后端 / 发布客户端）通过 Mock 注入，无网络调用
"""
import os
import yaml
import pytest

from app.event_bus import EventBus, EventType, Event
from app.agents.topic_agent import TopicAgent
from app.agents.produce_agent import ProduceAgent, MockVideoBackend
from app.agents.schedule_agent import ScheduleAgent, MockPublishingClient
from app.agents.review_agent import ReviewAgent
from app.overseas.compliance import ComplianceFilter

CONFIG_DIR = os.path.join(os.path.dirname(__file__), "..", "configs")

# 宽松合规过滤器：已知市场都不强制 AI 标识，仅命中 dress/religion/profanity/未知市场才拦截。
# 让正常海外选题顺利生产，同时保留 fail-closed（未知市场仍拒绝）。
LENIENT_COMPLIANCE = ComplianceFilter(config={
    "ai_label_required": {
        "tiktok": False, "youtube": False, "us": False,
        "eu": False, "gulf": False, "sea": False, "india": False,
    },
})


def load_config(name: str) -> dict:
    with open(os.path.join(CONFIG_DIR, name), encoding="utf-8") as f:
        return yaml.safe_load(f)


@pytest.fixture(autouse=True)
def reset_bus():
    EventBus.reset_instance()
    yield
    EventBus.reset_instance()


@pytest.fixture
def configs() -> dict:
    return {
        "topic": load_config("topic_scoring.yaml"),
        "templates": load_config("templates.yaml"),
        "markets": load_config("markets.yaml"),
        "review": load_config("review_weights.yaml"),
    }


def _make_spy(events: list, et: EventType):
    def spy(event: Event):
        events.append((et, event.payload))
    return spy


@pytest.fixture
def pipeline(configs):
    bus = EventBus.get_instance()
    # 启用 tiktok 平台（markets.yaml 默认 enabled:false，仅供测试验证平台透传）
    configs["markets"]["overseas"]["tiktok"]["enabled"] = True
    # 注意: tiktok 的 golden_hours 嵌套在子市场 markets[].golden_hours 下,
    # ScheduleAgent 现已支持按 market(region) 读取对应子市场时段(见 3b 修复)
    topic_agent = TopicAgent(config=configs["topic"], bus=bus)
    produce_agent = ProduceAgent(config=configs["templates"], backend=MockVideoBackend(),
                                  compliance_filter=LENIENT_COMPLIANCE, bus=bus)
    schedule_agent = ScheduleAgent(markets_config=configs["markets"], client=MockPublishingClient(), bus=bus)
    review_agent = ReviewAgent(config=configs["review"], bus=bus)

    # 全事件 spy
    events: list = []
    for et in EventType:
        bus.subscribe("spy", [et], _make_spy(events, et))

    topic_agent.start()
    produce_agent.start()
    schedule_agent.start()
    review_agent.start()

    return {
        "bus": bus,
        "topic_agent": topic_agent,
        "produce_agent": produce_agent,
        "schedule_agent": schedule_agent,
        "review_agent": review_agent,
        "events": events,
    }


def _high_score_topic(topic_id: str, keyword: str, market: str = "cn",
                      platform: str = "douyin", description: str = "") -> dict:
    """构造一个高评分选题（S_topic 必过阈值）"""
    return {
        "keyword": keyword,
        "topic_id": topic_id,
        "H_history": 0.9,
        "R_hot": 0.9,
        "T_match": 0.9,
        "U_fit": 0.9,
        "market": market,
        "platform": platform,
        "description": description,
        "penalties": [],
    }


def test_full_pipeline_domestic(pipeline):
    """国内抖音链路：完整跑通四阶段"""
    bus = pipeline["bus"]
    events = pipeline["events"]

    bus.publish(EventType.DATA_COLLECTED, {
        "topics": [_high_score_topic("T001", "AI绘画教程", "cn")],
    })

    # 事件序列应包含所有关键阶段
    event_types = [et for et, _ in events]
    assert EventType.DATA_COLLECTED in event_types
    assert EventType.TOPIC_SELECTED in event_types
    assert EventType.PRODUCTION_COMPLETED in event_types
    assert EventType.CONTENT_PUBLISHED in event_types
    assert EventType.REVIEW_COMPLETED in event_types

    # 顺序正确
    assert event_types.index(EventType.TOPIC_SELECTED) < event_types.index(EventType.PRODUCTION_COMPLETED)
    assert event_types.index(EventType.PRODUCTION_COMPLETED) < event_types.index(EventType.CONTENT_PUBLISHED)
    assert event_types.index(EventType.CONTENT_PUBLISHED) < event_types.index(EventType.REVIEW_COMPLETED)


def test_pipeline_payload_propagation(pipeline):
    """验证 topic_id / market / platform 在链路中正确传递"""
    bus = pipeline["bus"]
    events = pipeline["events"]

    bus.publish(EventType.DATA_COLLECTED, {
        "topics": [_high_score_topic("T_PROP", "AI工具教程", "cn")],
    })

    topic_selected = next(e for et, e in events if et == EventType.TOPIC_SELECTED)
    production = next(e for et, e in events if et == EventType.PRODUCTION_COMPLETED)
    published = next(e for et, e in events if et == EventType.CONTENT_PUBLISHED)
    review = next(e for et, e in events if et == EventType.REVIEW_COMPLETED)

    # topic_id 贯穿全链路
    assert topic_selected["topic_id"] == "T_PROP"
    assert production["topic_id"] == "T_PROP"
    assert published["topic_id"] == "T_PROP"
    assert review["topic_id"] == "T_PROP"

    # market 传递
    assert topic_selected.get("market") == "cn"
    assert production.get("market") == "cn"

    # 生产成功 → 排期平台为 douyin（默认）
    assert production["success"] is True
    assert published["platform"] == "douyin"
    assert published["market"] == "cn"
    assert published["publish_success"] is True

    # ReviewAgent 给出了综合分
    assert "overall_score" in review
    assert isinstance(review["overall_score"], (int, float))


def test_pipeline_low_score_topic_skipped(pipeline):
    """低分选题不应进入生产阶段"""
    bus = pipeline["bus"]
    events = pipeline["events"]

    low_topic = {
        "keyword": "冷门话题",
        "topic_id": "T_LOW",
        "H_history": 0.1,
        "R_hot": 0.1,
        "T_match": 0.1,
        "U_fit": 0.1,
        "market": "cn",
        "penalties": [],
    }
    bus.publish(EventType.DATA_COLLECTED, {"topics": [low_topic]})

    event_types = [et for et, _ in events]
    assert EventType.TOPIC_SELECTED not in event_types
    assert EventType.PRODUCTION_COMPLETED not in event_types


def test_pipeline_multiple_topics(pipeline):
    """批量选题：每个过阈值的 topic 都跑完整链路"""
    bus = pipeline["bus"]
    events = pipeline["events"]

    bus.publish(EventType.DATA_COLLECTED, {
        "topics": [
            _high_score_topic("T_A", "AI绘画", "cn"),
            _high_score_topic("T_B", "AI写作", "cn"),
            {
                "keyword": "冷门",
                "topic_id": "T_C",
                "H_history": 0.1, "R_hot": 0.1, "T_match": 0.1, "U_fit": 0.1,
                "market": "cn", "penalties": [],
            },
        ],
    })

    productions = [e for et, e in events if et == EventType.PRODUCTION_COMPLETED]
    published = [e for et, e in events if et == EventType.CONTENT_PUBLISHED]
    reviews = [e for et, e in events if et == EventType.REVIEW_COMPLETED]

    # 2 个过阈值 + 1 个不过 → 2 条生产/发布/复盘
    assert len(productions) == 2
    assert len(published) == 2
    assert len(reviews) == 2
    produced_ids = {e["topic_id"] for e in productions}
    assert produced_ids == {"T_A", "T_B"}


def test_pipeline_overseas_market(pipeline):
    """海外市场（tiktok）链路：platform 正确透传，不再错排 douyin（grill-me Q2 修复）"""
    bus = pipeline["bus"]
    events = pipeline["events"]

    bus.publish(EventType.DATA_COLLECTED, {
        "topics": [_high_score_topic("T_OS", "AI tutorial", "us", platform="tiktok")],
    })

    topic_selected = next(e for et, e in events if et == EventType.TOPIC_SELECTED)
    assert topic_selected.get("market") == "us"
    assert topic_selected.get("platform") == "tiktok"
    # 生产阶段收到 market=us 且透传 platform=tiktok
    production = next(e for et, e in events if et == EventType.PRODUCTION_COMPLETED)
    assert production.get("market") == "us"
    assert production.get("platform") == "tiktok"
    # 排期阶段平台应为 tiktok（不再静默回退 douyin）
    published = next(e for et, e in events if et == EventType.CONTENT_PUBLISHED)
    assert published["platform"] == "tiktok"
    assert published["market"] == "us"


def test_pipeline_overseas_compliance_blocked(pipeline):
    """海外内容命中着装禁忌词 → 被合规闸门拦截，不产生 PRODUCTION_COMPLETED（grill-me Q1 修复）"""
    bus = pipeline["bus"]
    events = pipeline["events"]

    # sea 市场（markets.yaml 与 ComplianceFilter 均含 sea）+ 描述含 bikini → 命中默认着装 blocklist
    bus.publish(EventType.DATA_COLLECTED, {
        "topics": [_high_score_topic(
            "T_BLK", "summer fashion", "sea", platform="tiktok",
            description="wear a bikini to the beach",
        )],
    })

    event_types = [et for et, _ in events]
    assert EventType.PRODUCTION_FAILED in event_types
    assert EventType.PRODUCTION_COMPLETED not in event_types
    assert EventType.CONTENT_PUBLISHED not in event_types

    failed = next(e for et, e in events if et == EventType.PRODUCTION_FAILED)
    assert failed["reason"] == "compliance"
    assert failed["market"] == "sea"
    assert failed["platform"] == "tiktok"
