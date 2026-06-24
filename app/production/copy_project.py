"""CopyProject — 文案项目上下文 + 出口包

v5.1: C-1～C-4 流水线的唯一真相来源；与图文 CopyPack 字段对齐。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional

from app.production.image_text_project import CopyPack


@dataclass
class CopyProject:
    project_id: str
    topic_id: str = ""
    platform: str = "xiaohongshu"
    template_id: str = ""
    structure_outline: List[Dict[str, Any]] = field(default_factory=list)
    tone: str = "种草风"
    pack: CopyPack = field(default_factory=CopyPack)
    content_md: str = ""
    card_pages: Optional[List[Dict[str, Any]]] = None
    production_mode: str = "draft_pending"
    generation_log: List[Dict[str, Any]] = field(default_factory=list)
    created_at: str = field(default_factory=lambda: datetime.utcnow().isoformat())

    def log_generation(self, stage: str, data: Dict[str, Any]) -> None:
        self.generation_log.append({
            "stage": stage,
            "data": data,
            "ts": datetime.utcnow().isoformat(),
        })

    def export_pack(self) -> Dict[str, Any]:
        """标准出口包 Schema（content_type=text）"""
        p = self.pack
        title = p.title or (p.title_variants[0] if p.title_variants else "")
        return {
            "content_type": "text",
            "platform": self.platform,
            "template_id": self.template_id,
            "title": title,
            "title_variants": list(p.title_variants),
            "content": self.content_md or p.content,
            "caption": p.caption or self.content_md,
            "tags": list(p.tags),
            "cta": p.cta,
            "cover_text": p.cover_text,
            "cover_text_variants": list(p.cover_text_variants),
            "image_suggestions": list(p.image_suggestions),
            "tone": p.tone or self.tone,
            "compliance": dict(p.compliance),
            "notes": p.notes,
            "project_id": self.project_id,
            "topic_id": self.topic_id,
            "card_pages": self.card_pages,
        }

    def to_dict(self) -> Dict[str, Any]:
        return {
            "project_id": self.project_id,
            "topic_id": self.topic_id,
            "platform": self.platform,
            "template_id": self.template_id,
            "structure_outline": list(self.structure_outline),
            "tone": self.tone,
            "pack": self.pack.to_dict(),
            "content_md": self.content_md,
            "card_pages": self.card_pages,
            "production_mode": self.production_mode,
        }
