"""VideoProject 数据模型测试 — T-03"""

import pytest

from app.production.video_project import (
    AudioSegment,
    Clip,
    Timeline,
    Track,
    TrackType,
    VideoProject,
    get_rhythm_buffer,
)


# ============================================================================
# Test AudioSegment
# ============================================================================

class TestAudioSegment:

    def test_basic_fields(self):
        seg = AudioSegment(
            scene_id="s1",
            text="大家好",
            duration_sec=3.0,
            start_sec=0.0,
            end_sec=3.0,
        )
        assert seg.scene_id == "s1"
        assert seg.text == "大家好"
        assert seg.duration_sec == 3.0

    def test_with_audio_url(self):
        seg = AudioSegment(
            scene_id="s1",
            text="你好",
            duration_sec=2.0,
            start_sec=0.0,
            end_sec=2.0,
            audio_url="https://example.com/audio.mp3",
        )
        assert seg.audio_url == "https://example.com/audio.mp3"

    def test_to_dict(self):
        seg = AudioSegment(
            scene_id="s1",
            text="你好",
            duration_sec=2.5,
            start_sec=5.0,
            end_sec=7.5,
            voice_id="v1",
        )
        d = seg.to_dict()
        assert d["scene_id"] == "s1"
        assert d["duration_sec"] == 2.5
        assert d["voice_id"] == "v1"


# ============================================================================
# Test Clip
# ============================================================================

class TestClip:

    def test_basic_fields(self):
        clip = Clip(
            scene_id="s1",
            visual_url="https://example.com/img.png",
            duration_sec=5.0,
            start_sec=0.0,
            end_sec=5.0,
        )
        assert clip.scene_id == "s1"
        assert clip.duration_sec == 5.0
        assert clip.confirmed is False

    def test_confirmed_flag(self):
        clip = Clip(scene_id="s1", confirmed=True)
        assert clip.confirmed is True

    def test_to_dict(self):
        clip = Clip(scene_id="s2", visual_url="https://example.com/img2.png")
        d = clip.to_dict()
        assert d["scene_id"] == "s2"
        assert d["confirmed"] is False


# ============================================================================
# Test Track
# ============================================================================

class TestTrack:

    def test_empty_track(self):
        track = Track(track_type=TrackType.VIDEO)
        assert track.total_duration() == 0.0

    def test_track_with_clips(self):
        track = Track(
            track_type=TrackType.VIDEO,
            clips=[
                Clip(scene_id="s1", start_sec=0.0, end_sec=3.0, duration_sec=3.0),
                Clip(scene_id="s2", start_sec=3.0, end_sec=8.0, duration_sec=5.0),
            ]
        )
        assert track.total_duration() == 8.0
        assert track.get_clip_by_scene("s1") is not None
        assert track.get_clip_by_scene("nonexistent") is None

    def test_replace_clip(self):
        track = Track(
            track_type=TrackType.VIDEO,
            clips=[
                Clip(scene_id="s1", start_sec=0.0, end_sec=3.0),
            ]
        )
        new_clip = Clip(scene_id="s1", start_sec=0.0, end_sec=4.0, duration_sec=4.0)
        assert track.replace_clip("s1", new_clip) is True
        assert track.clips[0].end_sec == 4.0
        assert track.clips[0].duration_sec == 4.0

    def test_replace_nonexistent(self):
        track = Track(track_type=TrackType.VIDEO)
        assert track.replace_clip("ghost", Clip(scene_id="ghost")) is False

    def test_insert_clip(self):
        track = Track(
            track_type=TrackType.VIDEO,
            clips=[
                Clip(scene_id="s1", start_sec=0.0, end_sec=3.0, duration_sec=3.0),
                Clip(scene_id="s2", start_sec=3.0, end_sec=8.0, duration_sec=5.0),
            ]
        )
        new_clip = Clip(scene_id="s1.5", duration_sec=2.0)
        track.insert_clip(at_sec=3.0, new_clip=new_clip)
        # The insertion should shift s2 forward
        s2 = track.get_clip_by_scene("s2")
        assert s2.start_sec == 5.0  # shifted by 2.0
        assert s2.end_sec == 10.0
        # Total duration increased
        assert track.total_duration() == 10.0

    def test_delete_clip(self):
        track = Track(
            track_type=TrackType.VIDEO,
            clips=[
                Clip(scene_id="s1", start_sec=0.0, end_sec=3.0, duration_sec=3.0),
                Clip(scene_id="s2", start_sec=3.0, end_sec=8.0, duration_sec=5.0),
            ]
        )
        removed = track.delete_clip("s1")
        assert removed is not None
        assert removed.scene_id == "s1"
        # s2 should be compacted back
        assert len(track.clips) == 1
        assert track.clips[0].start_sec == 0.0
        assert track.clips[0].end_sec == 5.0

    def test_delete_nonexistent(self):
        track = Track(track_type=TrackType.VIDEO)
        assert track.delete_clip("ghost") is None

    def test_track_to_dict(self):
        track = Track(
            track_type=TrackType.VIDEO,
            clips=[Clip(scene_id="s1")],
        )
        d = track.to_dict()
        assert d["track_type"] == "video"
        assert len(d["clips"]) == 1

    def test_audio_track(self):
        track = Track(
            track_type=TrackType.AUDIO,
            audio_segments=[
                AudioSegment("s1", "hello", 2.0, 0.0, 2.0),
                AudioSegment("s2", "world", 3.0, 2.0, 5.0),
            ]
        )
        assert track.total_duration() == 5.0
        d = track.to_dict()
        assert len(d["audio_segments"]) == 2


# ============================================================================
# Test Timeline
# ============================================================================

class TestTimeline:

    def test_empty_timeline(self):
        tl = Timeline()
        assert tl.video_track is None
        assert tl.audio_track is None
        assert tl.total_duration() == 0.0

    def test_add_tracks(self):
        tl = Timeline(duration_sec=60.0)
        tl.add_track(Track(track_type=TrackType.VIDEO))
        tl.add_track(Track(track_type=TrackType.AUDIO))
        assert tl.video_track is not None
        assert tl.audio_track is not None

    def test_add_duplicate_track_raises(self):
        tl = Timeline()
        tl.add_track(Track(track_type=TrackType.VIDEO))
        with pytest.raises(ValueError, match="already exists"):
            tl.add_track(Track(track_type=TrackType.VIDEO))

    def test_replace_clip_through_timeline(self):
        tl = Timeline()
        vt = Track(track_type=TrackType.VIDEO, clips=[
            Clip(scene_id="s1", start_sec=0.0, end_sec=3.0),
        ])
        tl.add_track(vt)
        new_clip = Clip(scene_id="s1", start_sec=0.0, end_sec=5.0)
        assert tl.replace_clip("s1", new_clip)

    def test_insert_clip_through_timeline(self):
        tl = Timeline()
        tl.add_track(Track(track_type=TrackType.VIDEO))
        tl.insert_clip(at_sec=0.0, new_clip=Clip(scene_id="s1", duration_sec=3.0))
        assert len(tl.video_track.clips) == 1

    def test_insert_clip_auto_creates_video_track(self):
        tl = Timeline()
        tl.insert_clip(at_sec=0.0, new_clip=Clip(scene_id="s1"))
        assert tl.video_track is not None

    def test_delete_clip_through_timeline(self):
        tl = Timeline()
        vt = Track(track_type=TrackType.VIDEO, clips=[
            Clip(scene_id="s1", start_sec=0.0, end_sec=3.0, duration_sec=3.0),
        ])
        tl.add_track(vt)
        removed = tl.delete_clip("s1")
        assert removed is not None
        assert len(tl.video_track.clips) == 0

    def test_timeline_to_dict(self):
        tl = Timeline(duration_sec=30.0)
        tl.add_track(Track(track_type=TrackType.VIDEO))
        d = tl.to_dict()
        assert d["duration_sec"] == 30.0
        assert len(d["tracks"]) == 1


# ============================================================================
# Test VideoProject
# ============================================================================

class TestVideoProject:

    def test_creation(self):
        p = VideoProject(project_id="p1")
        assert p.project_id == "p1"
        assert p.rhythm == "medium"
        assert len(p.audio_segments) == 0
        assert len(p.confirmed_segments) == 0

    def test_confirm_unconfirm(self):
        p = VideoProject(project_id="p1")
        p.confirm_segment("s1")
        assert p.is_confirmed("s1") is True
        p.unconfirm_segment("s1")
        assert p.is_confirmed("s1") is False

    def test_get_unconfirmed(self):
        p = VideoProject(
            project_id="p1",
            storyboard={"scenes": [
                {"id": "s1", "name": "开场"},
                {"id": "s2", "name": "正文"},
            ]}
        )
        p.confirm_segment("s1")
        unconfirmed = p.get_unconfirmed_segments()
        assert unconfirmed == {"s2"}

    def test_audio_segments(self):
        p = VideoProject(project_id="p1")
        p.add_audio_segment(AudioSegment("s1", "hello", 2.0, 0.0, 2.0))
        p.add_audio_segment(AudioSegment("s2", "world", 3.0, 2.0, 5.0))
        assert p.get_audio_duration() == 5.0
        found = p.find_audio_at_time(1.0)
        assert found is not None
        assert found.scene_id == "s1"
        assert p.find_audio_at_time(6.0) is None

    def test_conversation_history(self):
        p = VideoProject(project_id="p1")
        p.add_conversation("user", "把30秒换成海浪")
        p.add_conversation("ai", "好的，我来替换")
        assert len(p.conversation_history) == 2
        assert p.conversation_history[0]["role"] == "user"

    def test_generation_log(self):
        p = VideoProject(project_id="p1")
        p.log_generation("script_generation", {"script": "..."})
        assert len(p.generation_log) == 1
        assert p.generation_log[0]["step"] == "script_generation"

    def test_to_dict(self):
        p = VideoProject(
            project_id="p1",
            script={"title": "测试视频"},
            rhythm="fast",
        )
        d = p.to_dict()
        assert d["project_id"] == "p1"
        assert d["script"]["title"] == "测试视频"
        assert d["rhythm"] == "fast"
        assert "phase_checkpoints" in d  # v6.1 Phase Retake


# ============================================================================
# Test Phase Checkpoint (v6.1 Retake)
# ============================================================================

class TestPhaseCheckpoint:
    """VideoProject Phase 级 Retake 测试 —— v6.1 互操作"""

    def test_save_phase_checkpoint(self):
        p = VideoProject(project_id="p1")
        p.save_phase_checkpoint("phase_1_script", {"script": "测试脚本"})

        assert p.has_phase_checkpoint("phase_1_script")
        checkpoint = p.get_phase_checkpoint("phase_1_script")
        assert checkpoint["phase"] == "phase_1_script"
        assert checkpoint["phase_name"] == "脚本生成"
        assert checkpoint["data"]["script"] == "测试脚本"
        assert "timestamp" in checkpoint

    def test_unknown_phase_raises_error(self):
        p = VideoProject(project_id="p1")
        with pytest.raises(ValueError, match="Unknown phase"):
            p.save_phase_checkpoint("invalid_phase", {})

    def test_retake_from_phase(self):
        p = VideoProject(project_id="p1")
        # 保存多个 Phase
        p.save_phase_checkpoint("phase_1_script", {"script": "原始脚本"})
        p.save_phase_checkpoint("phase_2_tts", {"audio": "audio.mp3"})
        p.save_phase_checkpoint("phase_3_storyboard", {"shots": []})

        # 从 phase_2_tts 重做
        retake = p.retake_from_phase("phase_2_tts", modifications={"voice": "new_voice"})

        assert retake["retake_from"] == "phase_2_tts"
        assert retake["original_data"]["audio"] == "audio.mp3"
        assert retake["modifications"]["voice"] == "new_voice"
        assert "phase_3_storyboard" in retake["invalidated_phases"]

        # 验证 phase_3_storyboard 被标记为失效
        sb_checkpoint = p.get_phase_checkpoint("phase_3_storyboard")
        assert sb_checkpoint["invalidated"] is True

    def test_get_phase_status(self):
        p = VideoProject(project_id="p1")
        p.save_phase_checkpoint("phase_1_script", {"script": "测试"})

        status = p.get_phase_status()
        assert status["phase_1_script"]["completed"] is True
        assert status["phase_1_script"]["name"] == "脚本生成"
        assert status["phase_2_tts"]["completed"] is False

    def test_to_dict_includes_phase_checkpoints(self):
        p = VideoProject(project_id="p1")
        p.save_phase_checkpoint("phase_1_script", {"script": "测试"})

        d = p.to_dict()
        assert "phase_checkpoints" in d
        assert "phase_1_script" in d["phase_checkpoints"]


# ============================================================================
# Test Rhythm Buffer
# ============================================================================

class TestRhythmBuffer:

    def test_fast(self):
        assert get_rhythm_buffer("fast") == 0.5

    def test_medium(self):
        assert get_rhythm_buffer("medium") == 1.0

    def test_slow(self):
        assert get_rhythm_buffer("slow") == 2.0

    def test_unknown_falls_to_medium(self):
        assert get_rhythm_buffer("insane") == 1.0