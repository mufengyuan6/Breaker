"""FastAPI 应用入口（Design 1.3/7/11）

API 端点:
- /api/health — 健康检查
- /api/user/interest — 提交用户兴趣（Screen 0）
- /api/user/identity — 获取身份配置
- /api/topics/strategy — 获取今日选题策略（Screen 1）
- /api/topics/select — 采纳选题（Checkpoint A）
- /api/productions/queue — 获取生产队列（Screen 2）
- /api/productions/{id}/approve — 审核通过（Checkpoint B）
- /api/productions/style-registry — 获取风格注册表
- /api/reviews/weekly — 获取周复盘报告（Screen 3）
- /api/reviews/apply — 应用下周建议
- v5.1:
  - POST /api/production/run — 启动生产（content_type 分流）
  - GET/PUT /api/productions/{id}/outline — 图文大纲
  - POST /api/productions/{id}/pages/{page_id}/retake — 单页重绘
  - GET /api/productions/{id}/copy-pack — 配文/文案出口包
- v6.1 互操作:
  - POST /api/productions/{id}/export-timeline — SceneGraph 标准导出
  - POST /api/productions/{id}/retake-from-phase — Phase 级 Retake
  - GET /api/productions/{id}/cost-breakdown — 费用追踪三级下钻

静态文件：生产模式自动提供前端 SPA（frontend/dist/）
WebSocket：/ws/productions/{id} — 生产进度实时推送（Screen 2）
  v5.1：按 content_type 分流；图文 type=page 按 page_id 推送 generating/ready
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.api.data_provider import DataProvider

logger = logging.getLogger(__name__)

app = FastAPI(
    title="破浪·Breaker API",
    description="AI 短视频自动生产与运营平台",
    version="1.0.0",
)

# v6: 注册DataCollectionAgent路由（延迟导入避免循环依赖）
from app.api.data_collection_routes import (
    router as data_collection_router,
    set_data_collection_agent,
)
app.include_router(data_collection_router)


# ── v6: 启动时初始化 DataCollectionAgent ──
@app.on_event("startup")
async def startup_data_collection():
    """API 启动时初始化 DataCollectionAgent，立即采集一次 + 启动定时调度"""
    try:
        from app.agents.data_collection_agent import DataCollectionAgent
        from app.data.collector_ai_hotspots import AIHotspotCollector

        agent = DataCollectionAgent()
        collector = AIHotspotCollector(proxy_url="http://127.0.0.1:7890")
        agent.add_collector(collector)
        set_data_collection_agent(agent)

        # 先立即采集一次（后台执行，不阻塞API启动）
        import asyncio
        asyncio.ensure_future(agent.collect_once())

        # 然后启动定时调度器（每4小时）
        asyncio.ensure_future(agent.start_scheduler())

        logger.info("DataCollectionAgent initialized: immediate collection + 4h scheduler started")
    except Exception as e:
        logger.warning("DataCollectionAgent startup failed: %s (continue without it)", e)


# ============== Pydantic 模型 ==============

class InterestRequest(BaseModel):
    """用户兴趣提交（Screen 0）"""
    user_id: str
    interests: List[str] = Field(default_factory=list)
    swipe_likes: List[str] = Field(default_factory=list, description="刷一刷喜欢的卡片ID")
    swipe_dislikes: List[str] = Field(default_factory=list, description="刷一刷不喜欢的卡片ID")


class InterestResponse(BaseModel):
    status: str = "ok"
    identity_id: str = ""
    message: str = ""


class IdentityResponse(BaseModel):
    user_id: str
    niche: str = ""
    style: str = ""
    trust_level: str = "L1"
    interests: List[str] = Field(default_factory=list)


class TopicStrategyResponse(BaseModel):
    date: str = ""
    topics: List[Dict[str, Any]] = Field(default_factory=list)
    strategy_note: str = ""


class TopicSelectRequest(BaseModel):
    topic_id: str
    user_id: str = ""


class TopicSelectResponse(BaseModel):
    status: str = "ok"
    production_id: str = ""
    message: str = ""


class ProductionQueueResponse(BaseModel):
    active: List[Dict[str, Any]] = Field(default_factory=list)
    completed: List[Dict[str, Any]] = Field(default_factory=list)
    queue: List[Dict[str, Any]] = Field(default_factory=list)
    total: int = 0


class ApproveRequest(BaseModel):
    user_id: str = ""
    notes: str = ""


class ApproveResponse(BaseModel):
    status: str = "ok"
    message: str = ""


class StyleRegistryResponse(BaseModel):
    engines: List[Dict[str, Any]] = Field(default_factory=list)
    styles: List[Dict[str, Any]] = Field(default_factory=list)


class WeeklyReviewResponse(BaseModel):
    period_start: str = ""
    period_end: str = ""
    metrics: Dict[str, Any] = Field(default_factory=dict)
    top_topics: List[Dict[str, Any]] = Field(default_factory=list)
    suggestions: List[Dict[str, Any]] = Field(default_factory=list)


class ApplySuggestionRequest(BaseModel):
    suggestion_ids: List[str] = Field(default_factory=list)
    user_id: str = ""


class ApplySuggestionResponse(BaseModel):
    status: str = "ok"
    applied: int = 0
    message: str = ""


class DataSourceStatusResponse(BaseModel):
    """数据源状态（Screen 1 — 策略栏顶部数据源指示器）"""
    sources: List[Dict[str, Any]] = Field(default_factory=list)
    degraded_count: int = 0
    ok_count: int = 0


class LineageResponse(BaseModel):
    """生产溯源（Screen 3 — 最火选题卡片底部展开）"""
    task_id: str = ""
    records: List[Dict[str, Any]] = Field(default_factory=list)
    total_steps: int = 0


class FeatureFlagResponse(BaseModel):
    """功能权限（Screen 3 — 复盘底部权限面板）"""
    trust_level: str = "L1"
    flags: Dict[str, bool] = Field(default_factory=dict)


# ============== 数据层协议（移入 app/api/data_provider.py） ==============
from app.api.data_provider import DataProvider


# 默认数据提供者（内存实现，含完整 mock 数据）
from app.api.mem_provider import MemDataProvider
from app.api.real_data_provider import create_data_provider
from app.api.data_collection_routes import set_data_collection_agent

# 通过环境变量切换：BREAKER_REAL_DATA=1 启用真实数据
_default_provider: DataProvider = (
    create_data_provider() if os.getenv("BREAKER_REAL_DATA") else MemDataProvider()
)


def set_data_provider(provider: DataProvider) -> None:
    """设置数据提供者（用于测试注入）"""
    global _default_provider
    _default_provider = provider


def get_provider() -> DataProvider:
    return _default_provider


# ============== API 端点 ==============

@app.get("/api/health")
async def health_check():
    """健康检查"""
    return {"status": "ok", "service": "breaker-api"}


@app.post("/api/user/interest", response_model=InterestResponse)
async def submit_interest(req: InterestRequest):
    """提交用户兴趣（Screen 0 刷一刷）"""
    provider = get_provider()
    identity_id = provider.save_user_interest(
        req.user_id, req.interests, req.swipe_likes, req.swipe_dislikes
    )
    return InterestResponse(status="ok", identity_id=identity_id,
                            message="兴趣已保存")


@app.get("/api/user/identity", response_model=IdentityResponse)
async def get_identity(user_id: str = Query(...)):
    """获取身份配置"""
    provider = get_provider()
    data = provider.get_user_identity(user_id)
    if data is None:
        raise HTTPException(status_code=404, detail="User not found")
    return IdentityResponse(
        user_id=user_id,
        niche=data.get("niche", ""),
        style=data.get("style", ""),
        trust_level=data.get("trust_level", "L1"),
        interests=data.get("interests", []),
    )


@app.get("/api/topics/strategy", response_model=TopicStrategyResponse)
async def get_topic_strategy(date: str = Query("", description="日期 YYYY-MM-DD")):
    """获取今日选题策略 — 合并真实热点 + Mock 选题"""
    provider = get_provider()
    topics = provider.get_topic_strategy(date)

    # v6: 注入真实 AI 热点数据（合并到选题列表顶部）
    try:
        from app.api.data_collection_routes import get_data_collection_agent
        dc_agent = get_data_collection_agent()
        if dc_agent:
            last_data = getattr(dc_agent, "_last_collected_data", None)
            if last_data and last_data.hot_topics:
                real_topics = []
                for ht in last_data.hot_topics[:8]:
                    real_topics.append({
                        "id": ht.id,
                        "keyword": ht.title[:50],
                        "title": ht.title[:80],
                        "source": ht.source,
                        "score": ht.heat_score / 100,
                        "heat_score": ht.heat_score,
                        "content": ht.content[:200],
                        "tags": ht.tags,
                        "url": ht.url,
                        "H_history": ht.heat_score / 100,
                        "R_hot": ht.heat_score / 100,
                        "T_match": 0.75,
                        "U_fit": 0.7,
                        "market": "cn",
                        "platform": "douyin",
                        "penalties": [],
                        "data_type": "real_hotspot",  # 标记为真实数据
                    })
                # 真实热点置顶
                topics = real_topics + topics
    except Exception as e:
        logger.warning("Failed to merge real hotspots: %s", e)

    return TopicStrategyResponse(date=date, topics=topics)


@app.post("/api/topics/select", response_model=TopicSelectResponse)
async def select_topic(req: TopicSelectRequest):
    """采纳选题（Checkpoint A）

    默认经 AgentBridge 发布 TOPIC_SELECTED → ProduceAgent；
    BREAKER_AGENT_BRIDGE=0 时退回纯 Mem 假数据。
    """
    provider = get_provider()
    production_id = provider.select_topic(req.topic_id, req.user_id)

    message = "选题已采纳，进入生产队列"
    try:
        from app.api.agent_bridge import AgentBridge, bridge_enabled
        if bridge_enabled():
            bridge = AgentBridge.get_instance()
            bridge.configure(get_provider)
            topic = None
            # 从 Mem 队列反查刚创建的记录 / 选题
            if hasattr(provider, "_topics"):
                for t in provider._topics:
                    if t.get("id") == req.topic_id or t.get("topic_id") == req.topic_id:
                        topic = dict(t)
                        break
            if topic is None:
                topic = {
                    "id": req.topic_id,
                    "topic_id": req.topic_id,
                    "keyword": req.topic_id,
                    "content_type": "image_text",
                    "score": 0.9,
                }
            # 若 Mem select 已写入 content_type，优先用
            if hasattr(provider, "_productions"):
                rec = provider._productions.get(production_id) or {}
                if rec.get("content_type"):
                    topic["content_type"] = rec["content_type"]
                    topic["format"] = rec.get("format") or rec["content_type"]
                if rec.get("topic_keyword"):
                    topic["keyword"] = rec["topic_keyword"]
            # 图文默认 auto_confirm；视频 audio_driven
            bridge.select_and_produce(
                production_id=production_id,
                topic=topic,
                user_id=req.user_id,
                auto_confirm_outline=True,
            )
            message = "选题已采纳，AgentBridge 已触发生产"
    except Exception as e:
        logger.warning("AgentBridge select_topic fallback: %s", e)

    return TopicSelectResponse(status="ok", production_id=production_id,
                               message=message)


@app.get("/api/topics/data-sources", response_model=DataSourceStatusResponse)
async def get_data_sources():
    """获取数据源状态（Screen 1 — 策略栏数据源指示器）

    返回所有数据源的 CircuitBreaker 状态（ok/degraded/tripped），
    供前端显示实时数据源健康度。
    """
    provider = get_provider()
    sources = provider.get_data_sources()
    ok = sum(1 for s in sources if s.get("status") == "ok")
    degraded = sum(1 for s in sources if s.get("status") in ("degraded", "tripped"))
    return DataSourceStatusResponse(sources=sources, degraded_count=degraded, ok_count=ok)


@app.get("/api/productions/queue", response_model=ProductionQueueResponse)
async def get_production_queue():
    """获取生产队列（Screen 2）"""
    provider = get_provider()
    queue = provider.get_production_queue()
    return ProductionQueueResponse(
        active=queue.get("active", []),
        completed=queue.get("completed", []),
        queue=queue.get("queue", []),
        total=queue.get("total", 0),
    )


@app.post("/api/productions/{prod_id}/approve", response_model=ApproveResponse)
async def approve_production(prod_id: str, req: ApproveRequest):
    """审核通过（Checkpoint B）

    先经 DataProvider 校验闸门（无效 id 返回 False → 400，不进入排期）；
    通过后再经 AgentBridge 触发 ScheduleAgent 排期 → 写回 Mem。
    BREAKER_AGENT_BRIDGE=0 时退回纯 Mem 标记（不再排期）。
    """
    provider = get_provider()
    # Mem 校验闸门：无效 id 由 provider 返回 False（如测试 Mock），不进入排期
    approved = provider.approve_production(prod_id, req.user_id, req.notes)
    scheduled_at = None
    if approved:
        try:
            from app.api.agent_bridge import AgentBridge, bridge_enabled
            if bridge_enabled():
                bridge = AgentBridge.get_instance()
                bridge.configure(get_provider)
                result = bridge.approve_and_schedule(prod_id, req.user_id, req.notes)
                scheduled_at = result.get("scheduled_at")
        except Exception as e:
            logger.warning("AgentBridge approve fallback: %s", e)
    else:
        raise HTTPException(status_code=400, detail="Approval failed")
    message = "审核通过" + ("，已排期" if scheduled_at else "")
    return ApproveResponse(status="ok", message=message)


@app.get("/api/productions/style-registry", response_model=StyleRegistryResponse)
async def get_style_registry():
    """获取风格注册表"""
    provider = get_provider()
    data = provider.get_style_registry()
    return StyleRegistryResponse(
        engines=data.get("engines", []),
        styles=data.get("styles", []),
    )


@app.get("/api/reviews/lineage/{task_id}", response_model=LineageResponse)
async def get_lineage(task_id: str):
    """获取生产溯源（Screen 3 — 最火选题卡片底部展开）

    返回某生产任务的完整四阶段血缘链：
    选题解构 → 分镜 → 渲染 → 质量校验。
    每步记录 input/output/metadata。
    """
    provider = get_provider()
    data = provider.get_lineage(task_id)
    return LineageResponse(
        task_id=task_id,
        records=data.get("records", []),
        total_steps=data.get("total_steps", 0),
    )


@app.get("/api/reviews/feature-flags", response_model=FeatureFlagResponse)
async def get_feature_flags(user_id: str = Query("default")):
    """获取功能权限（Screen 3 — 复盘底部权限面板）

    返回当前信任等级下所有功能开关状态：
    auto_publish / skip_checkpoint_b / ab_test_auto_apply / ...
    L2 用户可手动覆盖部分开关。
    """
    provider = get_provider()
    data = provider.get_feature_flags(user_id)
    return FeatureFlagResponse(
        trust_level=data.get("trust_level", "L1"),
        flags=data.get("flags", {}),
    )


@app.get("/api/reviews/weekly", response_model=WeeklyReviewResponse)
async def get_weekly_review(
    start: str = Query(..., description="开始日期 YYYY-MM-DD"),
    end: str = Query(..., description="结束日期 YYYY-MM-DD"),
):
    """获取周复盘报告（Screen 3）"""
    provider = get_provider()
    data = provider.get_weekly_review(start, end)
    return WeeklyReviewResponse(
        period_start=start,
        period_end=end,
        metrics=data.get("metrics", {}),
        top_topics=data.get("top_topics", []),
        suggestions=data.get("suggestions", []),
    )


@app.post("/api/reviews/apply", response_model=ApplySuggestionResponse)
async def apply_suggestions(req: ApplySuggestionRequest):
    """应用下周建议"""
    provider = get_provider()
    applied = provider.apply_suggestions(req.suggestion_ids, req.user_id)
    return ApplySuggestionResponse(status="ok", applied=applied,
                                   message=f"已应用 {applied} 条建议")


# ============== v3 新增：安全过滤 / LLM路由 / 全链路追踪 / 分层记忆 API ==============

class GuardStatusResponse(BaseModel):
    """安全过滤统计（v3）"""
    total_checked: int = 0
    blocked_count: int = 0
    blocked_by_reason: Dict[str, int] = Field(default_factory=dict)
    guard_active: bool = True


class LLMRouteStatusResponse(BaseModel):
    """LLM 路由状态（v3）"""
    enabled: bool = True
    available_tiers: List[str] = Field(default_factory=list)
    task_types: List[str] = Field(default_factory=list)


class TraceResponse(BaseModel):
    """全链路追踪（v3）"""
    trace_id: str = ""
    overview: Dict[str, Any] = Field(default_factory=dict)
    steps: List[Dict[str, Any]] = Field(default_factory=list)


class MemoryShortResponse(BaseModel):
    """短期记忆（v3）"""
    user_id: str = ""
    memory_type: str = ""
    items: List[Dict[str, Any]] = Field(default_factory=list)
    total: int = 0


class MemoryLongResponse(BaseModel):
    """长期记忆（v3）"""
    user_id: str = ""
    memory_type: str = ""
    items: List[Dict[str, Any]] = Field(default_factory=list)
    total: int = 0


# ============== v4 新增 Pydantic 模型 ==============

class PersonalRecommendResponse(BaseModel):
    """个人专属推荐（v4）"""
    user_id: str = ""
    recommendations: List[Dict[str, Any]] = Field(default_factory=list)
    recommendation_reason: str = ""
    timestamp: str = ""

class DraftConfirmRequest(BaseModel):
    """确认初稿（v4 权力交接）"""
    production_id: str
    user_id: str = ""
    confirmed: bool = True
    edits: List[Dict[str, Any]] = Field(default_factory=list)
    model: str = ""  # v6.1: 视频模型 (kling/doubao/seedance/...)

class DraftConfirmResponse(BaseModel):
    production_id: str = ""
    status: str = "confirmed"
    mode: str = "production_mode"
    message: str = ""

class WorksListItem(BaseModel):
    """作品列表项"""
    id: str = ""
    title: str = ""
    topic_keyword: str = ""
    status: str = ""
    platform: str = ""
    published_at: Optional[str] = None
    metrics: Dict[str, Any] = Field(default_factory=dict)
    thumbnail_url: str = ""

class WorksListResponse(BaseModel):
    works: List[Dict[str, Any]] = Field(default_factory=list)
    total: int = 0
    page: int = 1

class ScheduleRequest(BaseModel):
    """排期请求"""
    scheduled_at: str = ""
    platform: str = "douyin"
    user_id: str = ""

class ScheduleResponse(BaseModel):
    work_id: str = ""
    status: str = "scheduled"
    scheduled_at: str = ""

class ProfileResponse(BaseModel):
    """被动画像（v4）"""
    user_id: str = ""
    account_id: str = ""
    stage: int = 3
    stage_label: str = "exploration"
    preference_vector: Dict[str, Any] = Field(default_factory=dict)
    theme_context: Dict[str, Any] = Field(default_factory=dict)
    alpha_preset: str = "balanced"

class CollectionAddRequest(BaseModel):
    """添加收藏"""
    user_id: str = ""
    account_id: str = ""
    collection_type: str = "reference_video"
    content: Dict[str, Any] = Field(default_factory=dict)

class CollectionAddResponse(BaseModel):
    collection_id: str = ""
    imported: bool = False
    requires_confirmation: bool = False
    detected_features: Dict[str, Any] = Field(default_factory=dict)
    categories: List[str] = Field(default_factory=list)


class CollectionsListResponse(BaseModel):
    """收藏偏好库列表（v4 Screen 5）"""
    collections: List[Dict[str, Any]] = Field(default_factory=list)
    total: int = 0
    user_id: str = ""
    account_id: str = ""

class ImportConfirmRequest(BaseModel):
    """外部导入确认"""
    user_id: str = ""
    import_id: str = ""
    selected_dimensions: List[str] = Field(default_factory=list)
    confirmed: bool = True

class ImportConfirmResponse(BaseModel):
    import_id: str = ""
    status: str = "confirmed"
    preference_updated: Dict[str, Any] = Field(default_factory=dict)

class PenetrationResponse(BaseModel):
    """渗透提示（v4）"""
    user_id: str = ""
    penetration_type: str = ""
    trigger_state: str = "recommend"
    content: str = ""
    options: List[Dict[str, Any]] = Field(default_factory=list)
    confidence: float = 0.0

class AlphaPresetRequest(BaseModel):
    """记忆权重档位设置"""
    user_id: str = ""
    preset: str = "balanced"  # cautious/balanced/aggressive

class AlphaPresetResponse(BaseModel):
    user_id: str = ""
    preset: str = "balanced"
    weights: Dict[str, float] = Field(default_factory=dict)

# ============== v4 DataProvider 方法 ==============

# 在 DataProvider 类中添加 v4 方法扩展（见下方）

# ============== v4 API 端点 ==============

@app.get("/api/recommend/personal", response_model=PersonalRecommendResponse)
async def get_personal_recommend(user_id: str = Query(...)):
    """获取个人专属推荐（v4）
    
    基于 ProfileEngine 偏好向量，返回个性化选题推荐。
    渗透阶段分流：exploration→安全圈推荐 / transition→混合推荐 / stable→偏好推荐
    """
    provider = get_provider()
    data = provider.get_personal_recommend(user_id)
    return PersonalRecommendResponse(
        user_id=user_id,
        recommendations=data.get("recommendations", []),
        recommendation_reason=data.get("reason", ""),
        timestamp=data.get("timestamp", ""),
    )

@app.post("/api/production/draft-confirm", response_model=DraftConfirmResponse)
async def confirm_draft(req: DraftConfirmRequest):
    """确认初稿（v4 权力交接 Checkpoint C）

    用户确认 AI 生成的初稿，触发 draft_pending→confirmed→production_mode，
    并经 AgentBridge 触发 ScheduleAgent 排期 → 写回 Mem。
    可附带局部修改指令（edits），触发 DirectorAgent 对话式修改。
    """
    provider = get_provider()
    result: Optional[dict] = None
    message = ""
    try:
        from app.api.agent_bridge import AgentBridge, bridge_enabled
        if bridge_enabled():
            bridge = AgentBridge.get_instance()
            bridge.configure(get_provider)
            result = bridge.confirm_and_schedule(
                req.production_id, req.user_id, req.edits,
            )
            message = result.get("message", "Draft confirmed and scheduled.")
        else:
            result = provider.confirm_draft(
                req.production_id, req.user_id, req.confirmed, req.edits,
            )
            message = result.get("message", "Draft confirmed, entering production mode.")
    except Exception as e:
        logger.warning("AgentBridge draft-confirm fallback to Mem: %s", e)
        result = provider.confirm_draft(
            req.production_id, req.user_id, req.confirmed, req.edits,
        )
        message = result.get("message", "Draft confirmed, entering production mode.")
    return DraftConfirmResponse(
        production_id=req.production_id,
        status=(result or {}).get("status", "confirmed"),
        mode=(result or {}).get("mode", "production_mode"),
        message=message,
    )


# ============== v5.1 图文 / 文案 生产薄层 ==============

class ProductionRunRequest(BaseModel):
    """启动生产（content_type 分流）"""
    content_type: str = "image_text"  # video | image_text | text
    topic_id: str = ""
    keyword: str = ""
    platform: str = "xiaohongshu"
    page_count: int = 6
    aspect_ratio: str = "3:4"
    template_id: str = ""
    tone: str = "种草风"
    auto_confirm_outline: bool = True
    render_cards: bool = False
    user_id: str = ""
    model: str = ""  # v6.1: 视频模型 (kling/doubao/seedance/sora/veo/pika/wan)
    options: Dict[str, Any] = Field(default_factory=dict)


class ProductionRunResponse(BaseModel):
    production_id: str = ""
    content_type: str = "image_text"
    status: str = "producing"
    handover: str = "draft_pending"
    project_id: str = ""
    message: str = ""
    outline_ready: bool = False
    page_count: int = 0
    export: Optional[Dict[str, Any]] = None


class OutlineResponse(BaseModel):
    production_id: str = ""
    project_id: str = ""
    content_type: str = "image_text"
    outline: List[Dict[str, Any]] = Field(default_factory=list)
    page_count: int = 0
    style_anchor_url: Optional[str] = None
    handover: str = "draft_pending"
    confirmed: bool = False


class OutlineUpdateRequest(BaseModel):
    outline: List[Dict[str, Any]] = Field(default_factory=list)
    confirm: bool = False
    user_id: str = ""


class PageRetakeRequest(BaseModel):
    new_prompt: Optional[str] = None
    keep_style: bool = True
    user_id: str = ""


class PageRetakeResponse(BaseModel):
    production_id: str = ""
    page_id: str = ""
    image_url: Optional[str] = None
    status: str = "ready"
    keep_style: bool = True
    message: str = ""


class CopyPackResponse(BaseModel):
    production_id: str = ""
    content_type: str = "text"
    title: str = ""
    title_variants: List[str] = Field(default_factory=list)
    caption: str = ""
    content: str = ""
    tags: List[str] = Field(default_factory=list)
    cta: str = ""
    cover_text: str = ""
    cover_text_variants: List[str] = Field(default_factory=list)
    tone: str = ""
    compliance: Dict[str, Any] = Field(default_factory=dict)
    notes: str = ""
    image_suggestions: List[str] = Field(default_factory=list)
    card_pages: Optional[List[Dict[str, Any]]] = None
    pages: Optional[List[Dict[str, Any]]] = None  # 图文出口 pages


# ============== v6.1 互操作模块 ==============

class ExportTimelineRequest(BaseModel):
    """导出时间线请求"""
    format: str = "standard"
    include_scenes: bool = True
    user_id: str = ""


class ExportTimelineResponse(BaseModel):
    """导出时间线响应"""
    production_id: str = ""
    format: str = "standard"
    timeline: Dict[str, Any] = Field(default_factory=dict)
    scene_count: int = 0
    total_duration: float = 0.0
    status: str = "exported"
    message: str = ""


class RetakeFromPhaseRequest(BaseModel):
    """Phase 级 Retake 请求"""
    phase_id: str = ""
    options: Dict[str, Any] = Field(default_factory=dict)
    user_id: str = ""


class RetakeFromPhaseResponse(BaseModel):
    """Phase 级 Retake 响应"""
    production_id: str = ""
    phase_id: str = ""
    status: str = "retake_started"
    checkpoint_restored: bool = True
    affected_phases: List[str] = Field(default_factory=list)
    message: str = ""


class CostBreakdownResponse(BaseModel):
    """费用追踪三级下钻响应"""
    production_id: str = ""
    total_cost: float = 0.0
    currency: str = "CNY"
    phase_costs: List[Dict[str, Any]] = Field(default_factory=list)
    api_calls: List[Dict[str, Any]] = Field(default_factory=list)
    model: str = ""


@app.post("/api/production/run", response_model=ProductionRunResponse)
async def run_production(req: ProductionRunRequest):
    """启动生产（v5.1）

    body.content_type: video | image_text | text
    图文默认 auto_confirm_outline=true（测试/无人值守）；
    前端可先 false 再 PUT outline?confirm。

    优先 AgentBridge → ProduceAgent；失败或关闭时回落 MemDataProvider mock。
    """
    provider = get_provider()
    ct = (req.content_type or "image_text").lower()
    if ct == "image":
        ct = "image_text"
    topic = {
        "topic_id": req.topic_id,
        "id": req.topic_id,
        "keyword": req.keyword or req.topic_id or "未命名选题",
        "platform": req.platform,
        "page_count": req.page_count,
        "aspect_ratio": req.aspect_ratio,
        "template_id": req.template_id,
        "tone": req.tone,
        "auto_confirm_outline": req.auto_confirm_outline,
        "render_cards": req.render_cards,
        "user_id": req.user_id,
        "model": req.model,               # v6.1: 视频模型选择
        "content_type": ct,
        "score": 0.9,
    }
    options = dict(req.options or {})
    options.update({
        "auto_confirm_outline": req.auto_confirm_outline,
        "render_cards": req.render_cards,
        "page_count": req.page_count,
        "aspect_ratio": req.aspect_ratio,
        "template_id": req.template_id,
        "tone": req.tone,
        "platform": req.platform,
        "model": req.model,               # v6.1: 视频模型选择
    })

    result = None
    try:
        from app.api.agent_bridge import AgentBridge, bridge_enabled
        if bridge_enabled():
            bridge = AgentBridge.get_instance()
            bridge.configure(get_provider)
            result = bridge.run_production(ct, topic, options)
            if result and not result.get("export") and result.get("status") == "completed":
                # 再从 provider 补 export
                pid = result.get("production_id")
                if pid and hasattr(provider, "get_copy_pack"):
                    pack = provider.get_copy_pack(pid)
                    if pack:
                        result["export"] = pack
                        result["page_count"] = result.get("page_count") or pack.get("page_count") or 0
    except Exception as e:
        logger.warning("AgentBridge run_production fallback to Mem: %s", e)
        result = None

    if result is None:
        result = provider.run_production(ct, topic, options)

    # auto_confirm=false 的图文：可能仅 outline_ready
    status = result.get("status", "producing")
    if ct == "image_text" and not req.auto_confirm_outline:
        # Bridge 若仍 completed（auto 默认 true 路径外）则以 bridge 为准；
        # 否则若 outline 在、export 空 → producing
        if result.get("outline_ready") and not result.get("export") and status == "completed":
            pass
        elif not req.auto_confirm_outline and result.get("bridged"):
            # select path always auto; run with false: force await if agent returned early
            pid = result.get("production_id")
            if pid and hasattr(provider, "_productions"):
                rec = provider._productions.get(pid) or {}
                if rec.get("outline") and rec.get("status") != "completed":
                    status = "producing"
                    result["handover"] = rec.get("handover") or "draft_pending"
                    result["outline_ready"] = True
                    result["page_count"] = len(rec.get("outline") or [])

    return ProductionRunResponse(
        production_id=result.get("production_id", ""),
        content_type=result.get("content_type", ct),
        status=status,
        handover=result.get("handover", "draft_pending"),
        project_id=result.get("project_id", ""),
        message=result.get("message", "") or ("agent_bridge" if result.get("bridged") else ""),
        outline_ready=bool(result.get("outline_ready")),
        page_count=int(result.get("page_count") or 0),
        export=result.get("export"),
    )


@app.get("/api/productions/{prod_id}/outline", response_model=OutlineResponse)
async def get_production_outline(prod_id: str):
    """获取图文大纲（IT-2）"""
    provider = get_provider()
    data = provider.get_outline(prod_id)
    if data is None:
        raise HTTPException(status_code=404, detail="Production not found")
    outline = data.get("outline") or []
    return OutlineResponse(
        production_id=prod_id,
        project_id=data.get("project_id", ""),
        content_type=data.get("content_type", "image_text"),
        outline=outline,
        page_count=int(data.get("page_count") or len(outline)),
        style_anchor_url=data.get("style_anchor_url"),
        handover=data.get("handover", "draft_pending"),
        confirmed=bool(data.get("confirmed")),
    )


@app.put("/api/productions/{prod_id}/outline", response_model=OutlineResponse)
async def update_production_outline(prod_id: str, req: OutlineUpdateRequest):
    """更新 / 确认图文大纲"""
    provider = get_provider()
    data = provider.update_outline(prod_id, req.outline, req.confirm)
    if data is None:
        raise HTTPException(status_code=404, detail="Production not found")
    outline = data.get("outline") or req.outline or []
    return OutlineResponse(
        production_id=prod_id,
        project_id=data.get("project_id", ""),
        content_type=data.get("content_type", "image_text"),
        outline=outline,
        page_count=int(data.get("page_count") or len(outline)),
        style_anchor_url=data.get("style_anchor_url"),
        handover=data.get("handover", "draft_pending"),
        confirmed=bool(data.get("confirmed") or req.confirm),
    )


@app.post(
    "/api/productions/{prod_id}/pages/{page_id}/retake",
    response_model=PageRetakeResponse,
)
async def retake_production_page(prod_id: str, page_id: str, req: PageRetakeRequest):
    """图文单页重绘（默认 keep_style=true）"""
    provider = get_provider()
    data = provider.retake_page(
        prod_id, page_id, req.new_prompt, req.keep_style,
    )
    if data is None:
        raise HTTPException(status_code=404, detail="Production or page not found")
    if data.get("error") == "style_anchor_required":
        raise HTTPException(status_code=400, detail="style_anchor required for consistent retake")
    return PageRetakeResponse(
        production_id=prod_id,
        page_id=page_id,
        image_url=data.get("image_url"),
        status=data.get("status", "ready"),
        keep_style=bool(data.get("keep_style", req.keep_style)),
        message=data.get("message", "retake ok"),
    )


@app.get("/api/productions/{prod_id}/copy-pack", response_model=CopyPackResponse)
async def get_production_copy_pack(prod_id: str):
    """获取配文 / 文案出口包（图文 IT-4 或文案 C-3）"""
    provider = get_provider()
    data = provider.get_copy_pack(prod_id)
    if data is None:
        raise HTTPException(status_code=404, detail="Production not found")
    return CopyPackResponse(
        production_id=prod_id,
        content_type=data.get("content_type", "text"),
        title=data.get("title", ""),
        title_variants=data.get("title_variants") or [],
        caption=data.get("caption", ""),
        content=data.get("content", ""),
        tags=data.get("tags") or [],
        cta=data.get("cta", ""),
        cover_text=data.get("cover_text", ""),
        cover_text_variants=data.get("cover_text_variants") or [],
        tone=data.get("tone", ""),
        compliance=data.get("compliance") or {},
        notes=data.get("notes", ""),
        image_suggestions=data.get("image_suggestions") or [],
        card_pages=data.get("card_pages"),
        pages=data.get("pages"),
    )


# ============== v6.1 互操作模块端点 ==============


@app.post(
    "/api/productions/{prod_id}/export-timeline",
    response_model=ExportTimelineResponse,
)
async def export_production_timeline(prod_id: str, req: ExportTimelineRequest):
    """v6.1: SceneGraph 标准时间线导出（Design 20.1/20.3）
    
    将生产结果导出为标准时间线 JSON，支持 SceneGraph / ViMaxSceneGraph 格式。
    可通过 AgentBridge 走真实 SceneGraph 引擎，失败时回落 mock。
    """
    provider = get_provider()
    result: Optional[dict] = None
    try:
        from app.api.agent_bridge import AgentBridge, bridge_enabled
        if bridge_enabled():
            bridge = AgentBridge.get_instance()
            bridge.configure(get_provider)
            result = bridge.export_timeline(prod_id, req.format, req.include_scenes)
    except Exception as e:
        logger.warning("AgentBridge export_timeline fallback: %s", e)
        result = None
    if result is None:
        result = provider.export_timeline(prod_id, req.format, req.include_scenes)
    if result is None:
        raise HTTPException(status_code=404, detail="Production not found")
    return ExportTimelineResponse(
        production_id=prod_id,
        format=req.format,
        timeline=result.get("timeline", {}),
        scene_count=int(result.get("scene_count", 0)),
        total_duration=float(result.get("total_duration", 0.0)),
        status=result.get("status", "exported"),
        message=result.get("message", "timeline exported"),
    )


@app.post(
    "/api/productions/{prod_id}/retake-from-phase",
    response_model=RetakeFromPhaseResponse,
)
async def retake_production_from_phase(prod_id: str, req: RetakeFromPhaseRequest):
    """v6.1: Phase 级 Retake（Design 20.4）
    
    从指定 Phase 重做生产流程，自动恢复该 Phase 的 Checkpoint，
    并级联影响下游 Phases。非销毁性操作——上游已完成 phases 不受影响。
    """
    provider = get_provider()
    result: Optional[dict] = None
    try:
        from app.api.agent_bridge import AgentBridge, bridge_enabled
        if bridge_enabled():
            bridge = AgentBridge.get_instance()
            bridge.configure(get_provider)
            result = bridge.retake_from_phase(prod_id, req.phase_id, dict(req.options or {}))
    except Exception as e:
        logger.warning("AgentBridge retake_from_phase fallback: %s", e)
        result = None
    if result is None:
        result = provider.retake_from_phase(prod_id, req.phase_id, dict(req.options or {}))
    if result is None:
        raise HTTPException(status_code=404, detail="Production not found")
    if result.get("error") == "phase_not_found":
        raise HTTPException(status_code=404, detail=f"Phase {req.phase_id} not found")
    return RetakeFromPhaseResponse(
        production_id=prod_id,
        phase_id=req.phase_id,
        status=result.get("status", "retake_started"),
        checkpoint_restored=bool(result.get("checkpoint_restored", True)),
        affected_phases=result.get("affected_phases", []),
        message=result.get("message", "retake from phase started"),
    )


@app.get(
    "/api/productions/{prod_id}/cost-breakdown",
    response_model=CostBreakdownResponse,
)
async def get_production_cost_breakdown(prod_id: str):
    """v6.1: 费用追踪三级下钻（Design 20.5）
    
    返回生产费用的三层明细：
    L1 — 总费用
    L2 — 按 Phase 拆分（脚本/TTS/视频生成/图片生成等）
    L3 — 按 API 调用明细（每条调用的 model / tokens / 费用 / 耗时）
    支持 CostTracker 真实数据（有则返回），无则 mock 示例。
    """
    provider = get_provider()
    data = provider.get_cost_breakdown(prod_id)
    if data is None:
        raise HTTPException(status_code=404, detail="Production not found")
    return CostBreakdownResponse(
        production_id=prod_id,
        total_cost=float(data.get("total_cost", 0.0)),
        currency=data.get("currency", "CNY"),
        phase_costs=data.get("phase_costs", []),
        api_calls=data.get("api_calls", []),
        model=data.get("model", ""),
    )


@app.get("/api/works", response_model=WorksListResponse)
async def get_works_list(
    user_id: str = Query(...),
    status: str = Query("all"),
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
):
    """获取作品列表（v4 Screen 4）
    
    按状态筛选（all/published/draft/scheduled/failed），分页返回。
    支持排期入口——点击作品进入详情后可排期发布。
    """
    provider = get_provider()
    data = provider.get_works_list(user_id, status, page, limit)
    return WorksListResponse(
        works=data.get("works", []),
        total=data.get("total", 0),
        page=page,
    )


@app.post("/api/works/{work_id}/schedule", response_model=ScheduleResponse)
async def schedule_content(work_id: str, req: ScheduleRequest):
    """排期发布（v4 Screen 4）
    
    将作品排入发布队列，设置发布时间+平台。
    底层触发 PowerHandoverFSM 进入 production_mode。
    """
    provider = get_provider()
    result = provider.schedule_content(work_id, req)
    return ScheduleResponse(
        work_id=work_id,
        status=result.get("status", "scheduled"),
        scheduled_at=req.scheduled_at,
    )


@app.get("/api/profile", response_model=ProfileResponse)
async def get_profile(user_id: str = Query(...), account_id: str = Query("default")):
    """获取被动画像（v4 Screen 5 画像概览区）
    
    返回 ProfileEngine 计算的偏好向量 + 阶段分流 + 主题上下文。
    支持多账号（account_id）查询。
    """
    provider = get_provider()
    data = provider.get_profile(user_id, account_id)
    return ProfileResponse(
        user_id=user_id,
        account_id=account_id,
        stage=data.get("stage", 3),
        stage_label=data.get("stage_label", "exploration"),
        preference_vector=data.get("preference_vector", {}),
        theme_context=data.get("theme_context", {}),
        alpha_preset=data.get("alpha_preset", "balanced"),
    )


@app.get("/api/collections", response_model=CollectionsListResponse)
async def get_collections(
    user_id: str = Query(...),
    account_id: str = Query("default"),
):
    """获取收藏偏好库列表（v4 Screen 5）"""
    provider = get_provider()
    data = provider.get_collections(user_id, account_id)
    return CollectionsListResponse(
        collections=data.get("collections", []),
        total=data.get("total", 0),
        user_id=user_id,
        account_id=account_id,
    )


@app.post("/api/collections", response_model=CollectionAddResponse)
async def add_collection(req: CollectionAddRequest):
    """添加收藏（v4 Screen 5）
    
    支持三类收藏（preference_video/reference_image/copywriting_style），
    含结构化标注（preference_tags + auto_categories）。
    外部链接自动触发语义去重 + 导入确认。
    """
    provider = get_provider()
    result = provider.add_collection(
        req.user_id, req.account_id, req.collection_type, req.content
    )
    return CollectionAddResponse(
        collection_id=result.get("collection_id", ""),
        imported=result.get("imported", False),
        requires_confirmation=result.get("requires_confirmation", False),
        detected_features=result.get("auto_config") or result.get("detected_features") or {},
        categories=result.get("categories", []),
    )


@app.post("/api/collections/import-confirm", response_model=ImportConfirmResponse)
async def confirm_import(req: ImportConfirmRequest):
    """导入交互确认（v4 Screen 5）
    
    外部导入内容（小红书/抖音链接等）的结构化确认。
    解析后展示检测到的特征维度，用户确认后写入收藏。
    """
    provider = get_provider()
    result = provider.confirm_import(
        req.user_id, req.import_id, req.selected_dimensions, req.confirmed
    )
    return ImportConfirmResponse(
        import_id=req.import_id,
        status=result.get("status", "confirmed"),
        preference_updated=result.get("preference_updated", {}),
    )


@app.get("/api/penetration/{penetration_type}", response_model=PenetrationResponse)
async def get_penetration(
    penetration_type: str,
    user_id: str = Query(...),
    account_id: str = Query("default"),
):
    """获取渗透提示（v4 Screen 4 & Screen 5）
    
    情境触发注入，分主题/风格/平台三种：
    - theme: 推荐主题偏好渗透
    - style: 推荐风格方向
    - platform: 推荐平台策略
    
    返回触发状态(recommend/suggest/intervene)+提示内容+用户选项。
    """
    provider = get_provider()
    data = provider.get_penetration(user_id, penetration_type, account_id)
    return PenetrationResponse(
        user_id=user_id,
        penetration_type=penetration_type,
        trigger_state=data.get("trigger_state", "recommend"),
        content=data.get("content", ""),
        options=data.get("options", []),
        confidence=data.get("confidence", 0.0),
    )


@app.post("/api/profile/alpha", response_model=AlphaPresetResponse)
async def set_alpha_preset(req: AlphaPresetRequest):
    """设置记忆权重档位（v4 Screen 5）
    
    控制动态加权 α 参数：
    - cautious (0.15): 保守——慎重引入新元素
    - balanced (0.30): 平衡——在熟悉与探索间平衡（默认）
    - aggressive (0.50): 冒险——积极尝试新方向
    """
    provider = get_provider()
    result = provider.set_alpha_preset(req.user_id, req.preset)
    return AlphaPresetResponse(
        user_id=req.user_id,
        preset=req.preset,
        weights=result.get("weights", {"explicit": 1.5, "inferred": 1.0, "initial": 0.7}),
    )


@app.get("/api/video/status")
async def get_video_status():
    """视频生成配置状态（厂家直连模式）

    返回 video_generation 段中各厂家的启用/Key 配置情况，供前端
    「视频生成设置」面板一眼看清是否已配好真实 API Key。
    """
    import os
    from app.config_loader import load_single

    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    cfg_path = os.path.join(root, "configs", "api_keys.yaml")
    try:
        api_keys = load_single(cfg_path, expand=True) or {}
    except Exception as e:  # noqa: BLE001
        logger.warning("video/status: failed to load configs: %s", e)
        api_keys = {}

    vg = api_keys.get("video_generation", {}) or {}
    backend = vg.get("backend", "generic")
    providers = []
    for pid, pc in (vg.get("providers", {}) or {}).items():
        if not isinstance(pc, dict):
            continue
        key = pc.get("api_key", "")
        key_present = bool(key) and not str(key).startswith("${")
        providers.append({
            "id": pid,
            "display_name": pc.get("display_name", pid),
            "enabled": bool(pc.get("enabled", True)),
            "key_present": key_present,
            "model": pc.get("model", ""),
        })
    any_ready = any(p["enabled"] and p["key_present"] for p in providers)
    return {
        "backend": backend,
        "configured": any_ready,
        "providers": providers,
        "hint": (
            "未配置任何厂家 API Key：在 configs/api_keys.yaml → video_generation.providers "
            "启用一个厂家并填环境变量（如 KLING_API_KEY）。"
            if not any_ready else ""
        ),
    }


@app.get("/api/guard/status", response_model=GuardStatusResponse)
async def get_guard_status():
    """获取安全过滤统计（v3）
    
    返回 Pre-LLM Guard 拦截统计：总检查数、拦截数、按原因分布。
    供前端 GuardStatusBadge 组件使用。
    """
    provider = get_provider()
    data = provider.get_guard_status()
    return GuardStatusResponse(
        total_checked=data.get("total_checked", 0),
        blocked_count=data.get("blocked_count", 0),
        blocked_by_reason=data.get("blocked_by_reason", {}),
        guard_active=data.get("guard_active", True),
    )


@app.get("/api/llm-route/status", response_model=LLMRouteStatusResponse)
async def get_llm_route_status():
    """获取 LLM 路由状态（v3）
    
    返回 Cost-Aware Router 当前配置：是否启用、可用模型 tiers、支持的任务类型。
    供前端 LLMRoutePanel 组件使用。
    """
    provider = get_provider()
    data = provider.get_llm_route_status()
    return LLMRouteStatusResponse(
        enabled=data.get("enabled", True),
        available_tiers=data.get("available_tiers", []),
        task_types=data.get("task_types", []),
    )


@app.get("/api/traces/{trace_id}", response_model=TraceResponse)
async def get_trace(trace_id: str):
    """获取全链路追踪（v3）
    
    返回某 trace_id 的完整调用链：概览 + 所有步骤详情。
    供前端 TraceTimeline 组件使用。
    """
    provider = get_provider()
    data = provider.get_trace(trace_id)
    if not data:
        raise HTTPException(status_code=404, detail="Trace not found")
    return TraceResponse(
        trace_id=trace_id,
        overview=data.get("overview", {}),
        steps=data.get("steps", []),
    )


@app.get("/api/memory/short", response_model=MemoryShortResponse)
async def get_short_memory(
    user_id: str = Query(...),
    memory_type: str = Query("session_behavior"),
    limit: int = Query(20, ge=1, le=100),
):
    """获取短期记忆（v3）
    
    Redis 短期记忆查询（最近 N 条 session 行为）。
    """
    provider = get_provider()
    data = provider.get_short_memory(user_id, memory_type, limit)
    return MemoryShortResponse(
        user_id=user_id,
        memory_type=memory_type,
        items=data.get("items", []),
        total=data.get("total", 0),
    )


@app.get("/api/memory/long", response_model=MemoryLongResponse)
async def get_long_memory(
    user_id: str = Query(...),
    memory_type: str = Query("feedback_history"),
    limit: int = Query(20, ge=1, le=100),
):
    """获取长期记忆（v3）
    
    MySQL 长期记忆查询（风格演化/反馈历史/赛道偏好/知识）。
    """
    provider = get_provider()
    data = provider.get_long_memory(user_id, memory_type, limit)
    return MemoryLongResponse(
        user_id=user_id,
        memory_type=memory_type,
        items=data.get("items", []),
        total=data.get("total", 0),
    )


@app.get("/api/metrics")
async def get_metrics(format: str = "json"):
    """获取死信监控指标（JSON 或 Prometheus text 格式）

    参数:
        format: "json" (默认) 或 "prometheus"
    """
    from app.event_bus import EventBus

    bus = EventBus.get_instance()
    metrics = bus.ensure_dead_letter_metrics()

    if format == "prometheus":
        from fastapi.responses import PlainTextResponse
        return PlainTextResponse(metrics.to_prometheus_text())

    return metrics.to_dict()


# ============== WebSocket — 生产进度实时推送（Screen 2） ==============

# 视频 legacy 四阶段（兼容旧 Screen2）
_VIDEO_PHASES = [
    {"name": "phase1", "label": "选题解构", "duration": 0.15},
    {"name": "phase2", "label": "素材准备 · 分镜", "duration": 0.2},
    {"name": "phase3", "label": "画面生成 · 渲染", "duration": 0.25},
    {"name": "phase4", "label": "质量校验", "duration": 0.12},
]

# 图文 IT-1～IT-5（IT-3 另按 page_id 推送）
_IMAGE_TEXT_PHASES = [
    {"name": "IT-1", "label": "策略路由", "duration": 0.08},
    {"name": "IT-2", "label": "页大纲", "duration": 0.1},
    {"name": "IT-3", "label": "批量生图", "duration": 0.0},  # 由 page 事件承担
    {"name": "IT-4", "label": "配文包", "duration": 0.08},
    {"name": "IT-5", "label": "校验导出", "duration": 0.08},
]

# 文案 C-1～C-4
_TEXT_PHASES = [
    {"name": "C-1", "label": "模板选型", "duration": 0.08},
    {"name": "C-2", "label": "正文生成", "duration": 0.12},
    {"name": "C-3", "label": "精修润色", "duration": 0.1},
    {"name": "C-4", "label": "出口包", "duration": 0.08},
]

# 单页生图模拟间隔（秒）；测试可被环境变量覆盖
_WS_PAGE_TICK = float(os.environ.get("BREAKER_WS_PAGE_TICK", "0.04"))
_WS_PHASE_TICK = float(os.environ.get("BREAKER_WS_PHASE_TICK", "0.03"))


def _normalize_ws_content_type(ct: Optional[str]) -> str:
    c = (ct or "video").lower().strip()
    if c in ("image", "image_text", "img", "图文"):
        return "image_text"
    if c in ("text", "copy", "文案"):
        return "text"
    return "video"


def _ws_meta(production_id: str) -> dict:
    provider = get_provider()
    getter = getattr(provider, "get_production_meta", None)
    if callable(getter):
        meta = getter(production_id) or {}
        if isinstance(meta, dict):
            return meta
    return {
        "production_id": production_id,
        "content_type": "video",
        "outline": [],
        "assets": {},
        "page_count": 0,
    }


async def _ws_send_phase_ticks(
    websocket: WebSocket,
    phases: List[dict],
    *,
    content_type: str,
    start_elapsed: float = 0.0,
    skip_zero_duration: bool = True,
) -> float:
    """按阶段推送 progress 事件，返回累计 elapsed 秒。"""
    elapsed = start_elapsed
    tick = max(0.01, _WS_PHASE_TICK)
    active = [p for p in phases if not (skip_zero_duration and p.get("duration", 0) <= 0)]
    total_phases = len(phases)
    for i, phase in enumerate(phases):
        phase_duration = float(phase.get("duration") or 0)
        if skip_zero_duration and phase_duration <= 0:
            # 仍发一条进入该阶段的 progress（进度 0）
            await websocket.send_json({
                "type": "progress",
                "phase": phase["name"],
                "label": phase["label"],
                "progress": 0,
                "elapsed_ms": int(elapsed * 1000),
                "total_phases": total_phases,
                "current_phase": i + 1,
                "content_type": content_type,
            })
            continue
        ticks = max(1, int(phase_duration / tick))
        for t in range(ticks):
            await asyncio.sleep(tick)
            elapsed += tick
            phase_progress = min(100, round(((t + 1) / ticks) * 100))
            # 粗略 overall：已完成阶段 + 当前阶段比例
            done = sum(1 for p in phases[:i] if float(p.get("duration") or 0) > 0 or p["name"].startswith("IT-"))
            overall = min(99, int(((i + phase_progress / 100) / max(1, total_phases)) * 100))
            await websocket.send_json({
                "type": "progress",
                "phase": phase["name"],
                "label": phase["label"],
                "progress": phase_progress,
                "overall_progress": overall,
                "elapsed_ms": int(elapsed * 1000),
                "total_phases": total_phases,
                "current_phase": i + 1,
                "content_type": content_type,
            })
    return elapsed


async def _ws_image_text_pages(
    websocket: WebSocket,
    production_id: str,
    meta: dict,
    *,
    elapsed: float,
) -> float:
    """IT-3：按 page_id 推送 generating → ready。"""
    outline = list(meta.get("outline") or [])
    if not outline:
        # 无大纲时造默认 5 页
        outline = [
            {"page_id": f"p{i}", "role": "cover" if i == 0 else ("cta" if i == 4 else "content")}
            for i in range(5)
        ]
    page_count = len(outline)
    assets = dict(meta.get("assets") or {})
    ready_count = sum(
        1 for a in assets.values()
        if isinstance(a, dict) and (a.get("status") == "ready" or a.get("image_url"))
    )
    # 若已全部 ready，仍回放一遍 page 事件（前端可幂等合并）
    for idx, page in enumerate(outline):
        page_id = page.get("page_id") or f"p{idx}"
        existing = assets.get(page_id) or {}
        already_ready = existing.get("status") == "ready" and existing.get("image_url")

        if not already_ready:
            await websocket.send_json({
                "type": "page",
                "page_id": page_id,
                "status": "generating",
                "image_url": None,
                "phase": "IT-3",
                "label": "批量生图",
                "progress": 0,
                "ready_count": ready_count,
                "page_count": page_count,
                "overall_progress": min(90, 40 + int((idx / max(1, page_count)) * 40)),
                "elapsed_ms": int(elapsed * 1000),
                "content_type": "image_text",
            })
            await asyncio.sleep(_WS_PAGE_TICK)
            elapsed += _WS_PAGE_TICK

        image_url = existing.get("image_url") or f"mock://{production_id}/{page_id}.png"
        ready_count = min(page_count, ready_count + (0 if already_ready else 1))
        if already_ready:
            ready_count = sum(
                1 for j, pg in enumerate(outline)
                if (assets.get(pg.get("page_id") or f"p{j}") or {}).get("status") == "ready"
                or (assets.get(pg.get("page_id") or f"p{j}") or {}).get("image_url")
                or j <= idx
            )
        overall = min(95, 40 + int(((idx + 1) / max(1, page_count)) * 45))
        await websocket.send_json({
            "type": "page",
            "page_id": page_id,
            "status": "ready",
            "image_url": image_url,
            "phase": "IT-3",
            "label": "批量生图",
            "progress": 100,
            "ready_count": ready_count if not already_ready else min(page_count, idx + 1),
            "page_count": page_count,
            "overall_progress": overall,
            "elapsed_ms": int(elapsed * 1000),
            "content_type": "image_text",
            "role": page.get("role"),
        })
        # 同步内存资产（若 provider 支持）
        provider = get_provider()
        apply = getattr(provider, "apply_page_asset", None)
        if callable(apply):
            apply(production_id, page_id, image_url, "ready")
    return elapsed


@app.websocket("/ws/productions/{production_id}")
async def ws_production_progress(websocket: WebSocket, production_id: str):
    """WebSocket 实时推送生产进度（Screen 2）

    通用:
        {"type": "progress", "phase": "IT-3"|"phase2"|"C-2", "label": "...",
         "progress": 42, "overall_progress": 60, "content_type": "image_text", ...}
        {"type": "completed", "result": {...}, "content_type": "..."}
        {"type": "error"|"cancelled"}

    图文 v5.1:
        {"type": "page", "page_id": "p2", "status": "generating"|"ready"|"failed",
         "image_url": "...", "ready_count": 2, "page_count": 5, "phase": "IT-3"}
    """
    await websocket.accept()
    log = logging.getLogger("app.api.ws")
    log.info("WebSocket connected: production=%s", production_id)

    try:
        meta = _ws_meta(production_id)
        content_type = _normalize_ws_content_type(meta.get("content_type") or meta.get("format"))

        await websocket.send_json({
            "type": "hello",
            "production_id": production_id,
            "content_type": content_type,
            "page_count": meta.get("page_count") or len(meta.get("outline") or []),
            "phase": meta.get("phase"),
        })

        elapsed = 0.0

        if content_type == "image_text":
            # IT-1 / IT-2
            elapsed = await _ws_send_phase_ticks(
                websocket, _IMAGE_TEXT_PHASES[:2], content_type=content_type, start_elapsed=elapsed,
            )
            # IT-3 进入
            await websocket.send_json({
                "type": "progress",
                "phase": "IT-3",
                "label": "批量生图",
                "progress": 0,
                "overall_progress": 40,
                "elapsed_ms": int(elapsed * 1000),
                "total_phases": 5,
                "current_phase": 3,
                "content_type": content_type,
            })
            elapsed = await _ws_image_text_pages(
                websocket, production_id, meta, elapsed=elapsed,
            )
            # IT-4 / IT-5
            elapsed = await _ws_send_phase_ticks(
                websocket, _IMAGE_TEXT_PHASES[3:], content_type=content_type, start_elapsed=elapsed,
            )
            pack = None
            try:
                pack = get_provider().get_copy_pack(production_id)
            except Exception as e:
                logger.warning("Failed to get copy pack for %s: %s", production_id, e)
                pack = None
            result = {
                "content_type": "image_text",
                "page_count": meta.get("page_count") or len(meta.get("outline") or []) or 5,
                "export": pack,
                "harness_passed": True,
            }
            await websocket.send_json({
                "type": "completed",
                "result": result,
                "content_type": content_type,
                "elapsed_ms": int(elapsed * 1000),
            })

        elif content_type == "text":
            elapsed = await _ws_send_phase_ticks(
                websocket, _TEXT_PHASES, content_type=content_type, start_elapsed=elapsed,
            )
            pack = None
            try:
                pack = get_provider().get_copy_pack(production_id)
            except Exception as e:
                logger.warning("Failed to get copy pack for %s: %s", production_id, e)
                pack = None
            await websocket.send_json({
                "type": "completed",
                "result": {
                    "content_type": "text",
                    "export": pack,
                    "harness_passed": True,
                },
                "content_type": content_type,
                "elapsed_ms": int(elapsed * 1000),
            })

        else:
            # video / default
            elapsed = await _ws_send_phase_ticks(
                websocket, _VIDEO_PHASES, content_type="video", start_elapsed=elapsed,
            )
            await websocket.send_json({
                "type": "completed",
                "result": {
                    "content_type": "video",
                    "video_url": f"/mock/video_{production_id}.mp4",
                    "duration_sec": 45,
                    "resolution": "1080p",
                    "harness_passed": True,
                },
                "content_type": "video",
                "elapsed_ms": int(elapsed * 1000),
            })

        log.info("WebSocket production completed: production=%s ct=%s", production_id, content_type)

    except WebSocketDisconnect:
        log.info("WebSocket disconnected (user left): production=%s", production_id)
    except asyncio.CancelledError:
        log.info("WebSocket cancelled: production=%s", production_id)
        try:
            await websocket.send_json({"type": "cancelled"})
        except Exception:
            pass
    except Exception as e:
        log.error("WebSocket error: production=%s, error=%s", production_id, str(e))
        try:
            await websocket.send_json({"type": "error", "error": str(e)})
        except Exception:
            pass
    finally:
        try:
            await websocket.close()
        except Exception:
            pass


# ============== 前端静态文件（生产模式） ==============
_FRONTEND_DIST = os.path.join(
    os.path.dirname(__file__), "..", "..", "frontend", "dist"
)
_SPA_INDEX = os.path.join(_FRONTEND_DIST, "index.html")

if os.path.isdir(_FRONTEND_DIST):
    # 静态资源（JS/CSS/图片等）
    _assets_dir = os.path.join(_FRONTEND_DIST, "assets")
    if os.path.isdir(_assets_dir):
        app.mount("/assets", StaticFiles(directory=_assets_dir), name="assets")

    # SPA fallback：非 API 路径统一返回 index.html
    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa(full_path: str):
        # 跳过 API 路径
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404)
        # 如果请求的是已知文件，直出
        file_path = os.path.join(_FRONTEND_DIST, full_path)
        if os.path.isfile(file_path):
            return FileResponse(file_path)
        # 否则 SPA fallback
        return FileResponse(_SPA_INDEX)
