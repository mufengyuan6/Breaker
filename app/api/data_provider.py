"""DataProvider — 数据提供者协议（Protocol 注入，测试时 Mock）

v6.1: 从 main.py 提取为独立模块，解决 main ↔ mem_provider 循环依赖。
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional


class DataProvider:
    """数据提供者（Protocol 注入，测试时 Mock）"""
    def get_user_identity(self, user_id: str) -> Optional[dict]:
        return None

    def save_user_interest(self, user_id: str, interests: List[str],
                           likes: List[str], dislikes: List[str]) -> str:
        return f"identity_{user_id}"

    def get_topic_strategy(self, date: str) -> List[dict]:
        return []

    def select_topic(self, topic_id: str, user_id: str) -> str:
        return f"prod_{topic_id}"

    def get_production_queue(self) -> dict:
        return {"active": [], "completed": [], "queue": [], "total": 0}

    def approve_production(self, prod_id: str, user_id: str, notes: str) -> bool:
        return True

    def get_style_registry(self) -> dict:
        return {"engines": [], "styles": []}

    def get_weekly_review(self, start: str, end: str) -> dict:
        return {}

    def apply_suggestions(self, suggestion_ids: List[str], user_id: str) -> int:
        return 0

    def get_data_sources(self) -> List[dict]:
        """返回数据源状态（CircuitBreaker 状态 + 可用性）"""
        return []

    def get_lineage(self, task_id: str) -> dict:
        """返回生产溯源记录（AssetLineage）"""
        return {"task_id": task_id, "records": [], "total_steps": 0}

    def get_feature_flags(self, user_id: str) -> dict:
        """返回功能权限状态（FeatureFlag）"""
        return {"trust_level": "L1", "flags": {}}

    def get_guard_status(self) -> dict:
        """返回安全过滤统计（v3: Pre-LLM Guard）"""
        return {"total_checked": 0, "blocked_count": 0,
                "blocked_by_reason": {}, "guard_active": True}

    def get_llm_route_status(self) -> dict:
        """返回 LLM 路由状态（v3: Cost-Aware Router）"""
        return {"enabled": True, "available_tiers": [],
                "task_types": []}

    def get_trace(self, trace_id: str) -> dict:
        """返回全链路追踪（v3: TraceManager）"""
        return {}

    def get_short_memory(self, user_id: str, memory_type: str,
                         limit: int = 20) -> dict:
        """返回短期记忆（v3: MemoryManager Redis）"""
        return {"items": [], "total": 0}

    def get_long_memory(self, user_id: str, memory_type: str,
                        limit: int = 20) -> dict:
        """返回长期记忆（v3: MemoryManager MySQL）"""
        return {"items": [], "total": 0}

    # ============== v4 新增方法 ==============

    def get_personal_recommend(self, user_id: str) -> dict:
        """个人专属推荐（v4: ProfileEngine 偏好向量驱动）"""
        return {"recommendations": [], "reason": "", "timestamp": ""}

    def confirm_draft(self, production_id: str, user_id: str,
                      confirmed: bool, edits: List[dict]) -> dict:
        """确认初稿（v4: PowerHandoverFSM draft→confirmed→production_mode）"""
        return {"status": "confirmed", "mode": "production_mode",
                "message": ""}

    def get_works_list(self, user_id: str, status: str = "all",
                       page: int = 1, limit: int = 20) -> dict:
        """作品列表（v4 Screen 4）"""
        return {"works": [], "total": 0}

    def schedule_content(self, work_id: str, req) -> dict:
        """排期（v4 Screen 4）"""
        return {"status": "scheduled"}

    def get_profile(self, user_id: str, account_id: str = "default") -> dict:
        """被动画像（v4: ProfileEngine）"""
        return {"stage": 3, "stage_label": "exploration",
                "preference_vector": {}, "theme_context": {},
                "alpha_preset": "balanced"}

    def get_collections(self, user_id: str, account_id: str = "default") -> dict:
        """收藏列表（v4 Screen 5）"""
        return {"collections": [], "total": 0, "user_id": user_id, "account_id": account_id}

    def add_collection(self, user_id: str, account_id: str,
                       collection_type: str, content: dict) -> dict:
        """添加收藏（v4: CollectionManager）"""
        return {"collection_id": "", "imported": False,
                "requires_confirmation": False, "auto_config": {},
                "categories": []}

    def confirm_import(self, user_id: str, import_id: str,
                       selected_dimensions: List[str], confirmed: bool) -> dict:
        """导入确认（v4: CollectionManager）"""
        return {"status": "confirmed", "preference_updated": {}}

    def get_penetration(self, user_id: str, penetration_type: str,
                        account_id: str = "default") -> dict:
        """渗透提示（v4: ProfileEngine.PenetrationTrigger）"""
        return {"trigger_state": "recommend", "content": "",
                "options": [], "confidence": 0.0}

    def set_alpha_preset(self, user_id: str, preset: str) -> dict:
        """记忆权重档位（v4: ProfileEngine.set_alpha_preset）"""
        return {"weights": {"explicit": 1.5, "inferred": 1.0, "initial": 0.7}}

    # ============== v5.1 图文 / 文案 生产薄层 ==============

    def run_production(self, content_type: str, topic: dict,
                       options: Optional[dict] = None) -> dict:
        """启动生产（v5.1: content_type 分流）"""
        return {
            "production_id": "prod_mock",
            "content_type": content_type or "image_text",
            "status": "producing",
            "handover": "draft_pending",
            "message": "mock run",
        }

    def get_outline(self, production_id: str) -> dict:
        """图文大纲 GET（IT-2）"""
        return {"production_id": production_id, "outline": [], "page_count": 0}

    def update_outline(self, production_id: str, outline: List[dict],
                       confirm: bool = False) -> dict:
        """图文大纲 PUT / 确认"""
        return {
            "production_id": production_id,
            "outline": outline,
            "confirmed": confirm,
            "handover": "production_mode" if confirm else "draft_pending",
        }

    def retake_page(self, production_id: str, page_id: str,
                    new_prompt: Optional[str] = None,
                    keep_style: bool = True) -> dict:
        """图文单页重绘"""
        return {
            "production_id": production_id,
            "page_id": page_id,
            "image_url": f"mock://{production_id}/{page_id}_retake.png",
            "status": "ready",
            "keep_style": keep_style,
        }

    def get_copy_pack(self, production_id: str) -> dict:
        """配文 / 文案出口包"""
        return {
            "production_id": production_id,
            "content_type": "text",
            "title": "",
            "title_variants": [],
            "caption": "",
            "content": "",
            "tags": [],
            "cta": "",
            "cover_text": "",
            "compliance": {"pass": True, "hits": []},
        }

    def get_production_meta(self, production_id: str) -> dict:
        """WS/进度用生产元数据（content_type、outline、assets）"""
        return {
            "production_id": production_id,
            "content_type": "video",
            "status": "producing",
            "phase": "phase1",
            "progress": 0,
            "outline": [],
            "assets": {},
            "page_count": 0,
        }

    # ============== v6.1 互操作模块 ==============

    def export_timeline(self, production_id: str, format: str = "standard",
                        include_scenes: bool = True) -> dict:
        """v6.1: SceneGraph 标准时间线导出（Design 20.1/20.3）"""
        return {
            "production_id": production_id,
            "format": format,
            "timeline": {},
            "scene_count": 0,
            "total_duration": 0.0,
            "status": "exported",
        }

    def retake_from_phase(self, production_id: str, phase_id: str,
                          options: Optional[dict] = None) -> dict:
        """v6.1: Phase 级 Retake（Design 20.4）"""
        return {
            "production_id": production_id,
            "phase_id": phase_id,
            "status": "retake_started",
            "checkpoint_restored": True,
            "affected_phases": [],
            "message": "retake from phase started",
        }

    def get_cost_breakdown(self, production_id: str) -> dict:
        """v6.1: 费用追踪三级下钻（Design 20.5）"""
        return {
            "production_id": production_id,
            "total_cost": 0.0,
            "currency": "CNY",
            "phase_costs": [],
            "api_calls": [],
            "model": "",
        }
