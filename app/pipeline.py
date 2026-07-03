"""全链路编排 — 运维入口

提供:
- build_agents: 构建五 Agent(Topic/Produce/Schedule/Review/Knowledge)并接入 EventBus
- run_once: 跑一次完整链路(注入选题 → 跑完四阶段), 返回结构化摘要
- health_check / drain_dead_letters: 基于 EventBus 死信队列的可观测性

dry_run=True 时使用 Mock 后端(不触网), 可直接本地验证链路;
生产环境(dry_run=False)自动从 configs/api_keys.yaml 构造真实后端注入:
- 视频生成: YunwuVideoClient（Kling/Doubao/Seedance/Sora 等 7 模型统一代理）
- 脚本生成: LLMScriptGenerator (讯飞 LLM)
- TTS 配音: EdgeTTSBackend (微软 Edge TTS)
- 画面生成: RealVisualGenerator (YunwuVideoClient)
- 音画合成: RealComposer (FFmpeg)
- 平台分发: HTTPPlatformClient (从 platforms.yaml 读凭证)
"""
from __future__ import annotations

import logging
from typing import Optional

from app.event_bus import EventBus, EventType
from app.agents.topic_agent import TopicAgent
from app.agents.produce_agent import ProduceAgent, MockVideoBackend, MockScriptGenerator
from app.agents.schedule_agent import ScheduleAgent, MockPublishingClient
from app.agents.review_agent import ReviewAgent
from app.agents.knowledge_agent import KnowledgeAgent
from app.agents.data_collection_agent import DataCollectionAgent
from app.agents.strategy_agent import StrategyAgent
from app.agents.trend_analyzer import TrendAnalyzer
from app.agents.data_sync_agent import DataSyncAgent
from app.data.collector_ai_hotspots import AIHotspotCollector
from app.knowledge import SimpleKnowledgeRepository
from app.overseas.compliance import ComplianceFilter
from app.overseas.market_registry import MarketRegistry

logger = logging.getLogger(__name__)


def build_agents(
    configs: dict,
    bus: Optional[EventBus] = None,
    dry_run: bool = True,
    compliance_filter: Optional[ComplianceFilter] = None,
    market_registry: Optional[MarketRegistry] = None,
    knowledge_repo: Optional[object] = None,
    video_backend: Optional[object] = None,
    publishing_client: Optional[object] = None,
    translation_layer: Optional[object] = None,
    # v6: 真实后端组件（dry_run=False 时自动构造，也可显式注入覆盖）
    script_generator: Optional[object] = None,
    tts_backend: Optional[object] = None,
    visual_generator: Optional[object] = None,
    composer: Optional[object] = None,
):
    """构建并接入五 Agent（+ 知识沉淀 Agent 闭环）

    v6 变更:
    - dry_run=False 时自动从 configs 构造真实后端（脚本/TTS/画面/合成/分发）
    - 仍支持显式注入覆盖自动构造的后端
    - 缺少必要凭证时 fail-closed（抛 ConfigError，不静默回退 mock）
    """
    bus = bus or EventBus.get_instance()
    compliance = compliance_filter or ComplianceFilter()
    registry = market_registry or MarketRegistry()

    # ── 知识库：按配置选择持久化实现 ──
    knowledge_cfg = configs.get("knowledge", {})
    repo = knowledge_repo or _build_knowledge_repo(knowledge_cfg, dry_run)

    knowledge_agent = KnowledgeAgent(
        config=knowledge_cfg, bus=bus, repo=repo
    )
    topic = TopicAgent(
        config=configs.get("topic", {}),
        prior_winner_lookup=knowledge_agent.is_prior_winner,
        bus=bus,
    )

    # ── v6: 读取 API 凭证（dry_run 不需要，但提前读取避免重复） ──
    api_keys = configs.get("api_keys", {})
    proxy_url = api_keys.get("proxy_url", "")

    # ── 视频后端：dry_run 用 Mock，生产自动构造或显式注入 ──
    if dry_run:
        backend = video_backend or MockVideoBackend()
    else:
        if video_backend is None:
            # v6: 自动从 api_keys 构造 RealVideoBackend
            backend = _build_video_backend(api_keys, proxy_url)
        else:
            backend = video_backend

    # ── v6: 真实后端组件构造 ──
    _tts = tts_backend
    _visual = visual_generator
    _composer = composer
    _script_gen = script_generator

    if not dry_run:
        # 脚本生成器：LLM
        if _script_gen is None:
            _script_gen = _build_script_generator(api_keys, proxy_url)

        # TTS 后端：EdgeTTS
        if _tts is None:
            _tts = _build_tts_backend(api_keys, proxy_url)

        # 画面生成器：YunwuVideoClient
        if _visual is None:
            _visual = _build_visual_generator(api_keys, proxy_url)

        # 合成器：FFmpeg
        if _composer is None:
            _composer = _build_composer(api_keys)

    # ── 翻译层：dry_run 用 Mock，生产注入真实 TranslationLayer ──
    from app.overseas.translation import TranslationLayer
    if dry_run:
        class _MockTranslationProvider:
            def translate(self, text: str, target_lang: str, source_lang: str = "auto") -> str:
                return f"[{target_lang}]{text}"
            def detect_language(self, text: str) -> str:
                return "zh"
        tl = translation_layer or TranslationLayer(_MockTranslationProvider(), config={"target_lang": "en"})
    else:
        tl = translation_layer

    produce = ProduceAgent(
        config=configs.get("templates", {}),
        backend=backend,
        script_generator=_script_gen,
        compliance_filter=compliance,
        market_registry=registry,
        translation_layer=tl,
        tts_backend=_tts,
        visual_generator=_visual,
        composer=_composer,
        bus=bus,
    )

    # ── 发布客户端：dry_run 用 Mock，生产从 platforms.yaml 构造 ──
    if dry_run:
        client = publishing_client or MockPublishingClient()
    else:
        if publishing_client is None:
            client = _build_publishing_client(configs)
        else:
            client = publishing_client

    schedule = ScheduleAgent(
        markets_config=configs.get("markets", {}),
        client=client,
        market_registry=registry,
        bus=bus,
    )
    review = ReviewAgent(config=configs.get("review_weights", {}), bus=bus)

    # ── v6: 数据层 Agent（数据采集 + 战略审核 + 趋势分析 + 反馈同步）──
    strategy_agent = StrategyAgent(config=configs.get("strategy", {}), bus=bus)
    trend_analyzer = TrendAnalyzer(config=configs.get("trend", {}), bus=bus)
    data_sync_agent = DataSyncAgent(config=configs.get("sync", {}), bus=bus)

    # v6: DataCollectionAgent — 接入AI热点采集器
    data_collection = DataCollectionAgent(bus=bus)
    data_collection.add_collector(AIHotspotCollector())

    agents = {
        "topic": topic,
        "produce": produce,
        "schedule": schedule,
        "review": review,
        "knowledge": knowledge_agent,
        # v6: 数据层 Agent
        "data_collection": data_collection,
        "strategy": strategy_agent,
        "trend": trend_analyzer,
        "data_sync": data_sync_agent,
    }
    for a in agents.values():
        a.start()
    return agents


# ── v6: 真实后端工厂 ──

def _build_script_generator(api_keys: dict, proxy_url: str = ""):
    """从 api_keys 配置构造 LLMScriptGenerator"""
    from app.production.llm_script_generator import (
        LLMScriptGenerator, ScriptGenConfigError,
    )
    llm_cfg = api_keys.get("llm", {})
    # 优先用讯飞
    xfyun_cfg = llm_cfg.get("xfyun", llm_cfg.get("deepseek", llm_cfg))
    cfg = dict(xfyun_cfg)
    if proxy_url:
        cfg.setdefault("proxy_url", proxy_url)
    try:
        gen = LLMScriptGenerator(
            api_key=cfg.get("api_key", ""),
            base_url=cfg.get("base_url", ""),
            model=cfg.get("model", ""),
            proxy_url=cfg.get("proxy_url", ""),
        )
        logger.info("LLMScriptGenerator constructed (model=%s)", cfg.get("model", "default"))
        return gen
    except ScriptGenConfigError:
        logger.warning("No LLM api_key configured, falling back to MockScriptGenerator")
        return None  # ProduceAgent 会用 MockScriptGenerator 兜底


def _build_tts_backend(api_keys: dict, proxy_url: str = ""):
    """从 api_keys 配置构造 EdgeTTSBackend"""
    from app.production.real_tts import EdgeTTSBackend, TTSConfigError
    tts_cfg = api_keys.get("tts", {})
    cfg = dict(tts_cfg)
    if proxy_url:
        cfg.setdefault("proxy_url", proxy_url)
    try:
        backend = EdgeTTSBackend(
            voice=cfg.get("voice", ""),
            rate=cfg.get("rate", "+0%"),
            volume=cfg.get("volume", "+0%"),
            output_dir=cfg.get("output_dir", ""),
            proxy_url=cfg.get("proxy_url", ""),
        )
        logger.info("EdgeTTSBackend constructed (voice=%s)", cfg.get("voice", "default"))
        return backend
    except TTSConfigError as e:
        logger.warning("EdgeTTS config error: %s, TTS will use mock fallback", e)
        return None


def _build_visual_generator(api_keys: dict, proxy_url: str = ""):
    """从 api_keys 配置构造 RealVisualGenerator（YunwuVideoClient）"""
    from app.production.yunwu_video_client import build_yunwu_client, VideoGenConfigError
    from app.production.real_visual_generator import RealVisualGenerator
    video_cfg = api_keys.get("video_generation", {})
    cfg = dict(video_cfg)
    if proxy_url:
        cfg.setdefault("proxy_url", proxy_url)
    try:
        client = build_yunwu_client(cfg, proxy_url=cfg.get("proxy_url", ""))
        gen = RealVisualGenerator(
            video_client=client,
            proxy_url=cfg.get("proxy_url", ""),
            default_model=cfg.get("default_model", "kling"),
        )
        logger.info("RealVisualGenerator constructed (models=%s)", client.list_models())
        return gen
    except VideoGenConfigError:
        logger.warning("No video generation api_key configured, visuals will use mock fallback")
        return None


def _build_composer(api_keys: dict):
    """从 api_keys 配置构造 RealComposer"""
    from app.production.real_composer import RealComposer
    comp_cfg = api_keys.get("composition", {})
    return RealComposer(
        output_dir=comp_cfg.get("output_dir", ""),
        ffmpeg_path=comp_cfg.get("ffmpeg_path", "ffmpeg"),
        timeout=int(comp_cfg.get("timeout", 600)),
    )


def _build_video_backend(api_keys: dict, proxy_url: str = ""):
    """从 api_keys 配置构造 RealVideoBackend（v3 SOP，厂家直连/ yunwu 代理）"""
    from app.production.real_video_backend import build_real_video_backend
    from app.production.yunwu_video_client import VideoGenConfigError
    video_cfg = api_keys.get("video_generation", {})
    cfg = dict(video_cfg)
    if proxy_url:
        cfg.setdefault("proxy_url", proxy_url)
    try:
        backend = build_real_video_backend(cfg, proxy_url=cfg.get("proxy_url", ""))
        logger.info("RealVideoBackend constructed (backend=%s, default_model=%s)",
                    cfg.get("backend", "generic"), cfg.get("default_model", "kling"))
        return backend
    except VideoGenConfigError:
        raise ConfigError(
            "生产模式(dry_run=False)视频生成需要配置可用厂家 API Key (fail-closed)。\n"
            "请在 configs/api_keys.yaml → video_generation 中设置 backend='generic' 并至少启用一个厂家：\n"
            "  providers:\n"
            "    kling:\n"
            "      enabled: true\n"
            "      base_url: '<厂家官方 T2V 接口>'\n"
            "      api_key: '${KLING_API_KEY}'\n"
            "      model: '<model name>'\n"
            "（或使用 backend='yunwu' 填 yunwu_api_key）"
        )


def _build_publishing_client(configs: dict):
    """从 platforms.yaml 构造真实发布客户端（多平台聚合）"""
    from app.publishing_http import build_real_publisher, ConfigurationError

    platforms_cfg = configs.get("platforms", {})
    # 收集所有 enabled 平台，构造第一个可用的发布器
    for platform_name, plat_cfg in platforms_cfg.get("platforms", {}).items():
        if not plat_cfg.get("enabled", False):
            continue
        if not plat_cfg.get("api_key") or not plat_cfg.get("base_url"):
            logger.warning("Platform '%s' enabled but missing api_key/base_url, skipping", platform_name)
            continue
        try:
            publisher = build_real_publisher(platform_name, dict(plat_cfg))
            logger.info("Real publisher constructed for platform: %s", platform_name)
            return publisher
        except ConfigurationError as e:
            logger.warning("Failed to build publisher for '%s': %s", platform_name, e)

    # 没有可用平台 → fail-closed
    raise ConfigError(
        "生产模式(dry_run=False)需要至少一个平台配置 api_key + base_url。"
        "请在 configs/platforms.yaml 中启用平台并填写凭证。"
    )


def _build_knowledge_repo(knowledge_cfg: dict, dry_run: bool = True):
    """按配置选择知识库持久化实现

    configs/knowledge.yaml:
      storage:
        type: sqlite  → SQLiteKnowledgeRepository(db_path=...)
        type: memory  → SimpleKnowledgeRepository（默认，重启丢失）
    """
    storage = knowledge_cfg.get("storage", {})
    storage_type = storage.get("type", "memory")
    if not dry_run and storage_type == "memory":
        logger.warning(
            "knowledge.storage.type='memory' — knowledge will be LOST on restart. "
            "For production, set 'type: sqlite' in configs/knowledge.yaml"
        )
    if storage_type == "sqlite":
        from app.knowledge import SQLiteKnowledgeRepository
        db_path = storage.get("db_path", "data/knowledge.db")
        return SQLiteKnowledgeRepository(db_path=db_path)
    return SimpleKnowledgeRepository()


def run_once(
    configs: dict,
    dry_run: bool = True,
    topic_seeds: Optional[list[dict]] = None,
    bus: Optional[EventBus] = None,
    compliance_filter: Optional[ComplianceFilter] = None,
    market_registry: Optional[MarketRegistry] = None,
    knowledge_repo: Optional[object] = None,
) -> dict:
    """跑一次完整链路, 返回结构化摘要

    Args:
        configs: 配置字典(含 topic/templates/markets/review)
        dry_run: True 使用 Mock 后端(不触网)
        topic_seeds: 注入的选题列表; 缺省使用内置示例选题
        bus: 复用/新建 EventBus
        compliance_filter / market_registry: 注入自定义实例(默认内置)
        knowledge_repo: 注入共享知识库(跨周期沉淀); 缺省每次新建
    """
    bus = bus or EventBus.get_instance()
    agents = build_agents(
        configs, bus=bus, dry_run=dry_run,
        compliance_filter=compliance_filter, market_registry=market_registry,
        knowledge_repo=knowledge_repo,
    )
    bus.clear_dead_letters()

    # 事件 spy
    events: list[tuple[EventType, dict]] = []
    for et in EventType:
        bus.subscribe("pipeline_spy", [et], lambda e, _et=et: events.append((_et, e.payload)))

    seeds = topic_seeds or [_default_seed()]
    bus.publish(EventType.DATA_COLLECTED, {"topics": seeds})

    # 汇总
    def count(t):
        return sum(1 for et, _ in events if et == t)

    summary = {
        "dry_run": dry_run,
        "topics_in": len(seeds),
        "topic_selected": count(EventType.TOPIC_SELECTED),
        "production_completed": count(EventType.PRODUCTION_COMPLETED),
        "production_failed": count(EventType.PRODUCTION_FAILED),
        "content_published": count(EventType.CONTENT_PUBLISHED),
        "schedule_failed": count(EventType.SCHEDULE_FAILED),
        "review_completed": count(EventType.REVIEW_COMPLETED),
        "dead_letters": bus.dead_letter_count(),
        "published_platforms": sorted({
            p.get("platform")
            for et, p in events
            if et == EventType.CONTENT_PUBLISHED and p.get("platform")
        }),
    }
    return summary


def _default_seed() -> dict:
    return {
        "keyword": "比熊的打工日记",
        "topic_id": "seed_001",
        "H_history": 0.9, "R_hot": 0.9, "T_match": 0.9, "U_fit": 0.9,
        "market": "cn", "platform": "douyin",
        "penalties": [],
    }


def health_check(bus: Optional[EventBus] = None) -> dict:
    """系统健康检查: 死信队列 + 各阶段事件是否曾在审计日志出现"""
    bus = bus or EventBus.get_instance()
    audit = bus.get_audit_log()
    seen = {e["type"] for e in audit}
    return {
        "dead_letters": bus.dead_letter_count(),
        "dead_letter_sample": [
            {"event_type": d.type.value, "error": d.error_type}
            for d in bus.get_dead_letters()[:5]
        ],
        "events_seen": sorted(seen),
        "ok": bus.dead_letter_count() == 0,
    }


def drain_dead_letters(bus: Optional[EventBus] = None) -> list[dict]:
    """导出并清空死信队列(运维排查用)"""
    bus = bus or EventBus.get_instance()
    letters = [d.to_dict() for d in bus.get_dead_letters()]
    bus.clear_dead_letters()
    return letters


class ConfigError(Exception):
    """启动配置校验失败 (fail-fast)"""


def validate_configs(configs: dict) -> None:
    """启动前校验关键配置，违反即抛 ConfigError（含可执行信息）

    校验项:
    1. 必需 section: topic / templates / markets / review
    2. templates 至少有一个 enabled=True 的模板（否则 ProduceAgent 无模板可用）
    """
    required_sections = {"topic", "templates", "markets", "review"}
    missing = required_sections - set(configs.keys())
    if missing:
        raise ConfigError(f"启动配置缺失必需 section: {sorted(missing)}")

    templates_cfg = configs.get("templates", {})
    templates = templates_cfg.get("templates", templates_cfg.get("templates", []))
    enabled = [t for t in templates if t.get("enabled", False)]
    if not enabled:
        raise ConfigError(
            "启动配置错误: templates 中无 enabled=True 的模板，"
            "ProduceAgent 无法选择模板。请在 configs/templates.yaml 中启用至少一个模板。"
        )
