"""AgentBridge — HTTP API 与 EventBus/ProduceAgent 的薄桥

设计目标（gap-audit P0）:
- select_topic / production/run 可走真 ProduceAgent SOP
- 默认 dry_run：MockVideoBackend + 不触网
- 结果回写 DataProvider（MemDataProvider）的 production 记录
- 可关闭：环境变量 BREAKER_AGENT_BRIDGE=0 时仅 Mem 假数据

兼容:
- payload 始终带 content_type + S_topic≥阈值 → 不走 legacy 空壳
- production_id 由 Mem 先分配，经 payload 透传，完成后写回同一 id
"""
from __future__ import annotations

import logging
import os
import threading
import time
import uuid
from typing import Any, Callable, Dict, List, Optional

import yaml

from app.event_bus import Event, EventBus, EventType
from app.agents.produce_agent import ProduceAgent, MockVideoBackend
from app.agents.schedule_agent import ScheduleAgent, MockPublishingClient
from app.overseas.compliance import ComplianceFilter
from app.config_loader import load_config_dir


# ScheduleAgent 默认市场配置（configs/markets.yaml 缺失时的兜底）
_FALLBACK_MARKETS: Dict[str, Any] = {
    "domestic": {
        "douyin": {
            "enabled": True, "platform": "douyin",
            "timezone": "Asia/Shanghai",
            "golden_hours": ["12:00-14:00", "19:00-22:00"],
            "max_daily_posts": 3, "min_interval_minutes": 120,
        },
        "xiaohongshu": {
            "enabled": True, "platform": "xiaohongshu",
            "timezone": "Asia/Shanghai",
            "golden_hours": ["07:00-09:00", "12:00-14:00", "20:22-22:00"],
            "max_daily_posts": 2, "min_interval_minutes": 180,
        },
    },
    "overseas": {},
}


def _load_markets_config() -> Dict[str, Any]:
    """加载 configs/markets.yaml（ScheduleAgent 期望 domestic/overseas 结构）"""
    path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
        "configs", "markets.yaml",
    )
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        if isinstance(data, dict) and ("domestic" in data or "overseas" in data):
            return data
    except Exception as e:
        logger.warning("Failed to load markets config %s, using fallback: %s", path, e)
        pass
    return _FALLBACK_MARKETS

logger = logging.getLogger(__name__)

# 国内默认合规放宽（与 SOP 测试一致，避免 cn 外路径误伤）
_LENIENT_COMPLIANCE = ComplianceFilter(config={
    "ai_label_required": {
        "tiktok": False, "youtube": False, "us": False,
        "eu": False, "gulf": False, "sea": False, "india": False,
    },
})


def bridge_enabled() -> bool:
    raw = (os.environ.get("BREAKER_AGENT_BRIDGE") or "1").strip().lower()
    return raw not in ("0", "false", "off", "no")


class AgentBridge:
    """单例桥：ensure ProduceAgent 订阅，发布 TOPIC_SELECTED，回写 provider。"""

    _instance: Optional["AgentBridge"] = None
    _lock = threading.Lock()

    def __init__(self) -> None:
        self._bus: Optional[EventBus] = None
        self._agent: Optional[ProduceAgent] = None
        self._schedule_agent: Optional[ScheduleAgent] = None
        self._markets_config: Optional[Dict[str, Any]] = None
        self._started = False
        self._real_video = False  # 真实视频后端是否已启用（BREAKER_REAL_VIDEO + key）
        self._provider_getter: Optional[Callable[[], Any]] = None
        # production_id → 最近一次完成/失败 payload
        self._last_results: Dict[str, dict] = {}
        # topic_id → production_id（CONTENT_PUBLISHED 写回 Mem 时定位）
        self._topic_to_prod: Dict[str, str] = {}
        self._listener_ids = (
            "agent_bridge_done", "agent_bridge_fail",
            "agent_bridge_outline", "agent_bridge_published",
        )

    @classmethod
    def get_instance(cls) -> "AgentBridge":
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    @classmethod
    def reset_instance(cls) -> None:
        """测试用：停 agent、清单例。"""
        with cls._lock:
            if cls._instance is not None:
                try:
                    cls._instance.shutdown()
                except Exception:
                    pass
            cls._instance = None


    def configure_schedule(self, markets_config: Optional[Dict[str, Any]] = None) -> None:
        """注入 ScheduleAgent 市场配置（测试可覆盖；默认加载 configs/markets.yaml）。"""
        self._markets_config = markets_config

    def configure(self, provider_getter: Callable[[], Any]) -> None:
        self._provider_getter = provider_getter

    def ensure_started(self, bus: Optional[EventBus] = None) -> ProduceAgent:
        if not bridge_enabled():
            raise RuntimeError("AgentBridge disabled via BREAKER_AGENT_BRIDGE")
        if self._started and self._agent is not None:
            return self._agent

        with self._lock:
            if self._started and self._agent is not None:
                return self._agent

        self._bus = bus or EventBus.get_instance()

        # ── 真实视频后端（fail-closed）：BREAKER_REAL_VIDEO=1 且密钥已配置时启用 ──
        self._real_video = False
        configs = load_config_dir(os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "configs"
        ))
        api_keys = configs.get("api_keys", {}) or {}
        proxy_url = api_keys.get("proxy_url", "")
        video_cfg = api_keys.get("video_generation", {}) or {}
        templates = configs.get("templates", {}) or {}

        real_mode = os.environ.get("BREAKER_REAL_VIDEO") == "1"
        from app.production.generic_video_client import video_key_present
        key_present = video_key_present(video_cfg)

        if real_mode and key_present:
            try:
                from app.production.real_video_backend import build_real_video_backend
                backend = build_real_video_backend(video_cfg, proxy_url=proxy_url)
                self._real_video = True
                logger.info(
                    "AgentBridge: REAL video backend enabled (backend=%s, model=%s)",
                    video_cfg.get("backend", "generic"),
                    video_cfg.get("default_model", "kling"),
                )
            except Exception as e:  # VideoGenConfigError / 网络等
                logger.warning("AgentBridge: real video backend unavailable (%s), using Mock", e)
                backend = MockVideoBackend()
        else:
            if real_mode and not key_present:
                logger.warning(
                    "AgentBridge: BREAKER_REAL_VIDEO=1 但 video_generation 未配置可用厂家 API Key"
                    "（请在 configs/api_keys.yaml 的 video_generation.providers 中至少启用一个厂家并填环境变量），回退 Mock"
                )
            backend = MockVideoBackend()

        # 真实模板（legacy SOP 需要模板匹配）；未配置时用空模板（仅 mock 路径受影响）
        self._agent = ProduceAgent(
            config=templates,
            backend=backend,
            compliance_filter=_LENIENT_COMPLIANCE,
            bus=self._bus,
        )
        self._agent.start()

        # 结果回写
        self._bus.subscribe(
            self._listener_ids[0],
            [EventType.PRODUCTION_COMPLETED],
            self._on_completed,
        )
        self._bus.subscribe(
            self._listener_ids[1],
            [EventType.PRODUCTION_FAILED, EventType.COMPLIANCE_BLOCKED],
            self._on_failed,
        )
        self._bus.subscribe(
            self._listener_ids[2],
            [EventType.OUTLINE_READY],
            self._on_outline_ready,
        )
        # ScheduleAgent：仅 approve/confirm 显式触发，不自动订阅 produce，
        # 避免改变既有生产流程；订阅 CONTENT_PUBLISHED 用于写回 Mem 排期结果。
        if self._schedule_agent is None:
            self._schedule_agent = ScheduleAgent(
                markets_config=self._markets_config or _load_markets_config(),
                client=MockPublishingClient(),
                bus=self._bus,
            )
        self._bus.subscribe(
            self._listener_ids[3],
            [EventType.CONTENT_PUBLISHED],
            self._on_content_published,
        )
        self._started = True
        logger.info("AgentBridge started: ProduceAgent subscribed to TOPIC_SELECTED")
        return self._agent

    def shutdown(self) -> None:
        if self._bus is not None:
            for lid in self._listener_ids:
                try:
                    self._bus.unsubscribe(lid, [
                        EventType.PRODUCTION_COMPLETED,
                        EventType.PRODUCTION_FAILED,
                        EventType.COMPLIANCE_BLOCKED,
                        EventType.OUTLINE_READY,
                        EventType.CONTENT_PUBLISHED,
                    ])
                except Exception:
                    pass
        if self._agent is not None:
            try:
                self._agent.stop()
            except Exception:
                pass
        if self._schedule_agent is not None:
            try:
                self._schedule_agent.stop()
            except Exception:
                pass
        self._agent = None
        self._schedule_agent = None
        self._started = False

    # ── payload 构造 ──────────────────────────────────────

    @staticmethod
    def normalize_content_type(ct: Optional[str]) -> str:
        c = (ct or "image_text").lower().strip()
        if c in ("image", "image_text", "img", "图文"):
            return "image_text"
        if c in ("text", "copy", "文案"):
            return "text"
        if c in ("video", "视频"):
            return "video"
        return "image_text"

    @staticmethod
    def score_to_s_topic(score: Any, default: float = 0.9) -> float:
        try:
            s = float(score)
        except (TypeError, ValueError):
            return default
        if s > 1.0:
            # 前端/Mock 常用 0–100
            s = s / 100.0
        if s < 0.4:
            # API 路径：用户已显式采纳，抬到阈值以上
            return max(s, 0.85)
        return min(1.0, s)

    def build_payload(
        self,
        *,
        production_id: str,
        topic_id: str,
        keyword: str,
        content_type: str,
        user_id: str = "",
        platform: str = "xiaohongshu",
        market: str = "cn",
        S_topic: float = 0.9,
        page_count: int = 5,
        auto_confirm_outline: bool = True,
        extra: Optional[dict] = None,
    ) -> dict:
        ct = self.normalize_content_type(content_type)
        payload = {
            "production_id": production_id,
            "topic_id": topic_id or production_id,
            "keyword": keyword or topic_id or "未命名选题",
            "content_type": ct,
            "user_id": user_id,
            "platform": platform or ("douyin" if ct == "video" else "xiaohongshu"),
            "market": market or "cn",
            "S_topic": self.score_to_s_topic(S_topic),
            "page_count": int(page_count or 5),
            "auto_confirm_outline": bool(auto_confirm_outline),
            # 视频：真实模式走 legacy SOP（backend.generate 直接产真 mp4，无需 ffmpeg）；
            # mock 模式保留 audio_driven 走 mock 链路
            "audio_driven": (ct == "video") and not self._real_video,
            "force_legacy_video": (ct == "video" and self._real_video),
            "source": "agent_bridge",
        }
        if extra:
            payload.update(extra)
        return payload

    # ── 发布 ──────────────────────────────────────────────

    def publish_topic_selected(self, payload: dict) -> List[Event]:
        self.ensure_started()
        assert self._bus is not None
        return self._bus.publish(
            EventType.TOPIC_SELECTED,
            payload,
            source="agent_bridge",
        )

    def run_production(
        self,
        content_type: str,
        topic: dict,
        options: Optional[dict] = None,
        *,
        production_id: Optional[str] = None,
    ) -> dict:
        """同步跑一轮 SOP，返回 API 形态结果（并尝试回写 provider）。"""
        self.ensure_started()  # 先初始化后端，确保 _real_video 已确定
        options = options or {}
        ct = self.normalize_content_type(content_type or topic.get("content_type"))
        prod_id = production_id or f"prod_{uuid.uuid4().hex[:8]}"
        keyword = topic.get("keyword") or topic.get("topic_keyword") or topic.get("topic_id") or "选题"
        topic_id = topic.get("topic_id") or topic.get("id") or prod_id
        platform = options.get("platform") or topic.get("platform") or (
            "douyin" if ct == "video" else "xiaohongshu"
        )
        auto_confirm = options.get(
            "auto_confirm_outline",
            topic.get("auto_confirm_outline", True),
        )
        page_count = int(options.get("page_count") or topic.get("page_count") or 5)
        score = topic.get("S_topic", topic.get("score", 0.9))

        # 预登记到 provider（若有）
        self._ensure_production_record(
            prod_id,
            topic_id=topic_id,
            keyword=keyword,
            content_type=ct,
            status="producing",
            phase="IT-1" if ct == "image_text" else ("C-1" if ct == "text" else "phase1"),
        )

        payload = self.build_payload(
            production_id=prod_id,
            topic_id=topic_id,
            keyword=keyword,
            content_type=ct,
            user_id=str(topic.get("user_id") or options.get("user_id") or ""),
            platform=platform,
            market=str(topic.get("market") or options.get("market") or "cn"),
            S_topic=score,
            page_count=page_count,
            auto_confirm_outline=bool(auto_confirm),
            extra={
                "aspect_ratio": options.get("aspect_ratio") or topic.get("aspect_ratio") or "3:4",
                "template_id": options.get("template_id") or topic.get("template_id"),
                "tone": options.get("tone") or topic.get("tone"),
                "render_cards": options.get("render_cards", topic.get("render_cards", False)),
                # v6.1: 视频模型（厂家直连 provider id；前端 ModelMarket 选择）
                "model": options.get("model") or topic.get("model") or "",
            },
        )

        self.publish_topic_selected(payload)

        # 同步：ProduceAgent 在 publish 内同步执行完毕
        result = self._last_results.get(prod_id)
        if result is None and not auto_confirm and ct == "image_text":
            # 仅大纲就绪、等待确认
            result = self._await_outline_result(prod_id, ct)
        if result is None:
            result = self._snapshot_from_agent(prod_id, ct)
        return result

    def _await_outline_result(self, production_id: str, content_type: str) -> dict:
        p = self._provider()
        store = getattr(p, "_productions", None) if p else None
        rec = (store or {}).get(production_id) if isinstance(store, dict) else {}
        project = getattr(self._agent, "current_project", None) if self._agent else None
        outline = rec.get("outline") if rec else None
        if not outline and project is not None and hasattr(project, "outline"):
            try:
                outline = [
                    o.to_dict() if hasattr(o, "to_dict") else dict(o)
                    for o in (project.outline or [])
                ]
                if isinstance(store, dict) and production_id in store:
                    store[production_id]["outline"] = outline
                    store[production_id]["page_count"] = len(outline)
                    store[production_id]["status"] = "producing"
                    store[production_id]["phase"] = "IT-2"
                    store[production_id]["outline_ready"] = True
                    store[production_id]["handover"] = "draft_pending"
                    store[production_id]["project_id"] = getattr(project, "project_id", "")
            except Exception as e:
                logger.warning("Failed to parse outline for %s: %s", production_id, e)
                outline = outline or []
        result = {
            "production_id": production_id,
            "content_type": content_type,
            "status": "producing",
            "handover": "draft_pending",
            "project_id": (rec or {}).get("project_id") or getattr(project, "project_id", ""),
            "outline_ready": bool(outline),
            "page_count": len(outline or []),
            "export": None,
            "bridged": True,
            "message": "agent_bridge: outline ready, await confirm",
        }
        self._last_results[production_id] = result
        return result

    def select_and_produce(
        self,
        *,
        production_id: str,
        topic: dict,
        user_id: str = "",
        auto_confirm_outline: bool = True,
    ) -> dict:
        """select_topic 后触发生产。"""
        self.ensure_started()  # 先初始化后端，确保 _real_video 已确定
        ct = self.normalize_content_type(
            topic.get("content_type") or topic.get("format") or "video"
        )
        keyword = topic.get("keyword") or topic.get("topic_keyword") or topic.get("id") or ""
        score = topic.get("score", topic.get("S_topic", 0.9))
        platform = topic.get("platform") or (
            "douyin" if ct == "video" else "xiaohongshu"
        )

        self._ensure_production_record(
            production_id,
            topic_id=topic.get("id") or topic.get("topic_id") or "",
            keyword=keyword,
            content_type=ct,
            status="producing",
            phase="IT-1" if ct == "image_text" else ("C-1" if ct == "text" else "phase1"),
        )

        payload = self.build_payload(
            production_id=production_id,
            topic_id=topic.get("id") or topic.get("topic_id") or production_id,
            keyword=keyword,
            content_type=ct,
            user_id=user_id,
            platform=platform,
            market=str(topic.get("market") or "cn"),
            S_topic=score,
            page_count=int(topic.get("page_count") or 5),
            auto_confirm_outline=auto_confirm_outline if ct == "image_text" else True,
        )
        self.publish_topic_selected(payload)
        return self._last_results.get(production_id) or {
            "production_id": production_id,
            "content_type": ct,
            "status": "producing",
            "bridged": True,
        }

    # ── 事件回写 ──────────────────────────────────────────

    def _provider(self):
        if self._provider_getter:
            try:
                return self._provider_getter()
            except Exception as e:
                logger.warning("Provider getter failed: %s", e)
                return None
        return None

    def _ensure_production_record(
        self,
        production_id: str,
        *,
        topic_id: str,
        keyword: str,
        content_type: str,
        status: str,
        phase: str,
    ) -> None:
        p = self._provider()
        if p is None:
            return
        store = getattr(p, "_productions", None)
        if not isinstance(store, dict):
            return
        if production_id not in store:
            store[production_id] = {
                "production_id": production_id,
                "topic_id": topic_id,
                "topic_keyword": keyword,
                "status": status,
                "phase": phase,
                "progress": 5,
                "format": content_type,
                "content_type": content_type,
                "handover": "draft_pending",
                "created_at": time.time(),
                "bridged": True,
            }
        else:
            store[production_id]["status"] = status
            store[production_id]["phase"] = phase
            store[production_id]["content_type"] = content_type
            store[production_id]["format"] = content_type
            store[production_id]["bridged"] = True

    def _on_outline_ready(self, event: Event) -> None:
        payload = event.payload or {}
        prod_id = payload.get("production_id")
        project_id = payload.get("project_id", "")
        if not prod_id and self._agent and getattr(self._agent, "current_project", None):
            # 尝试从 agent 上下文 + provider 最近 producing 记录关联
            prod_id = self._find_open_production(payload.get("topic_id"), "image_text")
        if not prod_id:
            return
        p = self._provider()
        store = getattr(p, "_productions", None) if p else None
        if not isinstance(store, dict) or prod_id not in store:
            return
        rec = store[prod_id]
        rec["phase"] = "IT-2"
        rec["progress"] = max(int(rec.get("progress") or 0), 25)
        rec["project_id"] = project_id or rec.get("project_id")
        rec["outline_ready"] = True
        # 从 current_project 拉大纲
        project = getattr(self._agent, "current_project", None) if self._agent else None
        if project is not None and hasattr(project, "outline"):
            try:
                rec["outline"] = [
                    o.to_dict() if hasattr(o, "to_dict") else dict(o)
                    for o in (project.outline or [])
                ]
                rec["page_count"] = len(rec["outline"])
            except Exception as e:
                logger.warning("Failed to compute page_count for %s: %s", rec.get("production_id", ""), e)
                pass

    def _on_completed(self, event: Event) -> None:
        payload = event.payload or {}
        ct = self.normalize_content_type(payload.get("content_type") or "video")
        prod_id = payload.get("production_id") or self._find_open_production(
            payload.get("topic_id"), ct,
        )
        if not prod_id:
            prod_id = f"prod_{uuid.uuid4().hex[:8]}"

        export = payload.get("export") or {}
        project = getattr(self._agent, "current_project", None) if self._agent else None

        result = {
            "production_id": prod_id,
            "content_type": ct,
            "status": "completed",
            "handover": "production_mode",
            "project_id": payload.get("project_id") or getattr(project, "project_id", ""),
            "success": payload.get("success", True),
            "export": export,
            "outline_ready": True,
            "page_count": 0,
            "bridged": True,
            "message": "agent_bridge: PRODUCTION_COMPLETED",
        }

        p = self._provider()
        store = getattr(p, "_productions", None) if p else None
        if isinstance(store, dict):
            rec = store.setdefault(prod_id, {
                "production_id": prod_id,
                "created_at": time.time(),
            })
            rec["status"] = "completed"
            rec["progress"] = 100
            rec["content_type"] = ct
            rec["format"] = ct
            rec["handover"] = "production_mode"
            rec["bridged"] = True
            rec["project_id"] = result["project_id"]
            rec["topic_id"] = payload.get("topic_id") or rec.get("topic_id", "")
            rec["topic_keyword"] = payload.get("keyword") or rec.get("topic_keyword", "")

            if ct == "image_text" and project is not None:
                try:
                    rec["outline"] = [
                        o.to_dict() if hasattr(o, "to_dict") else dict(o)
                        for o in (project.outline or [])
                    ]
                    rec["page_count"] = len(rec["outline"])
                    result["page_count"] = rec["page_count"]
                    assets = {}
                    for pid, asset in (getattr(project, "assets", None) or {}).items():
                        if hasattr(asset, "to_dict"):
                            assets[pid] = asset.to_dict()
                        elif isinstance(asset, dict):
                            assets[pid] = asset
                        else:
                            assets[pid] = {
                                "page_id": pid,
                                "image_url": getattr(asset, "image_url", None),
                                "status": getattr(asset, "status", "ready"),
                            }
                    rec["assets"] = assets
                    rec["style_anchor_url"] = getattr(project, "style_anchor_url", None)
                    if getattr(project, "copy_pack", None):
                        pack = project.copy_pack
                        rec["copy_pack"] = pack.to_dict() if hasattr(pack, "to_dict") else dict(pack)
                    rec["phase"] = "IT-5"
                    if not result["export"] and hasattr(project, "export_pack"):
                        result["export"] = project.export_pack()
                        rec["result"] = {"content_type": ct, "export": result["export"]}
                except Exception as e:
                    logger.warning("bridge image_text sync failed: %s", e)
            elif ct == "text":
                rec["phase"] = "C-4"
                if export:
                    rec["copy_pack"] = {
                        "title": export.get("title", ""),
                        "title_variants": export.get("title_variants") or [],
                        "content": export.get("content") or export.get("caption") or "",
                        "caption": export.get("caption") or export.get("content") or "",
                        "tags": export.get("tags") or [],
                        "cta": export.get("cta") or "",
                        "tone": export.get("tone") or "",
                        "compliance": export.get("compliance") or {"pass": True, "hits": []},
                    }
                    rec["result"] = {"content_type": "text", "export": export}
            else:
                rec["phase"] = "phase4"
                rec["result"] = {
                    "content_type": "video",
                    "video_url": payload.get("output_path") or f"/mock/video_{prod_id}.mp4",
                    "duration_sec": payload.get("duration") or 45,
                    "harness_passed": bool(payload.get("success", True)),
                }
                result["export"] = rec["result"]

        self._last_results[prod_id] = result

    def _on_failed(self, event: Event) -> None:
        payload = event.payload or {}
        ct = self.normalize_content_type(payload.get("content_type") or "video")
        prod_id = payload.get("production_id") or self._find_open_production(
            payload.get("topic_id"), ct,
        )
        if not prod_id:
            return
        result = {
            "production_id": prod_id,
            "content_type": ct,
            "status": "failed",
            "bridged": True,
            "reason": payload.get("reason") or event.type.value,
            "error": payload.get("error") or payload.get("hits"),
            "message": f"agent_bridge: {event.type.value}",
        }
        p = self._provider()
        store = getattr(p, "_productions", None) if p else None
        if isinstance(store, dict) and prod_id in store:
            store[prod_id]["status"] = "failed"
            store[prod_id]["error"] = result["reason"]
            store[prod_id]["bridged"] = True
            # 合规阻断时保留大纲
            if event.type == EventType.COMPLIANCE_BLOCKED:
                store[prod_id]["handover"] = "draft_confirmed"
                store[prod_id]["status"] = "producing"
                result["status"] = "producing"
                result["handover"] = "draft_confirmed"
        self._last_results[prod_id] = result

    def _find_open_production(self, topic_id: Optional[str], content_type: str) -> Optional[str]:
        p = self._provider()
        store = getattr(p, "_productions", None) if p else None
        if not isinstance(store, dict):
            return None
        # 优先 producing + 同 topic
        candidates = []
        for pid, rec in store.items():
            if rec.get("status") not in ("producing", "queued", "active"):
                continue
            if content_type and (rec.get("content_type") or rec.get("format")) not in (
                content_type, "image" if content_type == "image_text" else content_type,
            ):
                # 宽松：若 content_type 不匹配仍可按 topic 匹配
                pass
            if topic_id and rec.get("topic_id") == topic_id:
                return pid
            if rec.get("bridged"):
                candidates.append(pid)
        return candidates[-1] if candidates else None

    def _snapshot_from_agent(self, production_id: str, content_type: str) -> dict:
        """若事件未带 production_id，从 agent.current_project 拼结果。"""
        project = getattr(self._agent, "current_project", None) if self._agent else None
        if project is None:
            return {
                "production_id": production_id,
                "content_type": content_type,
                "status": "producing",
                "bridged": True,
                "message": "agent_bridge: no project snapshot",
            }
        # 强制走 completed 同步逻辑
        fake = Event(
            type=EventType.PRODUCTION_COMPLETED,
            payload={
                "production_id": production_id,
                "content_type": content_type,
                "project_id": getattr(project, "project_id", ""),
                "topic_id": getattr(project, "topic_id", ""),
                "keyword": "",
                "success": True,
                "export": project.export_pack() if hasattr(project, "export_pack") else {},
            },
            source="agent_bridge",
        )
        self._on_completed(fake)
        return self._last_results.get(production_id) or {
            "production_id": production_id,
            "content_type": content_type,
            "status": "completed",
            "bridged": True,
        }

    # ── 审批 / 确认 → 排期桥接 ──────────────────────────

    def _read_production_record(self, production_id: str) -> dict:
        p = self._provider()
        store = getattr(p, "_productions", None) if p else None
        if isinstance(store, dict):
            return store.get(production_id, {}) or {}
        return {}

    def _platform_for_record(self, record: dict) -> str:
        ct = self.normalize_content_type(record.get("content_type") or record.get("format"))
        return record.get("platform") or ("douyin" if ct == "video" else "xiaohongshu")

    def _find_slot(self, topic_id: str):
        if self._schedule_agent is None:
            return None
        for s in self._schedule_agent.timeline._slots:
            if s.topic_id == topic_id:
                return s
        return None

    def _build_completion_payload(self, production_id: str, record: dict) -> dict:
        ct = self.normalize_content_type(record.get("content_type") or record.get("format"))
        platform = self._platform_for_record(record)
        topic_id = record.get("topic_id") or production_id
        keyword = record.get("topic_keyword") or record.get("keyword") or ""
        market = record.get("market", "cn")
        s_topic = float(record.get("S_topic", 0.9) or 0.9)
        output_path = ""
        if ct == "video":
            result = record.get("result") or {}
            output_path = result.get("video_url") or record.get("video_path") or ""
        return {
            "production_id": production_id,
            "topic_id": topic_id,
            "keyword": keyword,
            "content_type": ct,
            "platform": platform,
            "market": market,
            "S_topic": s_topic,
            "success": True,
            "output_path": output_path,
        }

    def _trigger_schedule(self, production_id: str, payload: dict) -> dict:
        """同步触发 ScheduleAgent.handle_event（不依赖 bus 订阅），写回排期结果。"""
        if self._schedule_agent is None:
            self.ensure_started()
        topic_id = payload.get("topic_id") or production_id
        # 记录 topic_id→production_id，供 CONTENT_PUBLISHED 写回定位
        self._topic_to_prod[topic_id] = production_id
        event = Event(
            EventType.PRODUCTION_COMPLETED,
            payload,
            source="agent_bridge_schedule",
        )
        # ScheduleAgent 未 start（不订阅 produce），此处显式调用其 handle_event
        self._schedule_agent.handle_event(event)
        slot = self._find_slot(topic_id)
        if slot is not None:
            return {
                "production_id": production_id,
                "topic_id": topic_id,
                "scheduled": True,
                "scheduled_at": slot.scheduled_time.isoformat(),
                "scheduled_platform": slot.platform,
                "bridged": True,
                "message": "agent_bridge: scheduled via ScheduleAgent",
            }
        return {
            "production_id": production_id,
            "topic_id": topic_id,
            "scheduled": False,
            "scheduled_at": None,
            "scheduled_platform": payload.get("platform"),
            "bridged": True,
            "message": "agent_bridge: schedule skipped (unknown platform/no slot, fail-closed)",
        }

    def approve_and_schedule(
        self, production_id: str, user_id: str = "", notes: str = "",
    ) -> dict:
        """Checkpoint B：审核通过 → 标记 Mem + 触发 ScheduleAgent 排期。"""
        if not bridge_enabled():
            raise RuntimeError("AgentBridge disabled via BREAKER_AGENT_BRIDGE")
        self.ensure_started()
        provider = self._provider()
        if provider is not None and hasattr(provider, "approve_production"):
            provider.approve_production(production_id, user_id, notes)
        record = self._read_production_record(production_id)
        payload = self._build_completion_payload(production_id, record)
        return self._trigger_schedule(production_id, payload)

    def confirm_and_schedule(
        self, production_id: str, user_id: str = "", edits: Optional[List[dict]] = None,
    ) -> dict:
        """Checkpoint C：确认初稿（PowerHandoverFSM）→ 触发 ScheduleAgent 排期。"""
        if not bridge_enabled():
            raise RuntimeError("AgentBridge disabled via BREAKER_AGENT_BRIDGE")
        self.ensure_started()
        provider = self._provider()
        if provider is not None and hasattr(provider, "confirm_draft"):
            provider.confirm_draft(production_id, user_id, True, edits or [])
        record = self._read_production_record(production_id)
        payload = self._build_completion_payload(production_id, record)
        result = self._trigger_schedule(production_id, payload)
        # 合并 confirm 语义
        result["status"] = "confirmed"
        result["mode"] = "production_mode"
        return result

    def _on_content_published(self, event: Event) -> None:
        """ScheduleAgent 发布 CONTENT_PUBLISHED → 写回 Mem 排期结果。"""
        payload = event.payload or {}
        topic_id = payload.get("topic_id", "")
        scheduled_time = payload.get("scheduled_time", "")
        platform = payload.get("platform", "")
        market = payload.get("market", "cn")
        metrics = payload.get("metrics", {}) or {}

        prod_id = self._topic_to_prod.get(topic_id)
        if not prod_id:
            # 兜底：按 topic_id 反查 Mem production
            p = self._provider()
            store = getattr(p, "_productions", None) if p else None
            if isinstance(store, dict):
                for pid, rec in store.items():
                    if rec.get("topic_id") == topic_id:
                        prod_id = pid
                        break
        if not prod_id:
            return
        p = self._provider()
        store = getattr(p, "_productions", None) if p else None
        if not isinstance(store, dict) or prod_id not in store:
            return
        rec = store[prod_id]
        rec["scheduled_at"] = scheduled_time
        rec["scheduled_time"] = scheduled_time
        rec["scheduled_platform"] = platform
        rec["scheduled_market"] = market
        rec["schedule_status"] = "scheduled"
        rec["schedule_metrics"] = metrics

    # ============== v6.1 互操作 ==============

    def export_timeline(self, production_id: str, format: str = "standard",
                        include_scenes: bool = True) -> Optional[dict]:
        """v6.1: SceneGraph 标准时间线导出（回退到 Provider）"""
        if not bridge_enabled():
            return None
        p = self._provider()
        if p is not None and hasattr(p, "export_timeline"):
            return p.export_timeline(production_id, format)
        return None

    def retake_from_phase(self, production_id: str, phase_id: str,
                          options: Optional[dict] = None) -> Optional[dict]:
        """v6.1: Phase 级 Retake（桥到 Provider + 标记生产记录）"""
        if not bridge_enabled():
            return None
        p = self._provider()
        if p is None or not hasattr(p, "retake_from_phase"):
            return None
        result = p.retake_from_phase(production_id, phase_id, options)
        # 桥接到生产记录
        store = getattr(p, "_productions", None)
        if isinstance(store, dict) and production_id in store:
            store[production_id]["status"] = "retaking"
            store[production_id]["phase"] = phase_id
            store[production_id]["retake_from_phase"] = result
        return result
