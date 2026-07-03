"""v5 Agent 注入集成测试 — ProfileEngine/PowerHandoverFSM/ContentTypeRouter 注入五大 Agent"""

import pytest
from unittest.mock import MagicMock

from app.agents.topic_agent import TopicAgent
from app.agents.produce_agent import ProduceAgent
from app.agents.review_agent import ReviewAgent
from app.agents.schedule_agent import ScheduleAgent
from app.agents.knowledge_agent import KnowledgeAgent
from app.event_bus import EventBus, EventType
from app.services.profile_engine import ProfileEngine, PreferenceVector
from app.services.power_handover import PowerHandoverFSM, ProductionMode
from app.services.content_type_router import ContentTypeRouter, ContentType
from app.production.video_project import VideoProject, Timeline


# ============== Fixtures ==============

@pytest.fixture(autouse=True)
def reset_bus():
    EventBus.reset_instance()
    yield
    EventBus.reset_instance()


@pytest.fixture
def bus():
    return EventBus.get_instance()


class MockMemoryManager:
    """最小 mock，ProfileEngine 依赖"""
    def get_long_term(self, user_id, memory_type):
        return []
    def save_long_term(self, **kwargs):
        pass
    def search_semantic(self, **kwargs):
        return []


class TestTopicAgentV5Injection:
    """TopicAgent + ProfileEngine 偏好渗透"""

    def test_profile_engine_injected(self):
        engine = ProfileEngine(memory_manager=MockMemoryManager())
        agent = TopicAgent(config={}, profile_engine=engine)
        assert agent.profile_engine is engine

    def test_profile_engine_none_by_default(self):
        agent = TopicAgent(config={})
        assert agent.profile_engine is None

    def test_topic_selected_carries_profile_context(self, bus):
        engine = ProfileEngine(memory_manager=MockMemoryManager())
        agent = TopicAgent(config={}, profile_engine=engine, bus=bus)
        agent.start()

        received = []
        bus.subscribe("test", [EventType.TOPIC_SELECTED],
                      lambda e: received.append(e))

        bus.publish(EventType.DATA_COLLECTED, {
            "topics": [{
                "keyword": "AI绘画入门",
                "topic_id": "t1",
                "H_history": 0.8,
                "T_match": 0.7,
                "U_fit": 0.6,
                "R_hot_data": {"R_search": 0.8, "R_recommend": 0.7, "R_growth": 0.6},
                "user_id": "u1",
            }]
        }, source="test")

        assert len(received) == 1
        # profile_context 必须存在（即使偏好为空）
        assert "profile_context" in received[0].payload


class TestProduceAgentV5Injection:
    """ProduceAgent + PowerHandoverFSM + ContentTypeRouter + VideoProject"""

    def test_v5_components_injected(self):
        engine = ProfileEngine(memory_manager=MockMemoryManager())
        handover = PowerHandoverFSM()
        router = ContentTypeRouter()
        agent = ProduceAgent(
            config={},
            power_handover=handover,
            content_type_router=router,
            profile_engine=engine,
        )
        assert agent.power_handover is handover
        assert agent.content_type_router is router
        assert agent.profile_engine is engine

    def test_v5_components_default_instantiated(self):
        agent = ProduceAgent(config={})
        assert isinstance(agent.power_handover, PowerHandoverFSM)
        assert isinstance(agent.content_type_router, ContentTypeRouter)
        assert isinstance(agent.profile_engine, ProfileEngine)

    def test_current_project_initialized_none(self):
        agent = ProduceAgent(config={})
        assert agent.current_project is None

    def test_audio_driven_event_triggers_v5_pipeline(self, bus):
        """带 content_type=video + audio_driven 的 payload 走 v5 管线"""
        agent = ProduceAgent(config={}, bus=bus)
        agent.start()

        received = []
        bus.subscribe("test", [EventType.PRODUCTION_COMPLETED],
                      lambda e: received.append(e))

        bus.publish(EventType.TOPIC_SELECTED, {
            "topic_id": "t1",
            "keyword": "AI绘画教程",
            "S_topic": 0.85,
            "dimensions": {},
            "content_type": "video",
            "audio_driven": True,
            "rhythm": "fast",
        }, source="test")

        assert len(received) == 1
        payload = received[0].payload
        # v5 管线返回 audio_driven=True
        assert payload.get("audio_driven") is True
        assert payload.get("render_engine") == "audio_driven_v5"

    def test_legacy_event_triggers_legacy_pipeline(self, bus):
        """无 content_type/audio_driven 的 payload 走 legacy 管线"""
        # ProduceAgent legacy 管线需要 templates config
        config = {
            "templates": [
                {
                    "name": "AI工具教程_标准",
                    "enabled": True,
                    "render_engine": "hybrid",
                    "duration_range": {"min": 25, "max": 34},
                    "structure": ["hook", "opening", "demonstration", "result", "cta"],
                },
            ]
        }
        agent = ProduceAgent(config=config, bus=bus)
        agent.start()

        received = []
        bus.subscribe("test", [EventType.PRODUCTION_COMPLETED],
                      lambda e: received.append(e))

        bus.publish(EventType.TOPIC_SELECTED, {
            "topic_id": "t2",
            "keyword": "AI工具教程",
            "S_topic": 0.85,
            "dimensions": {},
        }, source="test")

        assert len(received) == 1
        payload = received[0].payload
        # legacy 管线返回 template 字段
        assert "template" in payload


class TestReviewAgentV5Injection:
    """ReviewAgent + ProfileEngine 偏好反馈"""

    def test_profile_engine_injected(self):
        engine = ProfileEngine(memory_manager=MockMemoryManager())
        agent = ReviewAgent(config={}, profile_engine=engine)
        assert agent.profile_engine is engine

    def test_profile_engine_none_by_default(self):
        agent = ReviewAgent(config={})
        assert agent.profile_engine is None

    def test_review_writes_profile_feedback(self, bus):
        """复盘 excellent 级别内容应触发 ProfileEngine 写入"""
        engine = ProfileEngine(memory_manager=MockMemoryManager())
        # Mock update_from_feedback 来验证调用
        engine.update_from_feedback = MagicMock()
        agent = ReviewAgent(config={}, profile_engine=engine, bus=bus)
        agent.start()

        bus.publish(EventType.CONTENT_PUBLISHED, {
            "topic_id": "t1",
            "keyword": "AI绘画",
            "metrics": {"views": 50000, "likes": 2000, "shares": 500},
            "user_id": "u1",
            "style": "minimalist",
        }, source="test")

        # update_from_feedback 应被调用
        engine.update_from_feedback.assert_called_once()
        call_kwargs = engine.update_from_feedback.call_args[1]
        assert call_kwargs["user_id"] == "u1"
        assert call_kwargs["topic_id"] == "t1"
        assert call_kwargs["level"] in ("excellent", "good", "average", "poor")


class TestScheduleAgentV5Compat:
    """ScheduleAgent 无需 v5 注入，但应兼容 v5 事件"""

    def test_schedule_agent_ignores_v5_events(self, bus):
        agent = ScheduleAgent(markets_config={}, bus=bus)
        agent.start()
        # 发布 v5 事件，ScheduleAgent 不应崩溃
        bus.publish(EventType.POWER_HANDOVER, {"state": "draft_pending"}, source="test")
        bus.publish(EventType.AUDIO_SYNCED, {"topic_id": "t1"}, source="test")
        # 无异常即通过


class TestKnowledgeAgentV5Compat:
    """KnowledgeAgent 无需 v5 注入，但应兼容 v5 事件"""

    def test_knowledge_agent_ignores_v5_events(self, bus):
        agent = KnowledgeAgent(config={}, bus=bus)
        agent.start()
        # 发布 v5 事件，KnowledgeAgent 不应崩溃
        bus.publish(EventType.USER_STAGE_DETERMINED, {"stage": 1}, source="test")
        bus.publish(EventType.CONTEXT_INJECTED, {"user_id": "u1"}, source="test")
        # 无异常即通过


class TestVideoProjectIntegration:
    """VideoProject 与 ProduceAgent 集成"""

    def test_video_project_creation(self):
        project = VideoProject(project_id="p1")
        assert project.project_id == "p1"
        assert isinstance(project.timeline, Timeline)
        assert len(project.audio_segments) == 0

    def test_video_project_add_audio_segment(self):
        from app.production.video_project import AudioSegment
        project = VideoProject(project_id="p1")
        seg = AudioSegment(scene_id="s1", text="开场白", duration_sec=30.0,
                           start_sec=0.0, end_sec=30.0)
        project.add_audio_segment(seg)
        assert len(project.audio_segments) == 1
        assert project.audio_segments[0].duration_sec == 30.0
