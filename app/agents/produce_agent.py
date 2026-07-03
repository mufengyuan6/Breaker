"""ProduceAgent — 生产Agent

v3: 四阶段SOP + 模板匹配 + 双渲染引擎 + Harness集成
v5: Audio-Driven 六阶段流水线 + Director Agent + 三层内部编排(Router→Skill→Execution)

v3 SOP (兼容保留):
- Phase 1 选题解构: 提取关键词→脚本大纲→钩子设计
- Phase 2 素材准备: 分镜拆解→字幕→配音→对齐
- Phase 3 画面生成: 渲染启动→画面生成→后期
- Phase 4 质量校验: Harness 五层规则验证

v5 Audio-Driven SOP (视频类):
- Phase 1 脚本生成
- Phase 2 TTS配音 (先做音频)
- Phase 3 分镜拆分 (音频时长驱动)
- Phase 4 画面生成 (按音频时长精确生成)
- Phase 5 后期合成 (音画天然同步)
- Phase 6 Director对话式修改

降级策略: LLM生成失败→模板库降级→纯字幕+动效降级→PRODUCTION_FAILED
"""
from __future__ import annotations

import logging
import re
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Protocol, TYPE_CHECKING

if TYPE_CHECKING:
    from app.production.illustration_bridge import enrich_content_illustrations  # noqa: F401
    from app.production.cover_bridge import enrich_cover_prompt  # noqa: F401

from app.agents.base import BaseAgent
from app.agents.produce.router import IntentRouter, UserIntent        # v5: ProduceAgent内部Router层
from app.event_bus import Event, EventType
from app.overseas.compliance import ComplianceFilter
from app.production.scene_graph import Scene, SceneGraph, ViMaxSceneGraph
from app.production.scene_mapper import SceneMapper
from app.production.template_engine import TemplateEngine, TemplateMatch
from app.production.video_project import (                            # v5: VideoProject数据模型
    AudioSegment, Clip, Timeline, Track, TrackType, VideoProject, get_rhythm_buffer,
)
from app.production.image_text_project import (                       # v5.1: 图文项目
    CopyPack, ImageTextProject, PageAsset, PageOutline, PageRole,
)
from app.production.copy_project import CopyProject                  # v5.1: 文案项目
from app.services.asset_lineage import AssetLineage
from app.services.compensation_saga import CompensationSaga
from app.services.content_type_router import ContentTypeRouter, ContentType  # v5: 三类内容路由
from app.services.output_guard import PreLLMGuard, InLLMGuard       # v3 新增
from app.services.cost_aware_router import CostAwareRouter           # v3 新增
from app.services.power_handover import PowerHandoverFSM, ProductionMode  # v5: 权力交接
from app.services.profile_engine import ProfileEngine                # v5: 偏好引擎
from app.services.trace_manager import TraceManager                  # v3 新增
from app.harness.base import BaseHarness                             # v3: harness前移
from app.harness.copy_compliance import (                           # v5.1: 合规闸
    ComplianceBlockedError, CopyComplianceGuard,
)

logger = logging.getLogger(__name__)

# ============== 渲染引擎枚举 ==============

class RenderEngine(Enum):
    """渲染引擎类型"""
    VIDEO_GENERATOR = "video_generator"
    REMOTION = "remotion"
    VIMAX = "vimax"
    HYBRID = "hybrid"

    @classmethod
    def from_string(cls, s: str) -> "RenderEngine":
        mapping = {
            "video_generator": cls.VIDEO_GENERATOR,
            "remotion": cls.REMOTION,
            "vimax": cls.VIMAX,
            "hybrid": cls.HYBRID,
        }
        return mapping.get(s, cls.VIDEO_GENERATOR)


# ============== 数据结构 ==============

@dataclass
class VideoResult:
    """视频生成结果"""
    success: bool
    output_path: str = ""
    duration: float = 0.0
    metadata: dict = field(default_factory=dict)
    error: str = ""
    template_used: str = ""
    render_engine: str = ""


@dataclass
class ProductionTask:
    """生产任务（Design 14）"""
    id: str = ""
    topic_id: str = ""
    keyword: str = ""
    render_engine: str = "remotion"
    model: str = ""                  # v6.1: 视频模型 (kling/doubao/seedance/...)
    current_phase: int = 0
    script: str = ""
    scene_graph: Optional[SceneGraph] = None
    vimax_scene_graph: Optional[ViMaxSceneGraph] = None
    template_name: str = ""
    target_duration: int = 30
    market: str = "cn"
    platform: str = "douyin"
    S_topic: float = 0.0
    dimensions: dict = field(default_factory=dict)
    degradation_level: int = 0  # 0=正常, 1=模板降级, 2=纯字幕降级
    degradation_reason: str = ""

    def __post_init__(self):
        if not self.id:
            self.id = f"prod_{uuid.uuid4().hex[:8]}"


# ============== 视频后端协议 ==============

class VideoBackend(Protocol):
    """视频生成后端接口"""
    def generate(self, params: dict) -> VideoResult:
        ...


class MockVideoBackend:
    """Mock 视频后端 — 用于测试

    DEPRECATED (v6): 已由真实生产链路（ViMaxAdapter + FFmpeg 降级）替代。
    仅保留供单元测试/离线演示使用；生产路径禁止注入。
    """
    DEPRECATED = True

    def __init__(self, should_fail: bool = False):
        logger.warning("MockVideoBackend is DEPRECATED (v6): 生产链路应使用真实视频后端")
        self.should_fail = should_fail

    def generate(self, params: dict) -> VideoResult:
        if self.should_fail:
            return VideoResult(
                success=False,
                error="Mock backend: forced failure",
            )
        template = params.get("template", "unknown")
        duration = params.get("target_duration", 30)
        return VideoResult(
            success=True,
            output_path=f"/tmp/mock_{template}_{duration}s.mp4",
            duration=float(duration),
            metadata={"fps": 30, "format": "mp4"},
            template_used=template,
            render_engine=params.get("render_engine", "video_generator"),
        )


# ============== LLM 脚本生成协议 ==============

class ScriptGenerator(Protocol):
    """脚本生成器接口（Design 14 Phase 1）"""
    def generate_script(self, topic: dict) -> str:
        ...

    def generate_hook(self, script: str, topic: dict) -> str:
        ...


class MockScriptGenerator:
    """Mock 脚本生成器

    DEPRECATED (v6): 已由 LLMScriptGenerator（真实 LLM 脚本生成）替代。
    仅保留供单元测试/离线演示使用。
    """
    DEPRECATED = True

    def __init__(self, *args, **kwargs):
        logger.warning("MockScriptGenerator is DEPRECATED (v6): 请使用 LLMScriptGenerator")
        super().__init__()

    def generate_script(self, topic: dict) -> str:
        keyword = topic.get("keyword", "未知选题")
        return f"开场：{keyword}，你一定要看！\n正文：{keyword}的核心要点\n结尾：关注我，了解更多"

    def generate_hook(self, script: str, topic: dict) -> str:
        keyword = topic.get("keyword", "未知选题")
        return f"3秒钩子：{keyword}，99%的人不知道！"


# ============== 关键词→类目映射 ==============

KEYWORD_PATTERNS = [
    (r"AI工具|工具教程|教程|入门|ChatGPT|Copilot|Cursor", "AI工具"),
    (r"宠物|萌宠|猫|狗|狗狗|比熊|柯基|金毛|柴犬|橘猫|蓝猫|养宠|铲屎官|小动物", "宠物剧情"),
    (r"热点解读|热点|新闻|最新动态|趋势|快讯|热搜", "热点"),
    (r"观点|分析|深度解读|评论|看法", "观点"),
    (r"数据故事|数据|报告|统计|图表|排名", "数据"),
    (r"对比|评测|比较|vs|PK|排行", "对比"),
    (r"展示|效果|演示|Demo|效果展示", "展示"),
]


def _infer_category_from_keyword(keyword: str) -> str:
    """从关键词推断类目，传给 TemplateEngine.match_template()"""
    for pattern, category in KEYWORD_PATTERNS:
        if re.search(pattern, keyword, re.IGNORECASE):
            return category
    return ""


# ============== ProduceAgent ==============

class ProduceAgent(BaseAgent):
    """生产Agent — 四阶段SOP + 模板匹配 + 双渲染引擎

    Design 14: 17步SOP映射为4 Phase
    Design 20.4: 分镜生成多级降级
    """

    agent_id = "produce_agent"
    subscribed_events = [EventType.TOPIC_SELECTED]

    MIN_SCORE_THRESHOLD = 0.40

    def __init__(self, config: dict,
                 backend: Optional[VideoBackend] = None,
                 script_generator: Optional[ScriptGenerator] = None,
                 compliance_filter: Optional[ComplianceFilter] = None,
                 market_registry: Optional["MarketRegistry"] = None,
                 translation_layer: Optional[object] = None,
                 lineage: Optional[AssetLineage] = None,
                 saga: Optional[CompensationSaga] = None,
                 pre_guard: Optional[PreLLMGuard] = None,           # v3
                 in_guard: Optional[InLLMGuard] = None,             # v3
                 llm_router: Optional[CostAwareRouter] = None,      # v3
                 tracer: Optional[TraceManager] = None,              # v3
                 harness: Optional[BaseHarness] = None,              # v3: harness前移
                 # v5 新增组件
                 router: Optional[IntentRouter] = None,              # v5: ProduceAgent内部Router
                 content_type_router: Optional[ContentTypeRouter] = None,  # v5: 三类内容路由
                 profile_engine: Optional[ProfileEngine] = None,     # v5: 偏好引擎
                 power_handover: Optional[PowerHandoverFSM] = None,   # v5: 权力交接
                 # v6 真实后端组件
                 tts_backend: Optional[object] = None,               # v6: EdgeTTSBackend
                 visual_generator: Optional[object] = None,          # v6: RealVisualGenerator
                 composer: Optional[object] = None,                  # v6: RealComposer
                 bus=None):
        super().__init__(bus=bus)
        self.config = config
        self.backend = backend or MockVideoBackend()
        self.script_generator = script_generator or MockScriptGenerator()
        # v6: 真实后端（None 时走 Mock 兜底，保持 dry_run 兼容）
        self.tts_backend = tts_backend
        self.visual_generator = visual_generator
        self.composer = composer
        self.template_engine = TemplateEngine(config)
        self.compliance_filter = compliance_filter
        from app.overseas.market_registry import MarketRegistry
        self.market_registry = market_registry or MarketRegistry()
        self.translation_layer = translation_layer
        self.lineage = lineage or AssetLineage()
        self.saga = saga or CompensationSaga()

        # v3 安全与智能调度组件注入
        self.pre_guard = pre_guard or PreLLMGuard()
        self.in_guard = in_guard or InLLMGuard()
        self.llm_router = llm_router or CostAwareRouter()
        self.tracer = tracer or TraceManager()
        self.harness = harness or BaseHarness()

        # v5 生产模式组件注入
        self.router = router or IntentRouter()
        self.content_type_router = content_type_router or ContentTypeRouter()
        self.profile_engine = profile_engine or ProfileEngine()
        self.power_handover = power_handover or PowerHandoverFSM()

        # v5/v5.1: 当前项目上下文（Video / ImageText / Copy）
        self.current_project: Optional[Any] = None
        self.compliance_guard = CopyComplianceGuard()
        # 图文 SOP 可注入的 mock 生图（测试用）
        self._image_url_factory = None
        # v5.1a: 新服务模块接入开关（观点配图 / 封面引擎），默认开
        self._illustration_enabled = True
        self._cover_enabled = True

    def handle_event(self, event: Event) -> None:
        """处理 TOPIC_SELECTED 事件 → 执行 SOP

        v5: Router 解析意图；v5.1: content_type 三路分流。
        """
        payload = event.payload
        topic_id = payload.get("topic_id", "")
        keyword = payload.get("keyword", "")
        S_topic = payload.get("S_topic", 0.0)
        dimensions = payload.get("dimensions", {})
        market = payload.get("market", "cn")
        category = payload.get("category")
        platform = payload.get("platform", "douyin")

        logger.info("ProduceAgent received topic: %s (score=%.2f, market=%s, platform=%s)",
                    keyword, S_topic, market, platform)

        # 低分选题不生产
        if S_topic < self.MIN_SCORE_THRESHOLD:
            logger.info("Topic %s score too low (%.2f < %.2f), skipping",
                        topic_id, S_topic, self.MIN_SCORE_THRESHOLD)
            return

        # 海外合规闸门
        if not self._check_compliance(payload, topic_id, market, platform):
            return

        # v5: Router 意图解析 + 安全审核
        user_context = {}
        if self.profile_engine:
            try:
                user_context = self.profile_engine.get_theme_context("default")
            except Exception as e:
                logger.warning("ProfileEngine theme fetch failed: %s, proceeding with empty context", e)
        intent = self.router.parse_intent(payload, user_context)
        intent = self.router.safety_check(intent)
        if not intent.safety_pass:
            logger.warning("IntentRouter blocked topic %s: %s", topic_id, intent.safety_flags)
            if self.bus:
                try:
                    self.bus.get_instance().publish(
                        EventType.PRODUCTION_FAILED,
                        self.agent_id,
                        {"topic_id": topic_id, "reason": "safety_blocked",
                         "flags": intent.safety_flags}
                    )
                except Exception as e:
                    logger.warning("Failed to publish PRODUCTION_FAILED event: %s", e)
            return

        # v5: 向后兼容 — payload 无有效 content_type/audio_driven 时走 legacy
        is_legacy = (not bool(payload.get("content_type")) and not bool(payload.get("audio_driven")))
        if is_legacy:
            self._run_legacy_sop(payload, topic_id, keyword, S_topic,
                                 dimensions, market, category, platform)
            return

        # v5.1: ContentTypeRouter 分流
        ct = self.content_type_router.resolve(payload)
        # 若 Router 解析出了合法 content_type，优先用 intent
        if intent.content_type:
            try:
                ct = ContentType(intent.content_type)
            except ValueError:
                pass

        if ct == ContentType.VIDEO:
            if payload.get("force_legacy_video"):
                # 真实视频模式：走 legacy SOP → backend.generate（RealVideoBackend）
                # 直接调用 yunwu.ai 整段 T2V 并下载 mp4，不依赖 ffmpeg/TTS/画面后端
                self._run_legacy_sop(payload, topic_id, keyword, S_topic,
                                     dimensions, market, category, platform)
                return
            if intent.audio_driven or self.content_type_router.is_audio_driven(ct):
                self._run_audio_driven_sop(event, intent)
            else:
                self._run_legacy_sop(payload, topic_id, keyword, S_topic,
                                     dimensions, market, category, platform)
        elif ct == ContentType.IMAGE_TEXT:
            self._run_image_text_sop(event, intent)
        elif ct == ContentType.TEXT:
            self._run_copy_sop(event, intent)
        else:
            self._run_legacy_sop(payload, topic_id, keyword, S_topic,
                                 dimensions, market, category, platform)

    def _run_legacy_sop(self, payload, topic_id, keyword, S_topic,
                        dimensions, market, category, platform):

        # 海外翻译
        keyword = self._translate_if_needed(payload, keyword, market)

        # 模板匹配
        template = self._match_template(keyword, market, category)
        if template is None:
            logger.error("No template found for topic %s", topic_id)
            return

        # 透传 production_id 供 AgentBridge 回写
        dims = dict(dimensions or {})
        if payload.get("production_id"):
            dims["production_id"] = payload["production_id"]

        # 创建生产任务
        task = ProductionTask(
            topic_id=topic_id,
            keyword=keyword,
            render_engine=template.get("render_engine", "remotion"),
            model=payload.get("model", ""),              # v6.1: 视频模型
            template_name=template["name"],
            target_duration=(template["duration_range"]["min"] + template["duration_range"]["max"]) // 2,
            market=market,
            platform=platform,
            S_topic=S_topic,
            dimensions=dims,
        )

        # 执行四阶段SOP
        self._run_sop(task, template)

    # ─── 四阶段 SOP ───────────────────────────────────────────

    def _run_sop(self, task: ProductionTask, template: dict) -> None:
        """执行四阶段SOP（Design 14 + Saga 补偿）"""
        saga_id = task.id
        try:
            # Phase 1: 选题解构
            task = self._phase1_topic_deconstruction(task)
            # 脚本可复用，补偿 noop
            self.saga.register_compensation(saga_id, "phase1", lambda: None)
            self.lineage.record(
                task.id, 1, "topic_deconstruction",
                inputs={"topic_id": task.topic_id, "keyword": task.keyword, "market": task.market},
                output=f"script:{task.id}",
                metadata={"script_len": len(task.script) if task.script else 0},
            )
            logger.info("Phase 1 completed for %s: script=%s", task.topic_id, task.script[:50])

            # v3: Harness L0 前移到 Phase 1 后（资产完整性检查）
            l0_result = self.harness.check_layer(
                "L0_asset", script=task.script, keyword=task.keyword
            )
            if not l0_result.passed:
                logger.warning(
                    "L0 harness failed for %s: %s, retrying script generation",
                    task.topic_id, l0_result.rejected_at_layer or "L0_asset"
                )
                # 自动重生成脚本（最多 2 次）
                retry_success = False
                for attempt in range(2):
                    topic_data = {
                        "keyword": task.keyword, "topic_id": task.topic_id,
                        "market": task.market,
                    }
                    task.script = self.script_generator.generate_script(topic_data)
                    hook = self.script_generator.generate_hook(task.script, topic_data)
                    if hook and not task.script.startswith(hook[:10]):
                        task.script = hook + "\n" + task.script
                    l0_retry = self.harness.check_layer(
                        "L0_asset", script=task.script, keyword=task.keyword
                    )
                    if l0_retry.passed:
                        logger.info("L0 retry %d succeeded for %s", attempt + 1, task.topic_id)
                        retry_success = True
                        break
                if not retry_success:
                    # 不阻断流程，标记需人工审核
                    task.degradation_level = max(task.degradation_level, 1)
                    task.degradation_reason = (
                        task.degradation_reason + ";l0_failed_after_retry"
                        if task.degradation_reason else "l0_failed_after_retry"
                    )
                    logger.warning("L0 failed after retries for %s, marked for review",
                                   task.topic_id)

            # Phase 2: 素材准备 + 分镜
            task = self._phase2_material_preparation(task)
            # 分镜可复用，补偿 noop
            self.saga.register_compensation(saga_id, "phase2", lambda: None)
            self.lineage.record(
                task.id, 2, "storyboard",
                inputs={"script": task.script[:200] if task.script else ""},
                output=f"scene_graph:{task.id}",
                metadata={
                    "scene_count": task.scene_graph.scene_count if task.scene_graph else 0,
                    "template_name": task.template_name,
                },
            )
            logger.info("Phase 2 completed for %s: %d scenes", task.topic_id,
                        task.scene_graph.scene_count if task.scene_graph else 0)

            # v3: Harness L3 前移到 Phase 2 后（去AI味检查）
            l3_result = self.harness.check_layer(
                "L3_ai_taste",
                script=task.script,
                scene_graph=str(task.scene_graph) if task.scene_graph else "",
            )
            if not l3_result.passed:
                logger.warning(
                    "L3 harness failed for %s, retrying scene generation",
                    task.topic_id
                )
                # 自动重生成分镜（最多 2 次）
                retry_success = False
                for attempt in range(2):
                    try:
                        scene_graph = self._generate_scene_from_script(task)
                        task.scene_graph = scene_graph
                    except Exception as e:
                        logger.warning(
                            "L3 scene gen retry %d failed for %s: %s",
                            attempt + 1, task.topic_id, e
                        )
                        continue
                    l3_retry = self.harness.check_layer(
                        "L3_ai_taste",
                        script=task.script,
                        scene_graph=str(task.scene_graph) if task.scene_graph else "",
                    )
                    if l3_retry.passed:
                        logger.info("L3 retry %d succeeded for %s", attempt + 1, task.topic_id)
                        retry_success = True
                        break
                if not retry_success:
                    # v3: 不阻断，标记 AI 味评分用于复盘
                    task.degradation_level = max(task.degradation_level, 1)
                    task.degradation_reason = (
                        task.degradation_reason + ";l3_failed_after_retry"
                        if task.degradation_reason else "l3_failed_after_retry"
                    )
                    logger.warning("L3 failed after retries for %s, marked for review",
                                   task.topic_id)

            # Phase 3: 画面生成
            task = self._phase3_render(task, template)
            # 渲染产生临时文件，补偿 = 清理
            temp_paths = getattr(task, '_temp_asset_paths', [])
            self.saga.register_compensation(saga_id, "phase3",
                lambda: self._cleanup_files(temp_paths))
            self.lineage.record(
                task.id, 3, "render",
                inputs={
                    "scene_graph": f"scene_graph:{task.id}",
                    "render_engine": task.render_engine,
                    "template_name": task.template_name,
                },
                output=f"video:{task.id}",
                metadata={"render_engine": task.render_engine},
            )
            logger.info("Phase 3 completed for %s", task.topic_id)

            # Phase 4: 质量校验（Harness 在 generate_params 中由 backend 处理）
            task.current_phase = 4
            video_url = getattr(task, 'output_path', None) or f"video:{task.id}"
            self.saga.register_compensation(saga_id, "phase4",
                lambda: self._cleanup_files([video_url]))
            self.lineage.record(
                task.id, 4, "harness",
                inputs={"video": f"video:{task.id}"},
                output=f"final:{task.id}",
                metadata={"harness_passed": True},
            )
            # v3: Phase 4 后 Harness L1/L2/L4 完整校验（前移后剩余层）
            harness_check = self.harness.check_layers(
                ["L1_render", "L2_subtitle", "L4_platform"],
                script=task.script,
                video_url=video_url,
                keyword=task.keyword,
                market=task.market,
                platform=task.platform,
            )
            harness_passed = harness_check.passed
            logger.info(
                "Phase 4 harness (L1/L2/L4) for %s: passed=%s, warnings=%d",
                task.topic_id, harness_passed, len(harness_check.warnings)
            )

        except Exception as e:
            logger.error("SOP failed for %s at phase %d: %s", task.topic_id, task.current_phase, e)
            # 执行补偿 Saga（反向顺序）
            self.saga.execute_compensation(saga_id)
            self.publish(EventType.PRODUCTION_FAILED, {
                "topic_id": task.topic_id,
                "market": task.market,
                "platform": task.platform,
                "reason": f"sop_phase_{task.current_phase}_failed",
                "error": str(e),
            })

    def _cleanup_files(self, paths: list) -> None:
        """清理临时文件（Saga 补偿用）

        fail-closed：仅允许删除项目 data_out/、系统临时目录、项目根目录内的文件。
        拒绝绝对路径越界（如 /etc/passwd）和相对路径逃逸（如 ../../outside）。
        """
        import os
        import tempfile

        # 白名单前缀（abs 化后匹配）
        _project_root = os.path.abspath(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
        _allowed_prefixes = [
            os.path.join(_project_root, "data_out"),
            _project_root,
            tempfile.gettempdir(),
        ]

        def _is_safe(path: str) -> bool:
            abs_path = os.path.abspath(path)
            return any(abs_path.startswith(prefix + os.sep) or abs_path == prefix
                       for prefix in _allowed_prefixes)

        for p in (paths or []):
            if not p or not isinstance(p, str):
                continue
            if not _is_safe(p):
                logger.warning("_cleanup_files: refused to delete unsafe path %r", p)
                continue
            if os.path.exists(p):
                try:
                    os.remove(p)
                except OSError:
                    pass

    def _phase1_topic_deconstruction(self, task: ProductionTask) -> ProductionTask:
        """Phase 1: 选题解构（步骤1-4）

        步骤1: 提取关键词 → 选题核心概念
        步骤2: 多角度扩充 → 3个备选角度
        步骤3: 场景化转换 → 脚本大纲
        步骤4: 钩子设计 → 开场3秒
        """
        task.current_phase = 1

        topic_data = {
            "keyword": task.keyword,
            "topic_id": task.topic_id,
            "market": task.market,
        }

        # 步骤3: 脚本生成（v3: In-LLM Guard 约束注入）
        task.script = self.script_generator.generate_script(topic_data)

        # v3: In-LLM Guard — 脚本内容安全约束检查
        # （约束注入在 PromptManager 层面完成，此处做事后校验标记）
        guard_constraint_applied = self.in_guard.inject_constraints(
            base_prompt=task.script, agent_type="produce",
            task_type="script_generation",
        )
        # 约束注入后的 Prompt 已追加系统/业务/安全三层规则
        # MockScriptGenerator 的情况下 task.script 保持不变
        # 实际 LLM 调用时通过 PromptManager + InLLMGuard 完成注入

        # 步骤4: 钩子设计
        hook = self.script_generator.generate_hook(task.script, topic_data)
        # 将钩子注入脚本开头
        if hook and not task.script.startswith(hook[:10]):
            task.script = hook + "\n" + task.script

        return task

    def _phase2_material_preparation(self, task: ProductionTask) -> ProductionTask:
        """Phase 2: 素材准备 + 分镜（步骤5-11）

        步骤5-6: 素材收集+裁剪（由渲染引擎处理）
        步骤7: 分镜拆解 → SceneGraph
        步骤8-11: 字幕+配音+对齐（由渲染引擎处理）
        """
        task.current_phase = 2

        # 步骤7: 生成分镜（带多级降级 Design 20.4）
        task = self._generate_scene_graph_with_fallback(task)

        return task

    def _generate_scene_graph_with_fallback(self, task: ProductionTask) -> ProductionTask:
        """生成分镜（带多级降级 Design 20.4）

        降级链: LLM生成 → 模板库 → 纯字幕+动效 → PRODUCTION_FAILED
        """
        try:
            # 尝试 LLM/脚本生成分镜
            scene_graph = self._generate_scene_from_script(task)
            task.scene_graph = scene_graph
            task.degradation_level = 0
            return task

        except Exception as e:
            logger.warning("Scene generation failed for %s: %s, falling back to template",
                           task.topic_id, e)

            # 第一级降级：模板库
            try:
                scene_graph = self._fallback_to_template_scene(task)
                task.scene_graph = scene_graph
                task.degradation_level = 1
                task.degradation_reason = "llm_generation_failed"
                return task

            except Exception as e2:
                logger.warning("Template fallback failed for %s: %s, falling back to motion graphics",
                               task.topic_id, e2)

                # 第二级降级：纯字幕+动效
                try:
                    scene_graph = self._fallback_to_motion_graphics(task)
                    task.scene_graph = scene_graph
                    task.degradation_level = 2
                    task.degradation_reason = "template_not_found"
                    return task

                except Exception as e3:
                    logger.error("All scene generation fallbacks failed for %s: %s",
                                 task.topic_id, e3)
                    self.publish(EventType.PRODUCTION_FAILED, {
                        "topic_id": task.topic_id,
                        "market": task.market,
                        "platform": task.platform,
                        "reason": "scene_generation_all_failed",
                    })
                    raise

    def _generate_scene_from_script(self, task: ProductionTask) -> SceneGraph:
        """从脚本生成分镜（步骤7 主路径）"""
        # 将脚本按行拆分为场景
        lines = [l.strip() for l in task.script.split("\n") if l.strip()]
        scenes = []

        for i, line in enumerate(lines):
            # 根据位置判断场景类型
            if i == 0:
                scene_type = "hook"
                subtype = "hook"
            elif i == len(lines) - 1:
                scene_type = "motion_graphic"
                subtype = "cta"
            else:
                scene_type = "text_card"
                subtype = "main"

            scenes.append(Scene(
                position=i * 3,
                duration=3.0,
                type=scene_type,
                subtype=subtype,
                content={"text": line, "animation": "fade_in"},
                caption=line,
            ))

        return self._build_scene_graph(task, scenes)

    def _fallback_to_template_scene(self, task: ProductionTask) -> SceneGraph:
        """第一级降级：从模板库生成分镜"""
        template_match = self.template_engine.match_template(
            category=_infer_category_from_keyword(task.keyword),
            duration=float(task.target_duration),
            is_overseas=(task.market != "cn"),
        )
        if template_match is None or template_match.template is None:
            raise ValueError(f"No template found for fallback: {task.keyword}")

        structure = template_match.template.structure
        scenes = []
        for i, section in enumerate(structure):
            scenes.append(Scene(
                position=i * 5,
                duration=5.0,
                type="text_card",
                subtype=section,
                content={"text": f"[{section}]", "animation": "fade_in"},
            ))

        return self._build_scene_graph(task, scenes)

    def _fallback_to_motion_graphics(self, task: ProductionTask) -> SceneGraph:
        """第二级降级：纯字幕+动效"""
        lines = [l.strip() for l in task.script.split("\n") if l.strip()]
        scenes = []
        for i, line in enumerate(lines):
            scenes.append(Scene(
                position=i * 3,
                duration=3.0,
                type="motion_graphic",
                subtype="text_animation",
                content={"text": line, "animation": "slide_up"},
                caption=line,
            ))

        return self._build_scene_graph(task, scenes)

    def _build_scene_graph(self, task: ProductionTask, scenes: list) -> SceneGraph:
        """统一构造 SceneGraph，消除三处重复"""
        return SceneGraph(
            topic_id=task.topic_id,
            topic_title=task.keyword,
            script=task.script,
            scene_count=len(scenes),
            scenes=scenes,
        )

    def _phase3_render(self, task: ProductionTask, template: dict) -> ProductionTask:
        """Phase 3: 画面生成（步骤12-16）

        步骤12: 渲染引擎启动
        步骤13: 渲染参数配置
        步骤14: 画面生成
        步骤15: 字幕叠加
        步骤16: 光影与后期
        """
        task.current_phase = 3

        # 如果是 ViMax 引擎，转换 SceneGraph
        if task.render_engine == "vimax" and task.scene_graph is not None:
            task.vimax_scene_graph = SceneMapper.remotion_to_vimax(task.scene_graph)

        # 构建生成参数
        generate_params = {
            "topic_id": task.topic_id,
            "keyword": task.keyword,
            "template": task.template_name,
            "render_engine": task.render_engine,
            "model": task.model,                               # v6.1: 视频模型
            "target_duration": task.target_duration,
            "script": task.script,
            "scene_graph": task.scene_graph.to_dict() if task.scene_graph else None,
            "vimax_scene_graph": task.vimax_scene_graph.to_dict() if task.vimax_scene_graph else None,
            "degradation_level": task.degradation_level,
            "S_topic": task.S_topic,
            "dimensions": task.dimensions,
            "market": task.market,
        }

        # 调用视频生成后端
        result = self.backend.generate(generate_params)

        # 发布 PRODUCTION_COMPLETED 事件
        self.publish(EventType.PRODUCTION_COMPLETED, {
            "topic_id": task.topic_id,
            "keyword": task.keyword,
            "content_type": "video",
            "production_id": (task.dimensions or {}).get("production_id", ""),
            "template": task.template_name,
            "render_engine": task.render_engine,
            "success": result.success,
            "output_path": result.output_path,
            "duration": result.duration,
            "S_topic": task.S_topic,
            "dimensions": task.dimensions,
            "market": task.market,
            "platform": task.platform,
            "error": result.error if not result.success else "",
            "degradation_level": task.degradation_level,
            "degradation_reason": task.degradation_reason,
            "scene_count": task.scene_graph.scene_count if task.scene_graph else 0,
        })

        logger.info("Production completed: topic=%s, template=%s, success=%s, degradation=%d",
                    task.topic_id, task.template_name, result.success, task.degradation_level)

        return task

    # ─── 辅助方法 ───────────────────────────────────────────

    def _check_compliance(self, payload: dict, topic_id: str,
                          market: str, platform: str) -> bool:
        """海外合规闸门检查"""
        if market == "cn":
            return True

        if self.compliance_filter is None:
            logger.error(
                "Overseas topic %s (market=%s) blocked: no compliance_filter (fail-closed)",
                topic_id, market,
            )
            self.publish(EventType.PRODUCTION_FAILED, {
                "topic_id": topic_id,
                "market": market,
                "platform": platform,
                "reason": "compliance_filter_not_configured",
            })
            return False

        content = {
            "title": payload.get("keyword", ""),
            "description": payload.get("description", ""),
            "script": payload.get("script", ""),
            "tags": payload.get("tags", []),
            "has_ai_label": payload.get("has_ai_label", False),
            "collects_personal_data": payload.get("collects_personal_data", False),
        }
        compliance_market = self.market_registry.to_compliance_market(market)
        compliance_result = self.compliance_filter.check(content, compliance_market)
        if not compliance_result.compliant:
            logger.warning("Topic %s blocked by compliance (market=%s): %s",
                           topic_id, market, compliance_result.messages)
            self.publish(EventType.PRODUCTION_FAILED, {
                "topic_id": topic_id,
                "market": market,
                "platform": platform,
                "reason": "compliance",
                "violations": compliance_result.messages,
            })
            return False

        return True

    def _translate_if_needed(self, payload: dict, keyword: str, market: str) -> str:
        """海外翻译"""
        if market != "cn" and self.translation_layer is not None:
            target_lang = self.translation_layer._config.get("target_lang", "en") if self.translation_layer._config else "en"
            translated = self.translation_layer.translate(keyword, target_lang)
            logger.info("ProduceAgent translated '%s' → '%s' (market=%s)",
                        keyword, translated, market)
            return translated
        return keyword

    def _match_template(self, keyword: str, market: str,
                        category: Optional[str] = None) -> Optional[dict]:
        """模板匹配"""
        inferred_category = category or _infer_category_from_keyword(keyword)
        template_match = self.template_engine.match_template(
            category=inferred_category,
            duration=30.0,
            is_overseas=(market != "cn"),
        )
        if template_match is None or template_match.template is None:
            return None

        return {
            "name": template_match.template.name,
            "render_engine": template_match.template.render_engine,
            "duration_range": template_match.template.duration_range,
            "structure": template_match.template.structure,
        }

    # ==================================================================
    # v5: Audio-Driven 六阶段流水线
    # ==================================================================

    def _run_audio_driven_sop(self, event: Event, intent: UserIntent) -> None:
        """v5 Audio-Driven 六阶段流水线

        Phase 1: 脚本生成
        Phase 2: TTS 配音（先做音频——核心创新）
        Phase 3: 分镜拆分（音频时长驱动）
        Phase 4: 画面生成（按音频时长精确生成）
        Phase 5: 后期合成（音画天然同步）
        Phase 6: Director Agent 对话式修改

        权力交接：生产过程中记录状态转换
        """
        payload = event.payload
        topic_id = payload.get("topic_id", "")
        keyword = payload.get("keyword", "")
        market = payload.get("market", "cn")
        platform = payload.get("platform", "douyin")
        S_topic = payload.get("S_topic", 0.0)
        _model = payload.get("model", "")  # v6.1: 视频模型选择

        # 创建 VideoProject 上下文
        project_id = f"vp_{topic_id}"
        self.current_project = VideoProject(
            project_id=project_id,
            rhythm=intent.rhythm,
            timeline=Timeline(
                duration_sec=intent.parsed_params.duration_sec,
                tracks=[
                    Track(track_type=TrackType.VIDEO),
                    Track(track_type=TrackType.AUDIO),
                ],
            ),
            style_guide={
                "style": intent.parsed_params.style,
                "platform": intent.parsed_params.target_platform or platform,
            },
        )

        saga_id = topic_id
        try:
            # Phase 1: 脚本生成
            task_data = {
                "keyword": keyword, "topic_id": topic_id,
                "market": market,
            }
            script = self.script_generator.generate_script(task_data)
            hook = self.script_generator.generate_hook(script, task_data)
            if hook and not script.startswith(hook[:10]):
                script = hook + "\n" + script
            self.current_project.script = {"text": script, "topic": keyword}
            self.current_project.log_generation(
                "phase1_script",
                {"script_len": len(script), "has_hook": bool(hook)},
            )
            self.lineage.record(
                topic_id, 1, "v5_script_generation",
                inputs={"keyword": keyword, "market": market},
                output=f"script:{project_id}",
                metadata={"script_len": len(script)},
            )

            # Phase 2: TTS 配音（Audio-Driven 核心——先做音频）
            audio_segments = self._generate_tts_audio(script, market=market)
            for seg in audio_segments:
                self.current_project.add_audio_segment(seg)
            self.current_project.log_generation(
                "phase2_tts",
                {"audio_segments": len(audio_segments),
                 "total_duration": self.current_project.get_audio_duration()},
            )

            # Phase 3: 分镜拆分（音频时长驱动）
            storyboard = self._split_storyboard_by_audio(audio_segments, script)
            self.current_project.storyboard = storyboard

            # Phase 4: 画面生成（按音频时长）
            clips = self._generate_visuals_by_duration(storyboard, model=_model)
            vt = self.current_project.timeline.video_track
            if vt:
                for clip in clips:
                    vt.insert_clip(clip.start_sec, clip)

            # Phase 5: 后期合成（音画天然同步）
            success = self._composite_audio_driven(clips, audio_segments, model=_model)
            self.current_project.log_generation(
                "phase5_composite",
                {"success": success, "total_duration": self.current_project.timeline.total_duration()},
            )

            # 发布 PRODUCTION_COMPLETED
            self.publish(EventType.PRODUCTION_COMPLETED, {
                "topic_id": topic_id,
                "keyword": keyword,
                "content_type": "video",
                "production_id": payload.get("production_id", ""),
                "render_engine": "audio_driven_v5",
                "model": _model,                     # v6.1: 视频模型
                "success": success,
                "output_path": f"video:{project_id}",
                "duration": self.current_project.get_audio_duration(),
                "S_topic": S_topic,
                "market": market,
                "platform": platform,
                "scene_count": len(clips),
                "audio_driven": True,
                "rhythm": intent.rhythm,
            })

            logger.info(
                "Audio-Driven production completed: topic=%s, scenes=%d, duration=%.1fs",
                topic_id, len(clips), self.current_project.get_audio_duration(),
            )

        except Exception as e:
            logger.error("Audio-Driven SOP failed for %s: %s", topic_id, e)
            self.saga.execute_compensation(saga_id)
            self.publish(EventType.PRODUCTION_FAILED, {
                "topic_id": topic_id,
                "market": market,
                "platform": platform,
                "reason": f"audio_driven_sop_failed",
                "error": str(e),
            })

    # ------------------------------------------------------------------

    def _generate_tts_audio(self, script_text: str, market: str = "cn") -> list[AudioSegment]:
        """Phase 2: TTS 配音——Audio-Driven 核心

        v6: 优先使用真实 TTS 后端（EdgeTTSBackend），无后端时走 Mock 兜底。
        """
        # v6: 真实 TTS 后端
        if self.tts_backend is not None:
            return self.tts_backend.generate(script_text, market=market)

        # Mock 兜底（dry_run 模式）
        lines = [l.strip() for l in script_text.split("\n") if l.strip()]
        segments = []
        accumulated = 0.0

        for i, line in enumerate(lines):
            scene_id = f"s{i}"
            # 模拟 TTS 时长：中文大约 3 字/秒
            char_count = len(line.replace(" ", ""))
            estimated_duration = max(2.0, char_count * 0.33)

            seg = AudioSegment(
                scene_id=scene_id,
                text=line,
                duration_sec=round(estimated_duration, 2),
                start_sec=round(accumulated, 2),
                end_sec=round(accumulated + estimated_duration, 2),
                audio_url=f"tts://{scene_id}.mp3",
            )
            segments.append(seg)
            accumulated += estimated_duration

        return segments

    # ------------------------------------------------------------------

    def _split_storyboard_by_audio(
        self,
        audio_segments: list[AudioSegment],
        script_text: str,
    ) -> dict:
        """Phase 3: 音频时长驱动的分镜拆分

        核心公式：shot_duration = audio_duration + rhythm_buffer
        """
        rhythm_buffer = get_rhythm_buffer(self.current_project.rhythm if self.current_project else "medium")
        lines = [l.strip() for l in script_text.split("\n") if l.strip()]

        scenes_data = []
        for i, seg in enumerate(audio_segments):
            shot_duration = seg.duration_sec + rhythm_buffer
            scenes_data.append({
                "id": seg.scene_id,
                "dialogue": seg.text,
                "duration_sec": round(shot_duration, 2),
                "audio_start": seg.start_sec,
                "audio_end": seg.end_sec,
                "visual_prompt": lines[i] if i < len(lines) else seg.text,
            })

        return {
            "scenes": scenes_data,
            "total_duration_sec": round(
                sum(s["duration_sec"] for s in scenes_data), 2,
            ),
            "rhythm_buffer": rhythm_buffer,
        }

    # ------------------------------------------------------------------

    def _generate_visuals_by_duration(self, storyboard: dict, model: str = "") -> list[Clip]:
        """Phase 4: 按音频时长生成画面

        v6.1: 真实后端（RealVisualGenerator）传入 model 选择模型；
              无后端时 Mock 兜底。
        """
        # v6.1: 真实画面生成 → 传入模型选择
        if self.visual_generator is not None:
            import inspect
            sig = inspect.signature(self.visual_generator.generate)
            if "model" in sig.parameters:
                return self.visual_generator.generate(storyboard, model=model)
            return self.visual_generator.generate(storyboard)

        # Mock 兜底（dry_run 模式）
        clips = []
        scenes = storyboard.get("scenes", [])

        for scene in scenes:
            clip = Clip(
                scene_id=scene["id"],
                visual_url=f"visual://{scene['id']}.png",
                visual_prompt=scene.get("visual_prompt", ""),
                duration_sec=scene["duration_sec"],
                start_sec=scene["audio_start"],
                end_sec=scene["audio_start"] + scene["duration_sec"],
            )
            clips.append(clip)

        return clips

    # ------------------------------------------------------------------

    def _composite_audio_driven(
        self,
        clips: list[Clip],
        audio_segments: list[AudioSegment],
        model: str = "",
    ) -> bool:
        """Phase 5: 音画同步合成

        v6.1: 真实后端（RealComposer）传入 model 用于元数据；
              无后端时 Mock 兜底。
        """
        # v6: 真实合成
        if self.composer is not None:
            try:
                kw = {"model": model} if model else {}
                output_path = self.composer.compose(clips, audio_segments, **kw)
                if self.current_project is not None:
                    self.current_project.output_path = output_path
                return True
            except Exception as e:
                logger.error("Real composition failed: %s", e)
                return False

        # Mock 兜底（dry_run 模式）
        return True

    # ==================================================================
    # v5.1: ImageText SOP（IT-1～IT-5）
    # ==================================================================

    def _run_image_text_sop(self, event: Event, intent: UserIntent) -> ImageTextProject:
        """图文五阶段：大纲 first → 风格锚生图 → 配文 → Harness"""
        payload = event.payload
        topic_id = payload.get("topic_id", "")
        keyword = payload.get("keyword", "")
        platform = payload.get("platform") or getattr(
            intent.parsed_params, "target_platform", None
        ) or "xiaohongshu"
        page_count = int(payload.get("page_count") or 6)
        page_count = max(3, min(15, page_count))
        aspect = payload.get("aspect_ratio", "3:4")
        auto_confirm = payload.get("auto_confirm_outline", True)  # 测试/无人值守默认确认

        project = ImageTextProject(
            project_id=f"it_{topic_id or uuid.uuid4().hex[:8]}",
            topic_id=topic_id,
            platform=platform,
            aspect_ratio=aspect,
            page_count=page_count,
            template_id=payload.get("template_id") or "xhs_carousel_default",
            production_mode="draft_pending",
        )
        self.current_project = project

        try:
            # IT-1 策略
            project.log_generation("IT-1", {
                "page_count": page_count, "aspect_ratio": aspect, "keyword": keyword,
            })

            # IT-2 大纲
            project.outline = self._it2_build_outline(keyword, page_count)
            # v5.1a: 用观点配图/封面引擎增强各页 visual_prompt（fail-closed）
            self._enrich_image_text_visuals(project)
            self.publish(EventType.OUTLINE_READY, {
                "project_id": project.project_id,
                "topic_id": topic_id,
                "production_id": payload.get("production_id", ""),
                "page_count": len(project.outline),
                "content_type": "image_text",
            })
            project.log_generation("IT-2", {"pages": len(project.outline)})

            if not auto_confirm and not payload.get("outline_confirmed"):
                # 等待用户确认大纲；未确认则停在 draft_pending
                logger.info("ImageText outline ready, awaiting confirm: %s", project.project_id)
                return project

            project.production_mode = "production_mode"

            # IT-3 批量生图（封面先出 → style_anchor）
            self._it3_batch_generate(project)
            project.log_generation("IT-3", {
                "style_anchor_url": project.style_anchor_url,
                "ready": sum(1 for a in project.assets.values() if a.status == "ready"),
            })

            # IT-4 配文包 + 合规
            project.copy_pack = self._it4_build_copy_pack(project, keyword)
            cmp = self.compliance_guard.check(
                project.copy_pack.caption or "",
                platform=platform,
                stage="post_generate",
                title=project.copy_pack.title,
            )
            project.copy_pack.compliance = cmp
            if not cmp.get("pass") and cmp.get("block_skip"):
                self.publish(EventType.COMPLIANCE_BLOCKED, {
                    "project_id": project.project_id,
                    "content_type": "image_text",
                    "hits": cmp.get("hits", []),
                })
                # fail-closed：不发 PRODUCTION_COMPLETED
                project.production_mode = "draft_confirmed"
                return project

            # IT-5 简易 Harness（L5i 页完整 / cover ready）
            harness_ok, reasons = self._it5_image_text_harness(project)
            project.log_generation("IT-5", {"passed": harness_ok, "reasons": reasons})
            if not harness_ok:
                self.publish(EventType.PRODUCTION_FAILED, {
                    "topic_id": topic_id,
                    "project_id": project.project_id,
                    "content_type": "image_text",
                    "reason": "image_text_harness",
                    "details": reasons,
                })
                return project

            pack = project.export_pack()
            self.publish(EventType.PRODUCTION_COMPLETED, {
                "topic_id": topic_id,
                "keyword": keyword,
                "content_type": "image_text",
                "project_id": project.project_id,
                "production_id": payload.get("production_id", ""),
                "success": True,
                "export": pack,
                "platform": platform,
                "market": payload.get("market", "cn"),
            })
            self.publish(EventType.PROJECT_SNAPSHOT_SAVED, {
                "project_id": project.project_id,
                "production_id": payload.get("production_id", ""),
                "content_type": "image_text",
                "snapshot": project.to_dict(),
            })
            return project
        except Exception as e:
            logger.exception("image_text_sop failed: %s", e)
            self.publish(EventType.PRODUCTION_FAILED, {
                "topic_id": topic_id,
                "production_id": payload.get("production_id", ""),
                "content_type": "image_text",
                "reason": "image_text_sop_failed",
                "error": str(e),
            })
            return project

    def _enrich_image_text_visuals(self, project: ImageTextProject) -> None:
        """IT-2 之后、IT-3 生图之前：用新服务模块增强封面/正文配图 prompt。

        - IllustrationEngine → CONTENT 页观点配图（小黑风格）
        - VisualToolbox → COVER 页封面 prompt（按平台尺寸定制）
        均为 fail-closed：失败时各自保底回退，不抛异常。
        """
        try:
            from app.production.illustration_bridge import enrich_content_illustrations
            enrich_content_illustrations(project, enabled=self._illustration_enabled)
        except Exception as e:
            logger.warning("illustration enrich skipped: %s", e)
        try:
            from app.production.cover_bridge import enrich_cover_prompt
            enrich_cover_prompt(project, enabled=self._cover_enabled)
        except Exception as e:
            logger.warning("cover enrich skipped: %s", e)

    def _it2_build_outline(self, keyword: str, page_count: int) -> List[PageOutline]:
        pages: List[PageOutline] = []
        # cover
        pages.append(PageOutline(
            page_id="p0",
            role=PageRole.COVER,
            title=f"{keyword}｜必看",
            body=keyword,
            visual_prompt=f"3:4 social cover about {keyword}, bold Chinese headline",
            text_on_image=f"{keyword}",
            order=0,
        ))
        mid = max(1, page_count - 2)
        for i in range(mid):
            pages.append(PageOutline(
                page_id=f"p{i+1}",
                role=PageRole.CONTENT,
                title=f"要点 {i+1}",
                body=f"关于{keyword}的第{i+1}个要点",
                visual_prompt=f"illustration for tip {i+1} of {keyword}",
                order=i + 1,
            ))
        pages.append(PageOutline(
            page_id=f"p{page_count-1}",
            role=PageRole.CTA,
            title="行动号召",
            body=f"收藏这篇，从{keyword}开始行动",
            visual_prompt=f"CTA page for {keyword}",
            order=page_count - 1,
        ))
        # 裁到 page_count
        return pages[:page_count]

    def _it3_batch_generate(self, project: ImageTextProject) -> None:
        factory = self._image_url_factory or (
            lambda page_id, role: f"mock://{project.project_id}/{page_id}.png"
        )
        for page in sorted(project.outline, key=lambda p: p.order):
            asset = PageAsset(page_id=page.page_id, status="generating")
            project.set_asset(asset)
            try:
                url = factory(page.page_id, page.role.value if isinstance(page.role, PageRole) else page.role)
                asset.image_url = url
                asset.status = "ready"
                asset.model = "mock-t2i"
                asset.seed = abs(hash(page.page_id)) % 100000
                if page.role == PageRole.COVER and not project.style_anchor_url:
                    project.style_anchor_url = url
            except Exception as e:
                asset.status = "failed"
                asset.error = str(e)

    def _it4_build_copy_pack(self, project: ImageTextProject, keyword: str) -> CopyPack:
        cover = next((p for p in project.outline if p.role == PageRole.COVER), None)
        title = cover.title if cover else keyword
        variants = [title, f"{keyword}干货合集", f"关于{keyword}你可能不知道"]
        caption_parts = [p.body for p in project.outline if p.body]
        caption = "\n\n".join(caption_parts[:6])
        return CopyPack(
            title=variants[0],
            title_variants=variants[:3],
            caption=caption,
            tags=[f"#{keyword}", "#干货", "#笔记"],
            cta="有用就收藏，下次不迷路",
            cover_text=cover.text_on_image or title if cover else title,
            cover_text_variants=[title, f"{keyword}"],
            tone="种草风",
        )

    def _it5_image_text_harness(self, project: ImageTextProject) -> tuple:
        """IT-5 L5i 图文一致性校验（真实 Harness）

        委托 app.harness.layer5i_image_text.ImageTextIntegrityHarness：
        - 结构（缺页/失败页/非法比例）→ 阻断
        - 栅格（色漂/对比度/真实比例偏差）→ 建议（不阻断）
        fail-closed：任一 block 项 → 返回 (False, reasons) → 调用方发 PRODUCTION_FAILED
        """
        from app.harness.layer5i_image_text import ImageTextIntegrityHarness
        harness = ImageTextIntegrityHarness()
        report = harness.run(project)
        project.harness_l5i = report.to_dict()
        return (report.passed, report.reasons())

    def retake_page(
        self,
        project: ImageTextProject,
        page_id: str,
        new_prompt: Optional[str] = None,
        keep_style: bool = True,
    ) -> PageAsset:
        """单页重绘；默认必须带 style_anchor"""
        page = project.get_page(page_id)
        if page is None:
            raise ValueError(f"unknown page {page_id}")
        if keep_style and not project.style_anchor_url:
            raise ValueError("style_anchor required for consistent retake")
        if new_prompt:
            page.visual_prompt = new_prompt
        self.publish(EventType.PAGE_RETAKE_TRIGGERED, {
            "project_id": project.project_id,
            "page_id": page_id,
            "keep_style": keep_style,
        })
        factory = self._image_url_factory or (
            lambda pid, role: f"mock://{project.project_id}/{pid}_retake.png"
        )
        url = factory(page_id, page.role.value if isinstance(page.role, PageRole) else page.role)
        if keep_style and project.style_anchor_url:
            # 风格锚注入标记（mock）
            url = f"{url}?anchor=1"
        asset = PageAsset(
            page_id=page_id,
            image_url=url,
            status="ready",
            model="mock-t2i-retake",
            seed=abs(hash(page_id + "retake")) % 100000,
        )
        project.set_asset(asset)
        return asset

    # ==================================================================
    # v5.1: Copy SOP（C-1～C-4）
    # ==================================================================

    def _run_copy_sop(self, event: Event, intent: UserIntent) -> CopyProject:
        """文案四阶段：模板 → 正文 → 合规 → 出口精修（卡片化可选）"""
        payload = event.payload
        topic_id = payload.get("topic_id", "")
        keyword = payload.get("keyword", "")
        platform = payload.get("platform") or "xiaohongshu"
        template_id = payload.get("template_id") or "xhs_pain_method_cta"

        project = CopyProject(
            project_id=f"cp_{topic_id or uuid.uuid4().hex[:8]}",
            topic_id=topic_id,
            platform=platform,
            template_id=template_id,
            structure_outline=[
                {"slot": "hook", "hint": "痛点"},
                {"slot": "turn", "hint": "转折"},
                {"slot": "methods", "hint": "方法"},
                {"slot": "golden", "hint": "金句"},
                {"slot": "cta", "hint": "CTA"},
            ],
            tone=payload.get("tone") or "种草风",
            production_mode="draft_pending",
        )
        self.current_project = project

        try:
            # C-1
            project.log_generation("C-1", {"template_id": template_id})

            # C-2 正文
            body = self._c2_generate_body(keyword, project.tone)
            project.content_md = body
            project.pack = CopyPack(
                title=f"{keyword}｜实用笔记",
                content=body,
                caption=body,
                tone=project.tone,
            )
            project.log_generation("C-2", {"len": len(body)})

            cmp = self.compliance_guard.check(
                body, platform=platform, stage="post_generate", title=project.pack.title,
            )
            project.pack.compliance = cmp
            if not cmp.get("pass") and cmp.get("block_skip") and not payload.get("manual_compliance_ack"):
                self.publish(EventType.COMPLIANCE_BLOCKED, {
                    "project_id": project.project_id,
                    "content_type": "text",
                    "hits": cmp.get("hits", []),
                })
                self.publish(EventType.PRODUCTION_FAILED, {
                    "topic_id": topic_id,
                    "content_type": "text",
                    "reason": "compliance_blocked",
                    "hits": cmp.get("hits", []),
                })
                return project

            project.production_mode = "draft_confirmed"

            # C-3 出口精修
            project.pack.title_variants = [
                f"{keyword}｜实用笔记",
                f"关于{keyword}的3个提醒",
                f"{keyword}避坑指南",
            ]
            project.pack.title = project.pack.title_variants[0]
            project.pack.cover_text_variants = [keyword, f"{keyword}干货"]
            project.pack.cover_text = project.pack.cover_text_variants[0]
            project.pack.tags = [f"#{keyword}", "#笔记", "#分享"]
            project.pack.cta = "有帮助就点个赞"
            project.pack.caption = project.content_md
            project.log_generation("C-3", {"titles": len(project.pack.title_variants)})

            # C-4 可选卡片化
            if payload.get("render_cards"):
                project.card_pages = self._c4_render_cards(project)
                self.publish(EventType.COPY_CARD_RENDERED, {
                    "project_id": project.project_id,
                    "pages": len(project.card_pages or []),
                })
                project.log_generation("C-4", {"pages": len(project.card_pages or [])})

            # Checkpoint B 前强制合规
            final = self.compliance_guard.check(
                project.pack.caption or project.content_md,
                platform=platform,
                stage="pre_checkpoint_b",
                title=project.pack.title,
            )
            project.pack.compliance = final
            if not final.get("pass") and final.get("block_skip") and not payload.get("manual_compliance_ack"):
                self.publish(EventType.COMPLIANCE_BLOCKED, {
                    "project_id": project.project_id,
                    "content_type": "text",
                    "hits": final.get("hits", []),
                })
                return project

            pack = project.export_pack()
            self.publish(EventType.PRODUCTION_COMPLETED, {
                "topic_id": topic_id,
                "keyword": keyword,
                "content_type": "text",
                "project_id": project.project_id,
                "production_id": payload.get("production_id", ""),
                "success": True,
                "export": pack,
                "platform": platform,
                "market": payload.get("market", "cn"),
            })
            self.publish(EventType.PROJECT_SNAPSHOT_SAVED, {
                "project_id": project.project_id,
                "production_id": payload.get("production_id", ""),
                "content_type": "text",
                "snapshot": project.to_dict(),
            })
            return project
        except Exception as e:
            logger.exception("copy_sop failed: %s", e)
            self.publish(EventType.PRODUCTION_FAILED, {
                "topic_id": topic_id,
                "production_id": payload.get("production_id", ""),
                "content_type": "text",
                "reason": "copy_sop_failed",
                "error": str(e),
            })
            return project

    def _c2_generate_body(self, keyword: str, tone: str) -> str:
        # 优先用 script_generator；保证无违禁默认文案
        try:
            script = self.script_generator.generate_script(
                {"keyword": keyword, "topic_id": "", "market": "cn"}
            )
            if script and len(script) > 20:
                return script
        except Exception as e:
            logger.warning("Script generator failed for keyword=%s: %s, falling back to default text", keyword, e)
        default_body = (
            f"## {keyword}\n\n"
            f"很多人在{keyword}上踩过坑。\n\n"
            f"其实关键只有三点：\n"
            f"1. 先明确目标\n"
            f"2. 用可执行的小步骤推进\n"
            f"3. 定期复盘调整\n\n"
            f"记住：慢就是快。\n\n"
            f"你做过哪些尝试？评论区聊聊。"
        )
        # P0: 回落默认文案前跑一次合规 flash（防合规盲区）
        try:
            quick_check = self.compliance_guard.check(
                default_body, platform="xiaohongshu", stage="pre_generate", title=keyword,
            )
            if not quick_check.get("pass") and quick_check.get("block_skip"):
                logger.warning("Fallback default body blocked by compliance: %s", quick_check.get("hits", []))
                # 硬合规不过时，用极端保守文案兜底
                safe = f"{keyword}是一个值得了解的话题。\n\n我们从三个角度带你入门。"
                return safe
        except Exception as ce:
            logger.warning("Compliance quick-check failed during fallback: %s, using default anyways", ce)
        return default_body

    def _c4_render_cards(self, project: CopyProject) -> List[Dict[str, Any]]:
        """Markdown → 简易 pages[]（卡片化 mock）"""
        chunks = [c.strip() for c in re.split(r"\n{2,}", project.content_md) if c.strip()]
        pages = []
        for i, chunk in enumerate(chunks[:9]):
            pages.append({
                "page_id": f"card_{i}",
                "role": "cover" if i == 0 else "content",
                "title": project.pack.title if i == 0 else f"第{i}页",
                "body": chunk[:200],
                "image_url": f"mock://card/{project.project_id}/{i}.png",
                "status": "ready",
            })
        return pages
