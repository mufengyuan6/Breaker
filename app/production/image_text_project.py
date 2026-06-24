"""ImageTextProject — 图文项目上下文（与 VideoProject 并列）

v5.1: 页级大纲 + 风格锚 + 资产 + 配文包，为 Page Retake / 调色唯一真相来源。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional, Set


class PageRole(str, Enum):
    COVER = "cover"
    CONTENT = "content"
    CTA = "cta"


@dataclass
class PageOutline:
    page_id: str
    role: PageRole = PageRole.CONTENT
    title: str = ""
    body: str = ""
    visual_prompt: str = ""
    text_on_image: Optional[str] = None
    order: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "page_id": self.page_id,
            "role": self.role.value if isinstance(self.role, PageRole) else self.role,
            "title": self.title,
            "body": self.body,
            "visual_prompt": self.visual_prompt,
            "text_on_image": self.text_on_image,
            "order": self.order,
        }


@dataclass
class PageAsset:
    page_id: str
    image_url: Optional[str] = None
    status: str = "pending"  # pending | generating | ready | failed
    seed: Optional[int] = None
    model: Optional[str] = None
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "page_id": self.page_id,
            "image_url": self.image_url,
            "status": self.status,
            "seed": self.seed,
            "model": self.model,
            "error": self.error,
        }


@dataclass
class CopyPack:
    """文案 / 图文配文共用出口字段"""
    title: str = ""
    title_variants: List[str] = field(default_factory=list)
    caption: str = ""
    tags: List[str] = field(default_factory=list)
    cta: str = ""
    cover_text: str = ""
    cover_text_variants: List[str] = field(default_factory=list)
    compliance: Dict[str, Any] = field(default_factory=dict)
    tone: str = ""
    content: str = ""
    notes: str = ""
    image_suggestions: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "title": self.title,
            "title_variants": list(self.title_variants),
            "caption": self.caption,
            "tags": list(self.tags),
            "cta": self.cta,
            "cover_text": self.cover_text,
            "cover_text_variants": list(self.cover_text_variants),
            "compliance": dict(self.compliance),
            "tone": self.tone,
            "content": self.content,
            "notes": self.notes,
            "image_suggestions": list(self.image_suggestions),
        }


@dataclass
class ImageTextProject:
    """图文项目完整上下文"""
    project_id: str
    topic_id: str = ""
    platform: str = "xiaohongshu"
    aspect_ratio: str = "3:4"  # 3:4 | 1:1
    page_count: int = 6
    template_id: Optional[str] = None
    outline: List[PageOutline] = field(default_factory=list)
    style_anchor_url: Optional[str] = None
    assets: Dict[str, PageAsset] = field(default_factory=dict)
    copy_pack: Optional[CopyPack] = None
    visual_constraints: Dict[str, Any] = field(default_factory=dict)
    conversation_history: List[Dict[str, Any]] = field(default_factory=list)
    generation_log: List[Dict[str, Any]] = field(default_factory=list)
    confirmed_pages: Set[str] = field(default_factory=set)
    production_mode: str = "draft_pending"
    created_at: str = field(default_factory=lambda: datetime.utcnow().isoformat())

    def log_generation(self, stage: str, data: Dict[str, Any]) -> None:
        self.generation_log.append({
            "stage": stage,
            "data": data,
            "ts": datetime.utcnow().isoformat(),
        })

    def get_page(self, page_id: str) -> Optional[PageOutline]:
        for p in self.outline:
            if p.page_id == page_id:
                return p
        return None

    def set_asset(self, asset: PageAsset) -> None:
        self.assets[asset.page_id] = asset

    def all_pages_ready(self) -> bool:
        if not self.outline:
            return False
        for p in self.outline:
            a = self.assets.get(p.page_id)
            if a is None or a.status != "ready":
                return False
        return True

    def cover_ready(self) -> bool:
        covers = [p for p in self.outline if p.role == PageRole.COVER]
        if not covers:
            return False
        a = self.assets.get(covers[0].page_id)
        return a is not None and a.status == "ready"

    def export_pack(self) -> Dict[str, Any]:
        """图文标准出口包 Schema"""
        pages = []
        for p in sorted(self.outline, key=lambda x: x.order):
            asset = self.assets.get(p.page_id)
            pages.append({
                **p.to_dict(),
                "image_url": asset.image_url if asset else None,
                "status": asset.status if asset else "pending",
            })
        pack = self.copy_pack.to_dict() if self.copy_pack else {}
        return {
            "content_type": "image_text",
            "platform": self.platform,
            "aspect_ratio": self.aspect_ratio,
            "style_anchor_url": self.style_anchor_url,
            "pages": pages,
            "title_variants": pack.get("title_variants", []),
            "caption": pack.get("caption", ""),
            "tags": pack.get("tags", []),
            "cta": pack.get("cta", ""),
            "cover_text": pack.get("cover_text", ""),
            "compliance": pack.get("compliance", {}),
            "project_id": self.project_id,
            "topic_id": self.topic_id,
        }

    def to_dict(self) -> Dict[str, Any]:
        return {
            "project_id": self.project_id,
            "topic_id": self.topic_id,
            "platform": self.platform,
            "aspect_ratio": self.aspect_ratio,
            "page_count": self.page_count,
            "template_id": self.template_id,
            "outline": [p.to_dict() for p in self.outline],
            "style_anchor_url": self.style_anchor_url,
            "assets": {k: v.to_dict() for k, v in self.assets.items()},
            "copy_pack": self.copy_pack.to_dict() if self.copy_pack else None,
            "visual_constraints": self.visual_constraints,
            "production_mode": self.production_mode,
            "confirmed_pages": list(self.confirmed_pages),
        }
