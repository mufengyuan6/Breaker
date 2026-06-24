"""VideoProject — 视频项目完整上下文模型

v5 核心设计（源自 Medeo 技术分析）：
VideoProject 包含 timeline + script + characters + conversation_history + confirmed_segments，
修改时只影响未确认片段，对话式编辑的基础。

数据结构：
- VideoProject: 项目根容器
- Timeline: 多轨道时间轴
- Track: 单轨道（video/audio）
- Clip: 视频片段
- AudioSegment: TTS 配音片段（音频时长驱动分镜）
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional, Callable
from enum import Enum
import json


# ============================================================================
# Enums
# ============================================================================

class TrackType(str, Enum):
    VIDEO = "video"
    AUDIO = "audio"


# ============================================================================
# Data Models
# ============================================================================

@dataclass
class AudioSegment:
    """TTS 配音片段 — Audio-Driven 核心锚点

    每个 AudioSegment 对应一个场景的对白配音，
    其 duration_sec 是后续分镜和画面生成的时间锚点。
    """
    scene_id: str
    text: str                           # 对白文本
    duration_sec: float                 # TTS 生成的实际时长
    start_sec: float                    # 在总时间轴中的开始位置
    end_sec: float                      # 在总时间轴中的结束位置
    audio_url: Optional[str] = None     # 音频文件 URL
    voice_id: Optional[str] = None      # 配音角色 ID
    speed: float = 1.0                 # 语速
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "scene_id": self.scene_id,
            "text": self.text,
            "duration_sec": self.duration_sec,
            "start_sec": self.start_sec,
            "end_sec": self.end_sec,
            "audio_url": self.audio_url,
            "voice_id": self.voice_id,
            "speed": self.speed,
        }


@dataclass
class Clip:
    """视频片段 — 一个分镜画面

    其 start_sec/end_sec 与对应 AudioSegment 的时长对齐，
    实现音画天然同步。
    """
    scene_id: str
    visual_url: Optional[str] = None    # 画面文件 URL
    visual_prompt: Optional[str] = None # 画面生成提示词
    duration_sec: float = 5.0           # 片段时长
    start_sec: float = 0.0              # 在时间轴中的开始位置
    end_sec: float = 5.0                # 在时间轴中的结束位置
    confirmed: bool = False             # 用户是否已确认（锁定）
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "scene_id": self.scene_id,
            "visual_url": self.visual_url,
            "visual_prompt": self.visual_prompt,
            "duration_sec": self.duration_sec,
            "start_sec": self.start_sec,
            "end_sec": self.end_sec,
            "confirmed": self.confirmed,
        }


@dataclass
class Track:
    """轨道 — 视频轨或音频轨"""
    track_type: TrackType
    clips: List[Clip] = field(default_factory=list)
    audio_segments: List[AudioSegment] = field(default_factory=list)

    @property
    def type_name(self) -> str:
        return self.track_type.value

    def total_duration(self) -> float:
        """轨道总时长"""
        if self.track_type == TrackType.VIDEO:
            end = max((c.end_sec for c in self.clips), default=0.0)
        else:
            end = max((a.end_sec for a in self.audio_segments), default=0.0)
        return end

    def get_clip_by_scene(self, scene_id: str) -> Optional[Clip]:
        if self.track_type == TrackType.VIDEO:
            for clip in self.clips:
                if clip.scene_id == scene_id:
                    return clip
        return None

    def replace_clip(self, scene_id: str, new_clip: Clip) -> bool:
        """替换指定场景的 clip"""
        for i, clip in enumerate(self.clips):
            if clip.scene_id == scene_id:
                self.clips[i] = new_clip
                return True
        return False

    def insert_clip(self, at_sec: float, new_clip: Clip) -> None:
        """在指定时间位置插入 clip"""
        # Shift all clips after insertion point
        shift = new_clip.duration_sec
        for clip in self.clips:
            if clip.start_sec >= at_sec:
                clip.start_sec += shift
                clip.end_sec += shift
        # Set the new clip's position
        new_clip.start_sec = at_sec
        new_clip.end_sec = at_sec + new_clip.duration_sec
        self.clips.append(new_clip)
        self.clips.sort(key=lambda c: c.start_sec)

    def delete_clip(self, scene_id: str) -> Optional[Clip]:
        """删除指定场景的 clip，返回被删除的 clip"""
        for i, clip in enumerate(self.clips):
            if clip.scene_id == scene_id:
                removed = self.clips.pop(i)
                # Compact following clips
                shift = removed.duration_sec
                for c in self.clips:
                    if c.start_sec > removed.start_sec:
                        c.start_sec -= shift
                        c.end_sec -= shift
                return removed
        return None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "track_type": self.track_type.value,
            "clips": [c.to_dict() for c in self.clips],
            "audio_segments": [a.to_dict() for a in self.audio_segments],
        }


@dataclass
class Timeline:
    """多轨道时间轴"""
    tracks: List[Track] = field(default_factory=list)
    duration_sec: float = 60.0          # 预期总时长

    @property
    def video_track(self) -> Optional[Track]:
        for t in self.tracks:
            if t.track_type == TrackType.VIDEO:
                return t
        return None

    @property
    def audio_track(self) -> Optional[Track]:
        for t in self.tracks:
            if t.track_type == TrackType.AUDIO:
                return t
        return None

    def add_track(self, track: Track) -> None:
        existing = {t.track_type for t in self.tracks}
        if track.track_type in existing:
            raise ValueError(f"Track of type {track.track_type.value} already exists")
        self.tracks.append(track)

    def replace_clip(self, scene_id: str, new_clip: Clip) -> bool:
        vt = self.video_track
        if vt:
            return vt.replace_clip(scene_id, new_clip)
        return False

    def insert_clip(self, at_sec: float, new_clip: Clip) -> None:
        vt = self.video_track
        if not vt:
            vt = Track(track_type=TrackType.VIDEO)
            self.tracks.append(vt)
        vt.insert_clip(at_sec, new_clip)

    def delete_clip(self, scene_id: str) -> Optional[Clip]:
        vt = self.video_track
        if vt:
            return vt.delete_clip(scene_id)
        return None

    def total_duration(self) -> float:
        return max(
            (t.total_duration() for t in self.tracks),
            default=0.0,
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "duration_sec": self.duration_sec,
            "tracks": [t.to_dict() for t in self.tracks],
        }


# ============================================================================
# v6: Character + ImageRef（来源：与光AI「六视图」）
# ============================================================================

@dataclass
class ImageRef:
    """图像引用 — 六视图定妆/帧帧衔接"""
    url: str
    width: int = 1920
    height: int = 1080
    format: str = "png"
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {"url": self.url, "width": self.width,
                "height": self.height, "format": self.format}


@dataclass
class Character:
    """角色定义（v6 六视图扩展）

    与光AI 核心：先生成6角度定妆图锁定外观，
    每次生成画面时注入对应视角 reference_view 作为 conditioning。
    六视图键: front/back/left/right/left_oblique/right_oblique
    """
    character_id: str
    name: str
    description: str = ""
    key_features: List[str] = field(default_factory=list)
    reference_views: Dict[str, ImageRef] = field(default_factory=dict)
    consistent_prompt: str = ""

    # 首尾针：镜头衔接跟踪
    last_frame_url: Optional[str] = None
    last_frame_index: int = 0

    def has_view(self, view_name: str) -> bool:
        return view_name in self.reference_views

    def get_view(self, view_name: str) -> Optional[ImageRef]:
        return self.reference_views.get(view_name)

    def set_last_frame(self, url: str, frame_index: int) -> None:
        self.last_frame_url = url
        self.last_frame_index = frame_index

    def to_dict(self) -> Dict[str, Any]:
        return {
            "character_id": self.character_id, "name": self.name,
            "description": self.description,
            "key_features": self.key_features,
            "reference_views": {k: v.to_dict()
                                for k, v in self.reference_views.items()},
            "consistent_prompt": self.consistent_prompt,
            "last_frame_url": self.last_frame_url,
            "last_frame_index": self.last_frame_index,
        }


# ============================================================================
# VideoProject
# ============================================================================

@dataclass
class VideoProject:
    """视频项目完整上下文

    对话式编辑的基础：修改时只影响未确认片段，
    已确认片段跳过后重新合成。
    """

    project_id: str
    timeline: Timeline = field(default_factory=Timeline)
    script: Optional[Dict[str, Any]] = None        # 脚本数据
    storyboard: Optional[Dict[str, Any]] = None    # 分镜数据
    style_guide: Optional[Dict[str, Any]] = None   # 风格指南
    rhythm: str = "medium"                          # 节奏: fast/medium/slow

    # v5: Audio-Driven 专用
    audio_segments: List[AudioSegment] = field(default_factory=list)

    # v6: 角色一致性（六视图定妆 + 首尾针衔接）
    characters: List[Character] = field(default_factory=list)
    last_frame_index: int = 0       # 当前已生成的最后一帧序号

    # 已确认片段（锁定，修改时跳过）
    confirmed_segments: set = field(default_factory=set)

    # 对话历史
    conversation_history: List[Dict[str, Any]] = field(default_factory=list)

    # 生成日志
    generation_log: List[Dict[str, Any]] = field(default_factory=list)

    # v6.1 Phase 级 Retake：Checkpoint 保存
    phase_checkpoints: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    # key: "phase_1_script", "phase_2_tts", "phase_3_storyboard", "phase_4_visuals", "phase_5_composite"
    # value: {script, audio_segments, storyboard, clips, final_video, timestamp}

    # 元数据
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now().isoformat())

    # ------------------------------------------------------------------
    # Segment Management
    # ------------------------------------------------------------------

    def confirm_segment(self, scene_id: str) -> None:
        """确认片段（锁定，后续修改跳过）"""
        self.confirmed_segments.add(scene_id)
        self.updated_at = datetime.now().isoformat()

    def unconfirm_segment(self, scene_id: str) -> None:
        """取消确认（解锁）"""
        self.confirmed_segments.discard(scene_id)
        self.updated_at = datetime.now().isoformat()

    def is_confirmed(self, scene_id: str) -> bool:
        return scene_id in self.confirmed_segments

    def get_unconfirmed_segments(self) -> set:
        """获取所有未确认的 scene_id"""
        all_scenes = set()
        if self.storyboard:
            scenes = self.storyboard.get("scenes", [])
            all_scenes = {s.get("id", "") for s in scenes if s.get("id")}
        return all_scenes - self.confirmed_segments

    # ------------------------------------------------------------------
    # Audio Segments
    # ------------------------------------------------------------------

    def add_audio_segment(self, seg: AudioSegment) -> None:
        self.audio_segments.append(seg)
        self.updated_at = datetime.now().isoformat()

    def get_audio_duration(self) -> float:
        """获取总配音时长"""
        return sum(a.duration_sec for a in self.audio_segments)

    def find_audio_at_time(self, t: float) -> Optional[AudioSegment]:
        """查找 t 秒时刻正在播放的音频片段"""
        for seg in self.audio_segments:
            if seg.start_sec <= t < seg.end_sec:
                return seg
        return None

    # ------------------------------------------------------------------
    # Conversation
    # ------------------------------------------------------------------

    def add_conversation(self, role: str, content: str) -> None:
        self.conversation_history.append({
            "role": role,
            "content": content,
            "timestamp": datetime.now().isoformat(),
        })

    # ------------------------------------------------------------------
    # Generation Log
    # ------------------------------------------------------------------

    def log_generation(self, step: str, result: Dict[str, Any]) -> None:
        self.generation_log.append({
            "step": step,
            "result": result,
            "timestamp": datetime.now().isoformat(),
        })

    # ------------------------------------------------------------------
    # Serialization
    # ------------------------------------------------------------------

    # ------------------------------------------------------------------
    # Phase Checkpoint (v6.1 Retake)
    # ------------------------------------------------------------------

    PHASE_NAMES = {
        "phase_1_script": "脚本生成",
        "phase_2_tts": "配音生成",
        "phase_3_storyboard": "分镜生成",
        "phase_4_visuals": "视觉生成",
        "phase_5_composite": "视频合成",
    }

    def save_phase_checkpoint(self, phase: str, data: Dict[str, Any]) -> None:
        """保存 Phase 检查点

        Args:
            phase: "phase_1_script" | "phase_2_tts" | "phase_3_storyboard" |
                   "phase_4_visuals" | "phase_5_composite"
            data: 该阶段的完整数据
        """
        if phase not in self.PHASE_NAMES:
            raise ValueError(f"Unknown phase: {phase}, must be one of {list(self.PHASE_NAMES.keys())}")

        checkpoint = {
            "phase": phase,
            "phase_name": self.PHASE_NAMES[phase],
            "data": data,
            "timestamp": datetime.now().isoformat(),
            "production_id": self.project_id,
        }
        self.phase_checkpoints[phase] = checkpoint
        self.updated_at = checkpoint["timestamp"]

    def get_phase_checkpoint(self, phase: str) -> Optional[Dict[str, Any]]:
        """获取指定 Phase 的检查点"""
        return self.phase_checkpoints.get(phase)

    def has_phase_checkpoint(self, phase: str) -> bool:
        """检查是否有指定 Phase 的检查点"""
        return phase in self.phase_checkpoints

    def retake_from_phase(self, phase: str, modifications: Dict[str, Any] = None) -> Dict[str, Any]:
        """从指定 Phase 重做

        返回该阶段的检查点数据 + 用户修改，供重新执行

        Args:
            phase: 从哪个 Phase 开始重做
            modifications: 用户在该阶段的修改（如：新脚本、新提示词）

        Returns:
            retake 指令包，包含原数据和修改
        """
        checkpoint = self.get_phase_checkpoint(phase)
        if not checkpoint:
            raise ValueError(f"No checkpoint found for phase: {phase}")

        # 标记后续所有 Phase 为失效（需要重新执行）
        phase_order = list(self.PHASE_NAMES.keys())
        current_idx = phase_order.index(phase)
        invalidated_phases = phase_order[current_idx + 1:]

        for p in invalidated_phases:
            if p in self.phase_checkpoints:
                self.phase_checkpoints[p]["invalidated"] = True
                self.phase_checkpoints[p]["invalidated_at"] = datetime.now().isoformat()

        return {
            "retake_from": phase,
            "original_data": checkpoint["data"],
            "modifications": modifications or {},
            "invalidated_phases": invalidated_phases,
            "timestamp": datetime.now().isoformat(),
        }

    def get_phase_status(self) -> Dict[str, Dict[str, Any]]:
        """获取所有 Phase 的状态"""
        status = {}
        for phase, name in self.PHASE_NAMES.items():
            checkpoint = self.phase_checkpoints.get(phase)
            status[phase] = {
                "name": name,
                "completed": checkpoint is not None,
                "timestamp": checkpoint.get("timestamp") if checkpoint else None,
                "invalidated": checkpoint.get("invalidated", False) if checkpoint else False,
            }
        return status

    def export_checkpoint_to_file(self, phase: str, file_path: str) -> None:
        """导出检查点到 JSON 文件"""
        checkpoint = self.get_phase_checkpoint(phase)
        if not checkpoint:
            raise ValueError(f"No checkpoint found for phase: {phase}")

        with open(file_path, "w", encoding="utf-8") as f:
            json.dump(checkpoint, f, ensure_ascii=False, indent=2)

    def import_checkpoint_from_file(self, file_path: str) -> str:
        """从 JSON 文件导入检查点"""
        with open(file_path, "r", encoding="utf-8") as f:
            checkpoint = json.load(f)

        phase = checkpoint.get("phase")
        if not phase:
            raise ValueError("Invalid checkpoint file: missing 'phase' field")

        self.phase_checkpoints[phase] = checkpoint
        return phase

    # ------------------------------------------------------------------
    # Serialization
    # ------------------------------------------------------------------

    def to_dict(self) -> Dict[str, Any]:
        return {
            "project_id": self.project_id,
            "timeline": self.timeline.to_dict(),
            "script": self.script,
            "storyboard": self.storyboard,
            "style_guide": self.style_guide,
            "rhythm": self.rhythm,
            "audio_segments": [a.to_dict() for a in self.audio_segments],
            "characters": [c.to_dict() for c in self.characters],
            "last_frame_index": self.last_frame_index,
            "confirmed_segments": list(self.confirmed_segments),
            "conversation_history": self.conversation_history,
            "generation_log": self.generation_log,
            "phase_checkpoints": self.phase_checkpoints,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


# ============================================================================
# Rhythm Helpers
# ============================================================================

def get_rhythm_buffer(rhythm: str) -> float:
    """根据节奏返回缓冲时长

    用于分镜计算公式：shot_duration = audio_duration + rhythm_buffer
    """
    buffers = {
        "fast": 0.5,
        "medium": 1.0,
        "slow": 2.0,
    }
    return buffers.get(rhythm, 1.0)