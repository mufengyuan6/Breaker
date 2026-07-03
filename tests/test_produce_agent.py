"""ProduceAgent 测试 — TDD Red 阶段

覆盖:
- 模板匹配逻辑（关键词/类别/默认回退）
- 视频后端抽象（API/GPU/Mock）
- Harness 规则检查集成
- PRODUCTION_COMPLETED 事件发布
- 混合渲染引擎选择
- 海外市场适配
- 错误处理与 fallback
"""
import pytest
from unittest.mock import MagicMock, patch
from app.event_bus import EventBus, EventType, Event
from app.agents.produce_agent import (
    ProduceAgent, ProductionTask, VideoBackend, VideoResult,
    MockVideoBackend, RenderEngine, _infer_category_from_keyword,
)
from app.production.template_engine import TemplateEngine
from app.overseas.compliance import ComplianceFilter


# 宽松合规过滤器：所有已知市场都不强制 AI 标识，仅命中 dress/religion/profanity/未知市场才拦截。
# 用于让正常海外选题能顺利生产，同时保留 fail-closed（未知市场仍拒绝）。
LENIENT_COMPLIANCE = ComplianceFilter(config={
    "ai_label_required": {
        "tiktok": False, "youtube": False, "us": False,
        "eu": False, "gulf": False, "sea": False, "india": False,
    },
})


# ============== Fixtures ==============

@pytest.fixture(autouse=True)
def reset_bus():
    """每个测试前后重置 EventBus"""
    EventBus.reset_instance()
    yield
    EventBus.reset_instance()


@pytest.fixture
def bus():
    return EventBus.get_instance()


@pytest.fixture
def templates_config():
    """简化版 templates.yaml 配置"""
    return {
        "templates": [
            {
                "name": "AI工具教程_标准",
                "enabled": True,
                "render_engine": "hybrid",
                "duration_range": {"min": 25, "max": 34},
                "structure": ["hook", "opening", "demonstration", "result", "cta"],
            },
            {
                "name": "AI工具教程_短",
                "enabled": True,
                "render_engine": "video_generator",
                "duration_range": {"min": 15, "max": 21},
                "structure": ["hook", "demonstration", "cta"],
            },
            {
                "name": "观点分析_标准",
                "enabled": True,
                "render_engine": "hybrid",
                "duration_range": {"min": 21, "max": 34},
                "structure": ["hook", "point", "evidence_1", "evidence_2", "cta"],
            },
            {
                "name": "工具对比_InfoGraph",
                "enabled": True,
                "render_engine": "remotion",
                "duration_range": {"min": 20, "max": 30},
                "structure": ["hook", "comparison", "winner", "cta"],
            },
            {
                "name": "热点解读_标准",
                "enabled": True,
                "render_engine": "video_generator",
                "duration_range": {"min": 21, "max": 34},
                "structure": ["hook", "what", "why", "impact", "cta"],
            },
            {
                "name": "数据故事_标准",
                "enabled": True,
                "render_engine": "hybrid",
                "duration_range": {"min": 15, "max": 30},
                "structure": ["hook", "highlight", "insight", "cta"],
            },
        ],
        "overseas": {
            "tiktok": {"default_template": "AI工具教程_标准"},
            "youtube": {"default_template": "AI工具教程_标准"},
        },
        "render_engine_mapping": {
            "remotion": ["工具对比_InfoGraph"],
            "hybrid": ["AI工具教程_标准", "观点分析_标准", "数据故事_标准"],
            "video_generator": ["AI工具教程_短", "热点解读_标准"],
        },
    }


@pytest.fixture
def mock_backend():
    return MockVideoBackend()


@pytest.fixture
def agent(bus, templates_config, mock_backend):
    return ProduceAgent(
        config=templates_config,
        backend=mock_backend,
        compliance_filter=LENIENT_COMPLIANCE,
        bus=bus,
    )


# ============== VideoResult ==============

class TestVideoResult:
    def test_video_result_creation(self):
        r = VideoResult(success=True, output_path="/tmp/video.mp4",
                        duration=30.0, metadata={"fps": 30})
        assert r.success
        assert r.output_path == "/tmp/video.mp4"
        assert r.duration == 30.0

    def test_video_result_failure(self):
        r = VideoResult(success=False, error="render failed")
        assert not r.success
        assert r.error == "render failed"

    def test_video_result_defaults(self):
        r = VideoResult(success=True, output_path="/tmp/out.mp4")
        assert r.duration == 0.0
        assert r.metadata == {}


# ============== MockVideoBackend ==============

class TestMockVideoBackend:
    def test_generate_returns_success(self):
        backend = MockVideoBackend()
        result = backend.generate({
            "template": "AI工具教程_标准",
            "keyword": "AI绘画",
        })
        assert result.success
        assert result.output_path.endswith(".mp4")
        assert result.duration > 0

    def test_generate_with_custom_duration(self):
        backend = MockVideoBackend()
        result = backend.generate({
            "template": "AI工具教程_标准",
            "keyword": "AI绘画",
            "target_duration": 25,
        })
        assert result.duration == 25

    def test_generate_failure_mode(self):
        backend = MockVideoBackend(should_fail=True)
        result = backend.generate({})
        assert not result.success
        assert result.error


# ============== TemplateEngine (via ProduceAgent) ==============

class TestTemplateEngine:
    def test_match_by_keyword_ai_tool(self, templates_config):
        engine = TemplateEngine(templates_config)
        category = _infer_category_from_keyword("AI工具教程视频制作")
        result = engine.match_template(category=category, duration=30.0)
        assert result.template.name in ("AI工具教程_标准", "AI工具教程_短")

    def test_match_by_keyword_analysis(self, templates_config):
        engine = TemplateEngine(templates_config)
        category = _infer_category_from_keyword("观点分析深度解读")
        result = engine.match_template(category=category, duration=30.0)
        assert result.template.name == "观点分析_标准"

    def test_match_by_keyword_hot_topic(self, templates_config):
        engine = TemplateEngine(templates_config)
        category = _infer_category_from_keyword("热点解读最新动态")
        result = engine.match_template(category=category, duration=30.0)
        assert result.template.name == "热点解读_标准"

    def test_match_by_keyword_data(self, templates_config):
        engine = TemplateEngine(templates_config)
        category = _infer_category_from_keyword("数据故事报告")
        result = engine.match_template(category=category, duration=30.0)
        # "数据" 类目映射到 ["数据故事_标准", "工具对比_InfoGraph"]
        assert result.template.name in ("数据故事_标准", "工具对比_InfoGraph")

    def test_match_by_keyword_comparison(self, templates_config):
        engine = TemplateEngine(templates_config)
        category = _infer_category_from_keyword("工具对比评测")
        result = engine.match_template(category=category, duration=30.0)
        assert result.template.name == "工具对比_InfoGraph"

    def test_match_fallback_to_default(self, templates_config):
        engine = TemplateEngine(templates_config)
        category = _infer_category_from_keyword("无法匹配的关键词xyz")
        result = engine.match_template(category=category, duration=30.0)
        # 默认回退到某个模板
        assert result is not None
        assert result.template is not None

    def test_match_overseas_tiktok(self, templates_config):
        engine = TemplateEngine(templates_config)
        result = engine.match_template(category="", duration=30.0, is_overseas=True)
        assert result.template.name == "AI工具教程_标准"

    def test_match_with_category_hint(self, templates_config):
        """通过类别提示匹配模板"""
        engine = TemplateEngine(templates_config)
        result = engine.match_template(category="对比", duration=30.0)
        assert result.template.name == "工具对比_InfoGraph"

    def test_render_engine_type(self, templates_config):
        engine = TemplateEngine(templates_config)
        category = _infer_category_from_keyword("工具对比评测")
        result = engine.match_template(category=category, duration=30.0)
        assert result.template.render_engine == "remotion"


# ============== RenderEngine Enum ==============

class TestRenderEngine:
    def test_enum_values(self):
        assert RenderEngine.VIDEO_GENERATOR.value == "video_generator"
        assert RenderEngine.REMOTION.value == "remotion"
        assert RenderEngine.HYBRID.value == "hybrid"

    def test_from_string(self):
        assert RenderEngine.from_string("remotion") == RenderEngine.REMOTION
        assert RenderEngine.from_string("video_generator") == RenderEngine.VIDEO_GENERATOR
        assert RenderEngine.from_string("hybrid") == RenderEngine.HYBRID

    def test_from_string_invalid(self):
        assert RenderEngine.from_string("unknown") == RenderEngine.VIDEO_GENERATOR


# ============== ProduceAgent ==============

class TestProduceAgent:
    def test_agent_id(self, agent):
        assert agent.agent_id == "produce_agent"

    def test_subscribed_events(self, agent):
        assert EventType.TOPIC_SELECTED in agent.subscribed_events

    def test_handle_topic_selected_event(self, agent, bus):
        """收到 TOPIC_SELECTED → 应产生 PRODUCTION_COMPLETED"""
        results = []
        bus.subscribe("test_listener", [EventType.PRODUCTION_COMPLETED],
                      lambda e: results.append(e))

        agent.start()
        bus.publish(EventType.TOPIC_SELECTED, {
            "topic_id": "t1",
            "keyword": "AI工具教程入门",
            "S_topic": 0.85,
            "dimensions": {"H_history": 0.7, "R_hot": 0.8, "T_match": 0.6, "U_fit": 0.5, "S_search": 0.9},
        }, source="test")

        assert len(results) >= 1
        event = results[0]
        assert event.payload["topic_id"] == "t1"
        assert "template" in event.payload
        assert "output_path" in event.payload

    def test_handle_event_publishes_video_result(self, agent, bus):
        """PRODUCTION_COMPLETED payload 包含视频结果"""
        results = []
        bus.subscribe("test", [EventType.PRODUCTION_COMPLETED],
                      lambda e: results.append(e))

        agent.start()
        bus.publish(EventType.TOPIC_SELECTED, {
            "topic_id": "t2",
            "keyword": "观点分析深度",
            "S_topic": 0.75,
            "dimensions": {},
        }, source="test")

        assert len(results) == 1
        payload = results[0].payload
        assert payload["success"] is True
        assert "output_path" in payload

    def test_handle_low_score_topic(self, agent, bus):
        """低分选题不生产"""
        results = []
        bus.subscribe("test", [EventType.PRODUCTION_COMPLETED],
                      lambda e: results.append(e))

        agent.start()
        bus.publish(EventType.TOPIC_SELECTED, {
            "topic_id": "t3",
            "keyword": "低分选题",
            "S_topic": 0.15,
            "dimensions": {},
        }, source="test")

        # 低分选题不会产出视频
        assert len(results) == 0

    def test_backend_failure_handled(self, templates_config, bus):
        """后端生成失败 → PRODUCTION_COMPLETED 里 success=False"""
        failing_backend = MockVideoBackend(should_fail=True)
        agent = ProduceAgent(config=templates_config, backend=failing_backend, bus=bus)

        results = []
        bus.subscribe("test", [EventType.PRODUCTION_COMPLETED],
                      lambda e: results.append(e))

        agent.start()
        bus.publish(EventType.TOPIC_SELECTED, {
            "topic_id": "t4",
            "keyword": "AI工具教程",
            "S_topic": 0.85,
            "dimensions": {},
        }, source="test")

        assert len(results) == 1
        assert results[0].payload["success"] is False

    def test_produce_with_category_hint(self, agent, bus):
        """类别提示→信息图模板"""
        results = []
        bus.subscribe("test", [EventType.PRODUCTION_COMPLETED],
                      lambda e: results.append(e))

        agent.start()
        bus.publish(EventType.TOPIC_SELECTED, {
            "topic_id": "t5",
            "keyword": "工具对比",
            "S_topic": 0.75,
            "dimensions": {},
            "category": "infographic",
        }, source="test")

        assert len(results) == 1
        assert results[0].payload["template"] == "工具对比_InfoGraph"

    def test_produce_with_overseas_market(self, agent, bus):
        """海外市场→海外模板配置"""
        results = []
        bus.subscribe("test", [EventType.PRODUCTION_COMPLETED],
                      lambda e: results.append(e))

        agent.start()
        bus.publish(EventType.TOPIC_SELECTED, {
            "topic_id": "t6",
            "keyword": "随机话题",
            "S_topic": 0.80,
            "dimensions": {},
            "market": "tiktok",
        }, source="test")

        assert len(results) == 1
        # tiktok 默认模板是 AI工具教程_标准
        assert results[0].payload["template"] == "AI工具教程_标准"


class TestProduceComplianceAndPlatform:
    """grill-me Q1+Q2 修复验证：platform 透传 + 海外合规闸门接入"""

    def test_produce_forwards_platform_to_production_completed(self, bus, templates_config, mock_backend):
        """platform 字段应透传到 PRODUCTION_COMPLETED（Q2 修复）"""
        agent = ProduceAgent(config=templates_config, backend=mock_backend,
                              compliance_filter=LENIENT_COMPLIANCE, bus=bus)
        results = []
        bus.subscribe("test", [EventType.PRODUCTION_COMPLETED], lambda e: results.append(e))
        agent.start()
        bus.publish(EventType.TOPIC_SELECTED, {
            "topic_id": "p1", "keyword": "AI工具教程", "S_topic": 0.9,
            "dimensions": {}, "market": "cn", "platform": "douyin",
        }, source="test")
        assert len(results) == 1
        assert results[0].payload["platform"] == "douyin"

    def test_produce_overseas_passes_compliance(self, bus, templates_config, mock_backend):
        """正常海外选题（无敏感词）→ 生产成功（Q1 修复：闸门放行）"""
        agent = ProduceAgent(config=templates_config, backend=mock_backend,
                              compliance_filter=LENIENT_COMPLIANCE, bus=bus)
        completed, failed = [], []
        bus.subscribe("test", [EventType.PRODUCTION_COMPLETED], lambda e: completed.append(e))
        bus.subscribe("test", [EventType.PRODUCTION_FAILED], lambda e: failed.append(e))
        agent.start()
        bus.publish(EventType.TOPIC_SELECTED, {
            "topic_id": "ov1", "keyword": "AI tool tutorial", "S_topic": 0.9,
            "dimensions": {}, "market": "us", "platform": "tiktok",
        }, source="test")
        assert len(completed) == 1
        assert completed[0].payload["platform"] == "tiktok"
        assert completed[0].payload["market"] == "us"
        assert len(failed) == 0

    def test_produce_overseas_compliance_blocked(self, bus, templates_config, mock_backend):
        """海外内容命中着装禁忌词 → 被合规闸门拦截，产生 PRODUCTION_FAILED（Q1 修复）"""
        # gulf 市场不强制 AI 标识，但保留默认着装 blocklist（含 bikini）
        gulf_filter = ComplianceFilter(config={"ai_label_required": {"gulf": False}})
        agent = ProduceAgent(config=templates_config, backend=mock_backend,
                              compliance_filter=gulf_filter, bus=bus)
        completed, failed = [], []
        bus.subscribe("test", [EventType.PRODUCTION_COMPLETED], lambda e: completed.append(e))
        bus.subscribe("test", [EventType.PRODUCTION_FAILED], lambda e: failed.append(e))
        agent.start()
        bus.publish(EventType.TOPIC_SELECTED, {
            "topic_id": "blk1", "keyword": "summer fashion", "S_topic": 0.9,
            "dimensions": {}, "market": "gulf", "platform": "tiktok",
            "description": "wear a bikini to the beach",
        }, source="test")
        assert len(completed) == 0, "合规拦截不应进入生产"
        assert len(failed) == 1
        assert failed[0].payload["reason"] == "compliance"
        assert any("dress" in v.lower() or "着装" in v for v in failed[0].payload["violations"])

    def test_produce_overseas_no_filter_fails_closed(self, bus, templates_config, mock_backend):
        """海外选题但未配置合规过滤器 → fail-closed 直接拦截（防御性，Q1 修复）"""
        agent = ProduceAgent(config=templates_config, backend=mock_backend,
                              compliance_filter=None, bus=bus)
        completed, failed = [], []
        bus.subscribe("test", [EventType.PRODUCTION_COMPLETED], lambda e: completed.append(e))
        bus.subscribe("test", [EventType.PRODUCTION_FAILED], lambda e: failed.append(e))
        agent.start()
        bus.publish(EventType.TOPIC_SELECTED, {
            "topic_id": "nf1", "keyword": "AI tool", "S_topic": 0.9,
            "dimensions": {}, "market": "us", "platform": "tiktok",
        }, source="test")
        assert len(completed) == 0
        assert len(failed) == 1
        assert failed[0].payload["reason"] == "compliance_filter_not_configured"


# ============== ProduceAgent Integration ==============

class TestProduceAgentIntegration:
    def test_full_pipeline_topic_to_production(self, agent, bus):
        """完整流程：TOPIC_SELECTED → 模板匹配 → 生成 → PRODUCTION_COMPLETED"""
        received = []
        bus.subscribe("listener", [EventType.PRODUCTION_COMPLETED],
                      lambda e: received.append(e))

        agent.start()
        bus.publish(EventType.TOPIC_SELECTED, {
            "topic_id": "int1",
            "keyword": "AI工具教程：ChatGPT入门到精通",
            "S_topic": 0.90,
            "dimensions": {
                "H_history": 0.8,
                "R_hot": 0.9,
                "T_match": 0.85,
                "U_fit": 0.7,
                "S_search": 0.95,
            },
        })

        assert len(received) == 1
        payload = received[0].payload
        assert payload["topic_id"] == "int1"
        assert payload["success"] is True
        assert payload["template"] in ("AI工具教程_标准", "AI工具教程_短")
        assert payload["S_topic"] == 0.90

    def test_multiple_topics_sequential(self, agent, bus):
        """多个选题顺序生产"""
        results = []
        bus.subscribe("test", [EventType.PRODUCTION_COMPLETED],
                      lambda e: results.append(e))

        agent.start()
        for i in range(3):
            bus.publish(EventType.TOPIC_SELECTED, {
                "topic_id": f"multi_{i}",
                "keyword": f"AI工具教程第{i}期",
                "S_topic": 0.80,
                "dimensions": {},
            })

        assert len(results) == 3
        topic_ids = {r.payload["topic_id"] for r in results}
        assert topic_ids == {"multi_0", "multi_1", "multi_2"}


# ============== SOP 四阶段测试 ==============

class TestProduceAgentSOP:
    """Design 14: 17步SOP映射为4 Phase"""

    @pytest.fixture
    def bus(self):
        return EventBus()

    @pytest.fixture
    def templates_config(self):
        return {
            "templates": [
                {"name": "AI工具教程_标准", "enabled": True, "render_engine": "hybrid",
                 "duration_range": {"min": 25, "max": 34}, "structure": ["hook", "main", "cta"]},
                {"name": "热点解读_标准", "enabled": True, "render_engine": "remotion",
                 "duration_range": {"min": 15, "max": 30}, "structure": ["hook", "content", "cta"]},
            ],
        }

    @pytest.fixture
    def mock_backend(self):
        return MockVideoBackend()

    def test_sop_creates_production_task(self, bus, templates_config, mock_backend):
        """SOP 应创建 ProductionTask 并执行四阶段"""
        results = []
        bus.subscribe("sop_test", [EventType.PRODUCTION_COMPLETED],
                      lambda e: results.append(e))

        agent = ProduceAgent(config=templates_config, backend=mock_backend, bus=bus)
        agent.start()

        bus.publish(EventType.TOPIC_SELECTED, {
            "topic_id": "T_SOP1",
            "keyword": "AI工具教程",
            "S_topic": 0.80,
            "dimensions": {},
        }, source="test")

        assert len(results) >= 1
        payload = results[0].payload
        assert payload["topic_id"] == "T_SOP1"
        assert payload["success"] is True
        # SOP 应产出 scene_count
        assert "scene_count" in payload

    def test_sop_phase1_generates_script(self, bus, templates_config, mock_backend):
        """Phase 1 应生成脚本+钩子"""
        agent = ProduceAgent(config=templates_config, backend=mock_backend, bus=bus)
        task = ProductionTask(topic_id="T_P1", keyword="AI工具", render_engine="remotion")
        result = agent._phase1_topic_deconstruction(task)
        assert result.current_phase == 1
        assert len(result.script) > 0
        # 脚本应包含钩子
        assert "AI工具" in result.script

    def test_sop_phase2_generates_scene_graph(self, bus, templates_config, mock_backend):
        """Phase 2 应生成 SceneGraph"""
        agent = ProduceAgent(config=templates_config, backend=mock_backend, bus=bus)
        task = ProductionTask(topic_id="T_P2", keyword="AI工具", render_engine="remotion",
                              script="开场\n正文\n结尾")
        result = agent._phase2_material_preparation(task)
        assert result.current_phase == 2
        assert result.scene_graph is not None
        assert result.scene_graph.scene_count > 0

    def test_sop_phase3_calls_backend(self, bus, templates_config, mock_backend):
        """Phase 3 应调用视频生成后端"""
        agent = ProduceAgent(config=templates_config, backend=mock_backend, bus=bus)
        task = ProductionTask(topic_id="T_P3", keyword="AI工具", render_engine="remotion",
                              template_name="AI工具教程_标准", target_duration=30,
                              script="测试脚本")
        # 先执行 Phase 2 生成 scene_graph
        task = agent._phase2_material_preparation(task)
        template = {"name": "AI工具教程_标准", "render_engine": "hybrid",
                    "duration_range": {"min": 25, "max": 34}, "structure": ["hook", "main", "cta"]}
        result = agent._phase3_render(task, template)
        assert result.current_phase == 3

    def test_sop_degradation_level_0_normal(self, bus, templates_config, mock_backend):
        """正常流程 degradation_level=0"""
        agent = ProduceAgent(config=templates_config, backend=mock_backend, bus=bus)
        task = ProductionTask(topic_id="T_DEG0", keyword="AI工具", render_engine="remotion",
                              script="开场\n正文\n结尾")
        result = agent._generate_scene_graph_with_fallback(task)
        assert result.degradation_level == 0

    def test_sop_vimax_converts_scene_graph(self, bus, templates_config, mock_backend):
        """ViMax 引擎应将 SceneGraph 转为 ViMaxSceneGraph"""
        agent = ProduceAgent(config=templates_config, backend=mock_backend, bus=bus)
        task = ProductionTask(topic_id="T_VIMAX", keyword="AI工具", render_engine="vimax",
                              template_name="AI工具教程_标准", target_duration=30,
                              script="开场\n正文\n结尾")
        task = agent._phase2_material_preparation(task)
        template = {"name": "AI工具教程_标准", "render_engine": "vimax",
                    "duration_range": {"min": 25, "max": 34}, "structure": ["hook", "main", "cta"]}
        result = agent._phase3_render(task, template)
        assert result.vimax_scene_graph is not None
        assert result.vimax_scene_graph.render_framework == "vimax"

    def test_sop_publishes_degradation_info(self, bus, templates_config, mock_backend):
        """PRODUCTION_COMPLETED 应包含 degradation 信息"""
        results = []
        bus.subscribe("deg_test", [EventType.PRODUCTION_COMPLETED],
                      lambda e: results.append(e))

        agent = ProduceAgent(config=templates_config, backend=mock_backend, bus=bus)
        agent.start()

        bus.publish(EventType.TOPIC_SELECTED, {
            "topic_id": "T_DEG_INFO",
            "keyword": "AI工具教程",
            "S_topic": 0.80,
            "dimensions": {},
        }, source="test")

        assert len(results) >= 1
        payload = results[0].payload
        assert "degradation_level" in payload
        assert "degradation_reason" in payload
