"""StoryboardMath 测试"""

import pytest
from app.production.storyboard_math import (
    StoryboardMath,
    StoryboardTimeline,
    ShotDuration,
    Rhythm,
)


# 模拟 AudioSegment（与 video_project.py 的 AudioSegment 兼容）
class MockAudioSegment:
    def __init__(self, scene_id, duration_sec, text, start_sec=0, end_sec=0):
        self.scene_id = scene_id
        self.duration_sec = duration_sec
        self.text = text
        self.start_sec = start_sec
        self.end_sec = end_sec


class TestShotDuration:
    def test_basic(self):
        s = ShotDuration(
            scene_id="s1",
            audio_duration_sec=3.0,
            rhythm_buffer_sec=1.0,
            total_duration_sec=4.0,
            dialogue_text="Hello",
        )
        assert s.scene_id == "s1"
        assert s.total_duration_sec == 4.0


class TestStoryboardTimeline:
    def test_empty(self):
        t = StoryboardTimeline()
        assert t.shot_count == 0
        assert t.total_duration_sec == 0.0


class TestCalculateShotDurations:
    def test_basic_medium_rhythm(self):
        segs = [
            MockAudioSegment("s1", 3.0, "开场白"),
            MockAudioSegment("s2", 5.0, "核心内容"),
            MockAudioSegment("s3", 2.0, "结语"),
        ]
        timeline = StoryboardMath.calculate_shot_durations_from_audio(
            segs, Rhythm.MEDIUM
        )
        assert timeline.shot_count == 3
        # s1: 3.0 + 1.0 = 4.0, clamped min 2.0 → 4.0
        assert timeline.shots[0].total_duration_sec == 4.0
        # s2: 5.0 + 1.0 = 6.0
        assert timeline.shots[1].total_duration_sec == 6.0
        # s3: 2.0 + 1.0 = 3.0, clamped min 2.0 → 3.0
        assert timeline.shots[2].total_duration_sec == 3.0
        assert timeline.total_duration_sec == 13.0

    def test_fast_rhythm(self):
        segs = [
            MockAudioSegment("s1", 1.0, "快节奏短句"),
        ]
        timeline = StoryboardMath.calculate_shot_durations_from_audio(
            segs, Rhythm.FAST
        )
        # 1.0 + 0.5 = 1.5, min 1.5 → 1.5
        assert timeline.shots[0].total_duration_sec == 1.5
        assert timeline.shots[0].rhythm_buffer_sec == 0.5

    def test_slow_rhythm(self):
        segs = [
            MockAudioSegment("s1", 3.0, "慢节奏句子"),
        ]
        timeline = StoryboardMath.calculate_shot_durations_from_audio(
            segs, Rhythm.SLOW
        )
        # 3.0 + 2.0 = 5.0, min 3.0 → 5.0
        assert timeline.shots[0].total_duration_sec == 5.0
        assert timeline.shots[0].rhythm_buffer_sec == 2.0

    def test_minimum_duration_clamped(self):
        """短句被最小时长约束拉升"""
        segs = [
            MockAudioSegment("s1", 0.3, "嗯"),  # too short
        ]
        timeline = StoryboardMath.calculate_shot_durations_from_audio(
            segs, Rhythm.MEDIUM
        )
        # 0.3 + 1.0 = 1.3, clamped to min 2.0
        assert timeline.shots[0].total_duration_sec == 2.0

    def test_maximum_duration_clamped(self):
        """长句被最大时长约束截断"""
        segs = [
            MockAudioSegment("s1", 25.0, "超长独白..."),
        ]
        timeline = StoryboardMath.calculate_shot_durations_from_audio(
            segs, Rhythm.MEDIUM
        )
        # 25.0 + 1.0 = 26.0, clamped to max 15.0
        assert timeline.shots[0].total_duration_sec == 15.0

    def test_dict_input(self):
        """支持 dict 格式的 AudioSegment"""
        segs = [
            {"scene_id": "s1", "duration_sec": 2.0, "text": "测试"},
        ]
        timeline = StoryboardMath.calculate_shot_durations_from_audio(
            segs, Rhythm.MEDIUM
        )
        assert timeline.shot_count == 1
        assert timeline.shots[0].total_duration_sec == 3.0

    def test_empty_audio(self):
        timeline = StoryboardMath.calculate_shot_durations_from_audio(
            [], Rhythm.MEDIUM
        )
        assert timeline.shot_count == 0
        assert timeline.total_duration_sec == 0.0

    def test_rhythm_buffer_values(self):
        assert StoryboardMath.RHYTHM_BUFFER[Rhythm.FAST] == 0.5
        assert StoryboardMath.RHYTHM_BUFFER[Rhythm.MEDIUM] == 1.0
        assert StoryboardMath.RHYTHM_BUFFER[Rhythm.SLOW] == 2.0

    def test_audio_position_tracking(self):
        segs = [
            MockAudioSegment("s1", 2.0, "句一", 0.0, 2.0),
            MockAudioSegment("s2", 3.0, "句二", 2.0, 5.0),
        ]
        timeline = StoryboardMath.calculate_shot_durations_from_audio(
            segs, Rhythm.MEDIUM
        )
        assert timeline.shots[0].audio_start_sec == 0.0
        assert timeline.shots[0].audio_end_sec == 2.0
        assert timeline.shots[1].audio_start_sec == 2.0
        assert timeline.shots[1].audio_end_sec == 5.0


class TestCalculateRhythmBuffer:
    def test_reverse_calculate(self):
        """已知目标总时长 → 反推 rhythm buffer"""
        # total_audio = 10s, shot_count = 5, target_total = 17.5s
        # buffer = (17.5 - 10) / 5 = 1.5
        buffer = StoryboardMath.calculate_rhythm_buffer(
            total_audio_duration=10.0,
            target_total_duration=17.5,
            shot_count=5,
        )
        assert buffer == 1.5

    def test_zero_shots(self):
        buffer = StoryboardMath.calculate_rhythm_buffer(10.0, 10.0, 0)
        assert buffer == 0.0


class TestEstimateShotCount:
    def test_default_5s_per_shot(self):
        # 30s audio / 5s per shot ≈ 6 shots
        count = StoryboardMath.estimate_shot_count(30.0)
        assert count == 6

    def test_custom_average(self):
        count = StoryboardMath.estimate_shot_count(30.0, average_shot_duration=10.0)
        assert count == 3

    def test_at_least_one(self):
        count = StoryboardMath.estimate_shot_count(0.5)
        assert count == 1


class TestAdjustRhythm:
    def test_speed_up(self):
        segs = [
            MockAudioSegment("s1", 3.0, "句子"),
        ]
        tl = StoryboardMath.calculate_shot_durations_from_audio(segs, Rhythm.SLOW)
        # slow: 3.0 + 2.0 = 5.0
        assert tl.shots[0].total_duration_sec == 5.0

        fast_tl = StoryboardMath.adjust_rhythm(tl, Rhythm.FAST)
        # fast: 3.0 + 0.5 = 3.5
        assert fast_tl.shots[0].total_duration_sec == 3.5
        assert fast_tl.rhythm == Rhythm.FAST

    def test_slow_down(self):
        segs = [
            MockAudioSegment("s1", 3.0, "句子"),
        ]
        tl = StoryboardMath.calculate_shot_durations_from_audio(segs, Rhythm.FAST)
        assert tl.shots[0].total_duration_sec == 3.5

        slow_tl = StoryboardMath.adjust_rhythm(tl, Rhythm.SLOW)
        assert slow_tl.shots[0].total_duration_sec == 5.0

    def test_adjust_preserves_audio_data(self):
        segs = [
            MockAudioSegment("s1", 3.0, "不变", 0.0, 3.0),
        ]
        tl = StoryboardMath.calculate_shot_durations_from_audio(segs, Rhythm.MEDIUM)
        adjusted = StoryboardMath.adjust_rhythm(tl, Rhythm.FAST)
        assert adjusted.shots[0].dialogue_text == "不变"
        assert adjusted.shots[0].audio_duration_sec == 3.0
        assert adjusted.shots[0].audio_start_sec == 0.0