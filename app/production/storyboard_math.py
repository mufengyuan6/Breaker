"""StoryboardMath — 分镜时长公式化（v5 Audio-Driven）

来自 Medeo 融合方案（Design v5 §2.2a.8）：
- 分镜时长 = TTS 对白时长 + 节奏缓冲
- 节奏缓冲：fast=0.5s / medium=1.0s / slow=2.0s
- 先 TTS → 音频锚定 → 精确分配画面时长

用途：ProduceAgent Phase 2-3，从 AudioSegment 产出分镜时长。
"""

from typing import List, Dict, Literal, Optional
from dataclasses import dataclass, field
from enum import Enum


class Rhythm(Enum):
    FAST = "fast"
    MEDIUM = "medium"
    SLOW = "slow"


@dataclass
class ShotDuration:
    """单个分镜时长"""
    scene_id: str
    audio_duration_sec: float           # TTS 对白原始时长
    rhythm_buffer_sec: float            # 节奏缓冲
    total_duration_sec: float           # 最终分镜时长 = audio + buffer
    dialogue_text: str                  # 对白文本
    audio_start_sec: float = 0.0        # 音频内起始时间
    audio_end_sec: float = 0.0          # 音频内结束时间


@dataclass
class StoryboardTimeline:
    """分镜时间线"""
    shots: List[ShotDuration] = field(default_factory=list)
    rhythm: Rhythm = Rhythm.MEDIUM
    total_duration_sec: float = 0.0     # 全片总时长
    shot_count: int = 0


class StoryboardMath:
    """分镜时长公式引擎

    核心公式:
        shot_duration = audio_duration + rhythm_buffer
        rhythm_buffer = {"fast": 0.5, "medium": 1.0, "slow": 2.0}

    额外规则:
        - 最小分镜时长 >= 1.5s（快节奏）或 2.0s（中/慢节奏）
        - 最大分镜时长 <= 15.0s
        - 多句对白可合并为同一分镜（如果停顿 < 0.3s）
    """

    RHYTHM_BUFFER = {
        Rhythm.FAST: 0.5,
        Rhythm.MEDIUM: 1.0,
        Rhythm.SLOW: 2.0,
    }

    MIN_SHOT_DURATION = {
        Rhythm.FAST: 1.5,
        Rhythm.MEDIUM: 2.0,
        Rhythm.SLOW: 3.0,
    }

    MAX_SHOT_DURATION = 15.0
    MERGE_PAUSE_THRESHOLD = 0.3  # 停顿 < 0.3s 合并
    
    @classmethod
    def calculate_shot_durations_from_audio(
        cls,
        audio_segments: list,
        rhythm: Rhythm = Rhythm.MEDIUM,
    ) -> StoryboardTimeline:
        """从音频段计算分镜时长

        Args:
            audio_segments: AudioSegment 列表，每个含 scene_id/duration_sec/text/start_sec/end_sec
            rhythm: 节奏模式

        Returns:
            StoryboardTimeline 含所有分镜时长
        """
        buffer = cls.RHYTHM_BUFFER[rhythm]
        shots = []
        accumulated = 0.0

        for seg in audio_segments:
            duration = seg.duration_sec if hasattr(seg, 'duration_sec') else seg.get('duration_sec', 0)
            scene_id = seg.scene_id if hasattr(seg, 'scene_id') else seg.get('scene_id', '')
            text = seg.text if hasattr(seg, 'text') else seg.get('text', '')

            raw_duration = duration + buffer

            # 应用最小/最大约束
            final_duration = cls._clamp_duration(
                raw_duration, rhythm
            )

            shot = ShotDuration(
                scene_id=scene_id,
                audio_duration_sec=duration,
                rhythm_buffer_sec=buffer,
                total_duration_sec=final_duration,
                dialogue_text=text,
                audio_start_sec=seg.start_sec if hasattr(seg, 'start_sec') else seg.get('start_sec', accumulated),
                audio_end_sec=seg.end_sec if hasattr(seg, 'end_sec') else seg.get('end_sec', accumulated + duration),
            )
            shots.append(shot)
            accumulated += duration

        total = sum(s.total_duration_sec for s in shots)
        return StoryboardTimeline(
            shots=shots,
            rhythm=rhythm,
            total_duration_sec=total,
            shot_count=len(shots),
        )

    @classmethod
    def _clamp_duration(cls, raw: float, rhythm: Rhythm) -> float:
        """约束分镜时长在合理范围内"""
        min_dur = cls.MIN_SHOT_DURATION[rhythm]
        return max(min_dur, min(raw, cls.MAX_SHOT_DURATION))

    @classmethod
    def calculate_rhythm_buffer(
        cls,
        total_audio_duration: float,
        target_total_duration: float,
        shot_count: int,
    ) -> float:
        """反算节奏缓冲（给定目标总时长 → 反推 buffer）

        用于 Director Agent "把整体节奏调快" → 自动调整 buffer
        """
        if shot_count <= 0:
            return 0.0
        # target_total = total_audio + shot_count * buffer
        # → buffer = (target_total - total_audio) / shot_count
        return (target_total_duration - total_audio_duration) / shot_count

    @classmethod
    def estimate_shot_count(
        cls,
        total_audio_duration: float,
        average_shot_duration: float = 5.0,
    ) -> int:
        """估算分镜数"""
        if average_shot_duration <= 0:
            return 1
        return max(1, round(total_audio_duration / average_shot_duration))

    @classmethod
    def adjust_rhythm(
        cls,
        timeline: StoryboardTimeline,
        target_rhythm: Rhythm,
    ) -> StoryboardTimeline:
        """调整整体节奏（重新计算 buffer）"""
        new_buffer = cls.RHYTHM_BUFFER[target_rhythm]
        shots = []
        for s in timeline.shots:
            raw = s.audio_duration_sec + new_buffer
            final = cls._clamp_duration(raw, target_rhythm)
            shots.append(ShotDuration(
                scene_id=s.scene_id,
                audio_duration_sec=s.audio_duration_sec,
                rhythm_buffer_sec=new_buffer,
                total_duration_sec=final,
                dialogue_text=s.dialogue_text,
                audio_start_sec=s.audio_start_sec,
                audio_end_sec=s.audio_end_sec,
            ))
        total = sum(s.total_duration_sec for s in shots)
        return StoryboardTimeline(
            shots=shots,
            rhythm=target_rhythm,
            total_duration_sec=total,
            shot_count=len(shots),
        )