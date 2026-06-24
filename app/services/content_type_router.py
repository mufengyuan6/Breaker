"""ContentTypeRouter — 三类内容 SOP 路由

v5.1:
- 视频：Audio-Driven 六阶段（phases 对外仍兼容 [1,2,3,4] 业务编号 + labels）
- 图文：IT-1～IT-5（phases [1,2,3,4,5]）
- 文案：C-1～C-4（phases [1,2,3,4]）
- 产品默认 content_type：image_text（resolve）；from_string 非法串仍 VIDEO（脏数据保护）
"""
from __future__ import annotations

from enum import Enum
from typing import Any, Dict, List, Optional


class ContentType(str, Enum):
    VIDEO = "video"
    IMAGE_TEXT = "image_text"
    TEXT = "text"


class ContentTypeRouter:
    """三类内容 SOP 路由（v5.1 全量规格）"""

    DEFAULT_CONTENT_TYPE = ContentType.IMAGE_TEXT

    SOP_CONFIG: Dict[ContentType, Dict[str, Any]] = {
        ContentType.VIDEO: {
            "sop_id": "video-sop-v5",
            "phases": [1, 2, 3, 4],  # 对外兼容编号；实现侧 Audio-Driven 1-6
            "phase_labels": ["P1", "P2_tts", "P3_storyboard", "P4_visual", "P5_composite", "P6_director"],
            "entry": "_run_audio_driven_sop",
            "project_cls": "VideoProject",
            "enable_ai_editor": False,
            "enable_ai_color": False,
            "enable_timeline": True,
            "enable_cover_editor": True,
            "enable_page_outline": False,
            "enable_page_retake": False,
            "enable_style_anchor": False,
            "enable_compliance_guard": True,
            "enable_card_upgrade": False,
            "audio_driven": True,
            "rhythm": "medium",
            "harness_layers": ["L0", "L1", "L2", "L3", "L4", "L5"],
        },
        ContentType.IMAGE_TEXT: {
            "sop_id": "image-sop-v51",
            "phases": [1, 2, 3, 4, 5],  # IT-1～IT-5
            "phase_labels": ["IT-1", "IT-2", "IT-3", "IT-4", "IT-5"],
            "entry": "_run_image_text_sop",
            "project_cls": "ImageTextProject",
            "enable_ai_editor": False,
            "enable_ai_color": True,
            "enable_timeline": False,
            "enable_cover_editor": False,
            "enable_page_outline": True,
            "enable_page_retake": True,
            "enable_style_anchor": True,
            "enable_compliance_guard": True,
            "enable_card_upgrade": False,
            "audio_driven": False,
            "default_aspect": "3:4",
            "page_count_range": (3, 15),
            "default_page_count": 6,
            "harness_layers": ["L3", "L3b", "L5i"],
        },
        ContentType.TEXT: {
            "sop_id": "text-sop-v51",
            "phases": [1, 2, 3, 4],  # C-1～C-4
            "phase_labels": ["C-1", "C-2", "C-3", "C-4"],
            "entry": "_run_copy_sop",
            "project_cls": "CopyProject",
            "enable_ai_editor": True,
            "enable_ai_color": False,
            "enable_timeline": False,
            "enable_cover_editor": False,
            "enable_page_outline": False,
            "enable_page_retake": False,
            "enable_style_anchor": False,
            "enable_compliance_guard": True,
            "enable_card_upgrade": True,
            "audio_driven": False,
            "harness_layers": ["L3", "L3b"],
        },
    }

    def resolve(self, payload: Optional[dict] = None) -> ContentType:
        """产品缺省：无 content_type → image_text"""
        payload = payload or {}
        raw = payload.get("content_type")
        if not raw:
            return self.DEFAULT_CONTENT_TYPE
        try:
            return ContentType(str(raw).lower())
        except ValueError:
            return self.DEFAULT_CONTENT_TYPE

    def get_sop_config(self, content_type: ContentType) -> Dict[str, Any]:
        return dict(
            self.SOP_CONFIG.get(
                content_type,
                self.SOP_CONFIG[self.DEFAULT_CONTENT_TYPE],
            )
        )

    def entry_method(self, content_type: ContentType) -> str:
        return str(self.get_sop_config(content_type).get("entry", "_run_legacy_sop"))

    def get_phases(self, content_type: ContentType) -> list:
        cfg = self.get_sop_config(content_type)
        return list(cfg.get("phases", [1, 2, 3, 4]))

    def get_phase_labels(self, content_type: ContentType) -> List[str]:
        cfg = self.get_sop_config(content_type)
        return list(cfg.get("phase_labels", []))

    def get_max_phase(self, content_type: ContentType) -> int:
        phases = self.get_phases(content_type)
        return max(phases) if phases else 1

    def is_phase_included(self, content_type: ContentType, phase: int) -> bool:
        return phase in self.get_phases(content_type)

    def is_audio_driven(self, content_type: ContentType) -> bool:
        cfg = self.get_sop_config(content_type)
        return bool(cfg.get("audio_driven", False))

    def get_feature_flags(self, content_type: ContentType) -> Dict[str, bool]:
        cfg = self.get_sop_config(content_type)
        return {
            "ai_editor": bool(cfg.get("enable_ai_editor", False)),
            "ai_color": bool(cfg.get("enable_ai_color", False)),
            "timeline": bool(cfg.get("enable_timeline", False)),
            "cover_editor": bool(cfg.get("enable_cover_editor", False)),
            "audio_driven": bool(cfg.get("audio_driven", False)),
            "page_outline": bool(cfg.get("enable_page_outline", False)),
            "page_retake": bool(cfg.get("enable_page_retake", False)),
            "style_anchor": bool(cfg.get("enable_style_anchor", False)),
            "compliance_guard": bool(cfg.get("enable_compliance_guard", False)),
            "card_upgrade": bool(cfg.get("enable_card_upgrade", False)),
        }

    def describe_flow(self, content_type: ContentType) -> str:
        labels = self.get_phase_labels(content_type)
        if content_type == ContentType.TEXT:
            chain = " → ".join(labels) if labels else "C-1～C-4"
            return f"文案生产：{chain} → 合规闸 + AI编辑浮窗"
        if content_type == ContentType.IMAGE_TEXT:
            chain = " → ".join(labels) if labels else "IT-1～IT-5"
            return f"图文生产：{chain} → 风格锚 + 单页Retake + AI调色+配文"
        chain = " → ".join(labels) if labels else "Audio-Driven"
        return f"视频生产(Audio-Driven)：{chain} → 对话式修改"

    def validate_phase_sequence(
        self,
        content_type: ContentType,
        phases: list,
    ) -> bool:
        expected = self.get_phases(content_type)
        return list(phases) == expected

    @classmethod
    def all_types(cls) -> list:
        return [ContentType.VIDEO, ContentType.IMAGE_TEXT, ContentType.TEXT]

    @classmethod
    def from_string(cls, s: str) -> ContentType:
        """安全转换；失败返回 VIDEO（脏数据保护，非产品缺省）"""
        try:
            return ContentType(str(s).lower())
        except ValueError:
            return ContentType.VIDEO
