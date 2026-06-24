"""SceneGraph + SceneMapper 测试"""
from __future__ import annotations

import pytest

from app.production.scene_graph import Scene, SceneGraph, ViMaxSceneGraph
from app.production.scene_mapper import SceneMapper


# ============== Scene ==============

class TestScene:
    def test_scene_creation(self):
        s = Scene(position=0, duration=3.0, type="text_card", subtype="hook",
                  content={"text": "Hello"}, caption="开场")
        assert s.position == 0
        assert s.duration == 3.0
        assert s.type == "text_card"
        assert s.caption == "开场"

    def test_scene_defaults(self):
        s = Scene(position=5, duration=5.0, type="video", subtype="main")
        assert s.content == {}
        assert s.audio_cue is None
        assert s.caption is None

    def test_scene_to_dict(self):
        s = Scene(position=0, duration=3.0, type="text_card", subtype="hook",
                  content={"text": "Hi"})
        d = s.to_dict()
        assert d["position"] == 0
        assert d["duration"] == 3.0
        assert d["type"] == "text_card"
        assert d["content"]["text"] == "Hi"


# ============== SceneGraph ==============

class TestSceneGraph:
    def test_scene_graph_creation(self):
        sg = SceneGraph(topic_id="T001", topic_title="AI工具", script="测试脚本",
                        scene_count=3)
        assert sg.topic_id == "T001"
        assert sg.render_framework == "remotion"
        assert sg.confidence == 0.85
        assert sg.scenes == []

    def test_scene_graph_with_scenes(self):
        scenes = [
            Scene(position=0, duration=3.0, type="text_card", subtype="hook"),
            Scene(position=3, duration=5.0, type="image_stitch", subtype="main"),
            Scene(position=8, duration=2.0, type="motion_graphic", subtype="cta"),
        ]
        sg = SceneGraph(topic_id="T001", scene_count=3, scenes=scenes)
        assert len(sg.scenes) == 3
        assert sg.total_duration() == 10.0

    def test_scene_graph_total_duration_empty(self):
        sg = SceneGraph(topic_id="T001")
        assert sg.total_duration() == 0.0

    def test_scene_graph_to_dict(self):
        sg = SceneGraph(topic_id="T001", script="test", scene_count=1,
                        scenes=[Scene(position=0, duration=3.0, type="text_card", subtype="hook")])
        d = sg.to_dict()
        assert d["topic_id"] == "T001"
        assert d["render_framework"] == "remotion"
        assert len(d["scenes"]) == 1


# ============== ViMaxSceneGraph ==============

class TestViMaxSceneGraph:
    def test_vimax_creation(self):
        vg = ViMaxSceneGraph(
            topic_id="T001",
            scene_sequence=["hook_dynamic", "text_overlay_dynamic"],
            diffusion_prompts=["Hook scene", "Text overlay"],
            camera_params=[{"zoom": "close"}, {"zoom": "medium"}],
            style_guidance={"lighting": "dramatic"},
            render_settings={"resolution": "1080x1920", "duration": 30},
        )
        assert vg.render_framework == "vimax"
        assert len(vg.scene_sequence) == 2
        assert vg.total_duration() == 30

    def test_vimax_default_duration(self):
        vg = ViMaxSceneGraph(
            topic_id="T001",
            scene_sequence=["s1", "s2", "s3"],
        )
        # 无 render_settings.duration → scene_count * 5
        assert vg.total_duration() == 15.0

    def test_vimax_to_dict(self):
        vg = ViMaxSceneGraph(topic_id="T001", script="test")
        d = vg.to_dict()
        assert d["render_framework"] == "vimax"
        assert d["topic_id"] == "T001"


# ============== SceneMapper ==============

class TestSceneMapper:
    @pytest.fixture
    def remotion_graph(self):
        scenes = [
            Scene(position=0, duration=3.0, type="text_card", subtype="hook",
                  content={"text": "AI工具推荐", "animation": "zoom_in"}),
            Scene(position=3, duration=5.0, type="image_stitch", subtype="main",
                  content={"images": ["img1.jpg", "img2.jpg"], "animation": "slide"}),
            Scene(position=8, duration=2.0, type="motion_graphic", subtype="cta",
                  content={"animation": "bounce"}),
        ]
        return SceneGraph(
            topic_id="T001", topic_title="AI工具", script="AI工具推荐脚本",
            scene_count=3, scenes=scenes,
        )

    @pytest.fixture
    def vimax_graph(self):
        return ViMaxSceneGraph(
            topic_id="T001", script="AI工具推荐脚本",
            scene_sequence=["hook_dynamic", "text_overlay_dynamic", "image_composite_dynamic"],
            diffusion_prompts=["Hook scene", "Text overlay", "Image composite"],
            camera_params=[{"zoom": "close"}, {"zoom": "medium"}, {"zoom": "wide"}],
            style_guidance={"lighting": "dramatic", "color_tone": "cool"},
            render_settings={"resolution": "1080x1920", "duration": 30, "fps": 30},
        )

    def test_remotion_to_vimax(self, remotion_graph):
        result = SceneMapper.remotion_to_vimax(remotion_graph)
        assert isinstance(result, ViMaxSceneGraph)
        assert result.render_framework == "vimax"
        assert result.topic_id == "T001"
        assert len(result.scene_sequence) == 3
        assert len(result.diffusion_prompts) == 3
        assert len(result.camera_params) == 3
        # 第一个场景是 hook → hook_dynamic
        assert result.scene_sequence[0] == "hook_dynamic"
        # 第二个是 image_stitch → image_composite_dynamic
        assert result.scene_sequence[1] == "image_composite_dynamic"

    def test_remotion_to_vimax_preserves_script(self, remotion_graph):
        result = SceneMapper.remotion_to_vimax(remotion_graph)
        assert result.script == "AI工具推荐脚本"

    def test_remotion_to_vimax_render_settings(self, remotion_graph):
        result = SceneMapper.remotion_to_vimax(remotion_graph)
        assert result.render_settings["resolution"] == "1080x1920"
        assert result.render_settings["fps"] == 30
        assert result.render_settings["duration"] == 10.0  # 0+3, 3+5, 8+2 → max=10

    def test_remotion_to_vimax_style_guidance_from_content(self):
        scenes = [
            Scene(position=0, duration=3.0, type="text_card", subtype="hook",
                  content={"style_guidance": {"lighting": "neon", "color_tone": "cyberpunk"}}),
        ]
        sg = SceneGraph(topic_id="T001", scene_count=1, scenes=scenes)
        result = SceneMapper.remotion_to_vimax(sg)
        assert result.style_guidance["lighting"] == "neon"

    def test_remotion_to_vimax_default_style_guidance(self):
        sg = SceneGraph(topic_id="T001", scene_count=0, scenes=[])
        result = SceneMapper.remotion_to_vimax(sg)
        assert "lighting" in result.style_guidance  # 默认风格

    def test_vimax_to_remotion(self, vimax_graph):
        result = SceneMapper.vimax_to_remotion(vimax_graph)
        assert isinstance(result, SceneGraph)
        assert result.render_framework == "remotion"
        assert result.topic_id == "T001"
        assert len(result.scenes) == 3
        # 每个 ViMax 场景 → 5s Remotion Scene
        assert result.scenes[0].duration == 5.0
        assert result.scenes[1].position == 5
        assert result.scenes[2].position == 10

    def test_vimax_to_remotion_preserves_diffusion_prompt(self, vimax_graph):
        result = SceneMapper.vimax_to_remotion(vimax_graph)
        assert result.scenes[0].content["diffusion_prompt"] == "Hook scene"

    def test_vimax_to_remotion_camera_zoom(self, vimax_graph):
        result = SceneMapper.vimax_to_remotion(vimax_graph)
        assert result.scenes[0].content["camera_zoom"] == "close"
        assert result.scenes[1].content["camera_zoom"] == "medium"

    def test_vimax_to_remotion_unknown_type_maps_to_video(self):
        vg = ViMaxSceneGraph(
            topic_id="T001",
            scene_sequence=["unknown_type_dynamic"],
            diffusion_prompts=["Unknown"],
        )
        result = SceneMapper.vimax_to_remotion(vg)
        assert result.scenes[0].type == "video"  # 未知类型回退到 video

    def test_roundtrip_remotion_vimax_remotion(self, remotion_graph):
        """Remotion → ViMax → Remotion 往返转换"""
        vimax = SceneMapper.remotion_to_vimax(remotion_graph)
        back = SceneMapper.vimax_to_remotion(vimax)
        assert back.topic_id == remotion_graph.topic_id
        assert back.script == remotion_graph.script
        assert back.scene_count == len(remotion_graph.scenes)

    def test_generate_diffusion_prompt_text_card(self):
        scene = Scene(position=0, duration=3.0, type="text_card", subtype="hook",
                      content={"text": "AI工具推荐", "animation": "zoom_in"})
        prompt = SceneMapper.generate_diffusion_prompt(scene)
        assert "AI工具推荐" in prompt
        assert "zoom_in" in prompt

    def test_generate_diffusion_prompt_image_stitch(self):
        scene = Scene(position=0, duration=5.0, type="image_stitch", subtype="main",
                      content={"images": ["a.jpg", "b.jpg", "c.jpg"]})
        prompt = SceneMapper.generate_diffusion_prompt(scene)
        assert "3 images" in prompt

    def test_generate_diffusion_prompt_motion_graphic(self):
        scene = Scene(position=0, duration=2.0, type="motion_graphic", subtype="cta",
                      content={"animation": "bounce"})
        prompt = SceneMapper.generate_diffusion_prompt(scene)
        assert "Motion graphic" in prompt

    def test_generate_diffusion_prompt_video(self):
        scene = Scene(position=0, duration=5.0, type="video", subtype="main",
                      content={"text": "Demo video"})
        prompt = SceneMapper.generate_diffusion_prompt(scene, "Full script here")
        assert "Demo video" in prompt

    def test_generate_diffusion_prompt_fallback(self):
        scene = Scene(position=0, duration=3.0, type="unknown", subtype="custom",
                      content={"animation": "fade"})
        prompt = SceneMapper.generate_diffusion_prompt(scene)
        assert "custom" in prompt


# ============== Standard Timeline JSON (v6.1 互操作) ==============

class TestStandardTimelineJSON:
    """SceneGraph.to_standard_timeline_json() 测试 —— v6.1 互操作"""

    def test_standard_timeline_basic_structure(self):
        """测试标准时间轴 JSON 基本结构"""
        scenes = [
            Scene(position=0, duration=3.0, type="text_card", subtype="hook",
                  content={"text": "开场"}, caption="开场字幕"),
            Scene(position=3, duration=5.0, type="image_stitch", subtype="main",
                  content={"images": ["img1.jpg"], "asset_url": "http://example.com/img1.jpg"}),
        ]
        sg = SceneGraph(
            topic_id="T001", topic_title="AI工具", script="测试脚本",
            scene_count=2, scenes=scenes,
        )
        result = sg.to_standard_timeline_json()

        # 验证顶层结构
        assert result["version"] == "1.0"
        assert "metadata" in result
        assert "timeline" in result
        assert "tracks" in result["timeline"]

    def test_standard_timeline_metadata(self):
        """测试 metadata 字段"""
        scenes = [
            Scene(position=0, duration=3.0, type="text_card", subtype="hook"),
        ]
        sg = SceneGraph(topic_id="T002", topic_title="测试标题", scene_count=1, scenes=scenes)
        result = sg.to_standard_timeline_json()

        meta = result["metadata"]
        assert meta["topic_id"] == "T002"
        assert meta["topic_title"] == "测试标题"
        assert meta["total_duration"] == 3.0
        assert meta["export_from"] == "breaker"
        assert meta["scene_count"] == 1
        assert "export_at" in meta  # ISO 格式时间戳

    def test_standard_timeline_video_tracks(self):
        """测试视频轨生成"""
        scenes = [
            Scene(position=0, duration=3.0, type="text_card", subtype="hook",
                  content={"text": "第一幕"}),
            Scene(position=3, duration=5.0, type="image_stitch", subtype="main",
                  content={"asset_url": "http://example.com/img.jpg"}),
        ]
        sg = SceneGraph(topic_id="T003", scene_count=2, scenes=scenes)
        result = sg.to_standard_timeline_json()

        tracks = result["timeline"]["tracks"]
        video_tracks = [t for t in tracks if t["type"] == "video"]
        assert len(video_tracks) == 1

        clips = video_tracks[0]["clips"]
        assert len(clips) == 2
        assert clips[0]["start"] == 0.0
        assert clips[0]["end"] == 3.0
        assert clips[1]["start"] == 3.0
        assert clips[1]["end"] == 8.0
        assert clips[1]["asset_url"] == "http://example.com/img.jpg"

    def test_standard_timeline_caption_tracks(self):
        """测试字幕轨生成"""
        scenes = [
            Scene(position=0, duration=3.0, type="text_card", subtype="hook", caption="字幕1"),
            Scene(position=3, duration=5.0, type="image_stitch", subtype="main"),  # 无字幕
            Scene(position=8, duration=2.0, type="text_card", subtype="cta", caption="字幕2"),
        ]
        sg = SceneGraph(topic_id="T004", scene_count=3, scenes=scenes)
        result = sg.to_standard_timeline_json()

        tracks = result["timeline"]["tracks"]
        caption_tracks = [t for t in tracks if t["type"] == "caption"]
        assert len(caption_tracks) == 1

        clips = caption_tracks[0]["clips"]
        assert len(clips) == 2  # 只有两条有字幕
        assert clips[0]["text"] == "字幕1"
        assert clips[1]["text"] == "字幕2"

    def test_standard_timeline_audio_tracks(self):
        """测试音频轨生成"""
        scenes = [
            Scene(position=0, duration=3.0, type="text_card", subtype="hook",
                  audio_cue={"type": "bgm", "url": "http://example.com/bgm.mp3"}),
        ]
        sg = SceneGraph(topic_id="T005", scene_count=1, scenes=scenes)
        result = sg.to_standard_timeline_json()

        tracks = result["timeline"]["tracks"]
        audio_tracks = [t for t in tracks if t["type"] == "audio"]
        assert len(audio_tracks) == 1

        clips = audio_tracks[0]["clips"]
        assert len(clips) == 1
        assert clips[0]["cue"]["type"] == "bgm"

    def test_standard_timeline_empty_scenes(self):
        """测试空场景情况"""
        sg = SceneGraph(topic_id="T006", scene_count=0, scenes=[])
        result = sg.to_standard_timeline_json()

        assert result["metadata"]["total_duration"] == 0.0
        assert result["timeline"]["tracks"] == []

    def test_standard_timeline_transitions_field(self):
        """测试 transitions 字段存在"""
        scenes = [Scene(position=0, duration=3.0, type="text_card", subtype="hook")]
        sg = SceneGraph(topic_id="T007", scene_count=1, scenes=scenes)
        result = sg.to_standard_timeline_json()

        assert "transitions" in result["timeline"]
        assert isinstance(result["timeline"]["transitions"], list)
