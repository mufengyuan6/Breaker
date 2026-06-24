"""SceneGraph — 场景图数据结构（Remotion + ViMax 双格式）

Design 20.1/20.2 + v6.1 标准时间轴导出:
- SceneGraph: Remotion 专用，scenes 列表（text_card/image_stitch/motion_graphic）
- ViMaxSceneGraph: ViMax 专用，scene_sequence + diffusion_prompts + camera_params
- Scene: 单个场景（position/duration/type/content/audio_cue/caption）
- Standard Timeline JSON: 与 Freecut/LTX Director 互操作的标准格式
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


@dataclass
class Scene:
    """单个场景（Design 20.1）"""
    position: int          # 时间点（秒）
    duration: float        # 持续时间
    type: str              # "text_card" / "image_stitch" / "motion_graphic" / "video"
    subtype: str           # 画面类型细分
    content: Dict[str, Any] = field(default_factory=dict)  # 画面内容
    audio_cue: Optional[Dict[str, Any]] = None             # 音频 cues
    caption: Optional[str] = None                           # 字幕

    def to_dict(self) -> dict:
        return {
            "position": self.position,
            "duration": self.duration,
            "type": self.type,
            "subtype": self.subtype,
            "content": self.content,
            "audio_cue": self.audio_cue,
            "caption": self.caption,
        }


@dataclass
class SceneGraph:
    """Remotion 专用 SceneGraph（Design 20.1）"""
    topic_id: str
    topic_title: str = ""
    script: str = ""
    scene_count: int = 0
    scenes: List[Scene] = field(default_factory=list)
    render_framework: str = "remotion"
    confidence: float = 0.85
    generated_at: str = field(default_factory=lambda: datetime.now().isoformat())

    def to_dict(self) -> dict:
        return {
            "topic_id": self.topic_id,
            "topic_title": self.topic_title,
            "script": self.script,
            "scene_count": self.scene_count,
            "scenes": [s.to_dict() for s in self.scenes],
            "render_framework": self.render_framework,
            "confidence": self.confidence,
            "generated_at": self.generated_at,
        }

    def total_duration(self) -> float:
        """计算总时长"""
        if not self.scenes:
            return 0.0
        last = max(s.position + s.duration for s in self.scenes)
        return last

    def to_standard_timeline_json(self) -> Dict[str, Any]:
        """导出标准时间轴 JSON 格式（v6.1 互操作）

        Schema 兼容 Freecut / LTX Director 2.0 / ArcReel
        支持视频、音频、字幕多轨导出
        """
        from datetime import datetime

        # 构建 tracks
        video_clips = []
        audio_clips = []
        caption_clips = []

        current_time = 0.0
        for scene in self.scenes:
            # 视频/画面轨
            clip = {
                "id": f"clip-{scene.position}",
                "start": current_time,
                "end": current_time + scene.duration,
                "type": scene.type,
                "subtype": scene.subtype,
                "content": scene.content,
            }
            if scene.content.get("asset_url"):
                clip["asset_url"] = scene.content["asset_url"]
            video_clips.append(clip)

            # 字幕轨（如果有）
            if scene.caption:
                caption_clips.append({
                    "id": f"caption-{scene.position}",
                    "start": current_time,
                    "end": current_time + scene.duration,
                    "text": scene.caption,
                })

            # 音频 cues（如果有）
            if scene.audio_cue:
                audio_clips.append({
                    "id": f"audio-{scene.position}",
                    "start": current_time,
                    "end": current_time + scene.duration,
                    "cue": scene.audio_cue,
                })

            current_time += scene.duration

        tracks = []
        if video_clips:
            tracks.append({"type": "video", "clips": video_clips})
        if audio_clips:
            tracks.append({"type": "audio", "clips": audio_clips})
        if caption_clips:
            tracks.append({"type": "caption", "clips": caption_clips})

        return {
            "version": "1.0",
            "metadata": {
                "topic_id": self.topic_id,
                "topic_title": self.topic_title,
                "total_duration": self.total_duration(),
                "export_from": "breaker",
                "export_at": datetime.utcnow().isoformat() + "Z",
                "scene_count": len(self.scenes),
            },
            "timeline": {
                "tracks": tracks,
                "transitions": [],  # 预留转场配置
            },
        }


@dataclass
class ViMaxSceneGraph:
    """ViMax 专用 SceneGraph（Design 20.2）"""
    topic_id: str
    script: str = ""
    scene_sequence: List[str] = field(default_factory=list)      # 场景序列
    diffusion_prompts: List[str] = field(default_factory=list)   # 每场景 prompt
    camera_params: List[Dict[str, Any]] = field(default_factory=list)  # 运镜参数
    style_guidance: Dict[str, Any] = field(default_factory=dict)       # 风格引导
    render_settings: Dict[str, Any] = field(default_factory=dict)      # 渲染设置
    render_framework: str = "vimax"
    generated_at: str = field(default_factory=lambda: datetime.now().isoformat())

    def to_dict(self) -> dict:
        return {
            "topic_id": self.topic_id,
            "script": self.script,
            "scene_sequence": self.scene_sequence,
            "diffusion_prompts": self.diffusion_prompts,
            "camera_params": self.camera_params,
            "style_guidance": self.style_guidance,
            "render_settings": self.render_settings,
            "render_framework": self.render_framework,
            "generated_at": self.generated_at,
        }

    def total_duration(self) -> float:
        """从 render_settings 推算总时长"""
        return self.render_settings.get("duration", len(self.scene_sequence) * 5)
