"""VideoProject v6 角色六视图测试

测试覆盖：
- ImageRef 创建与序列化
- Character 六视图 (has_view/get_view)
- Character 首尾针 (set_last_frame)
- VideoProject.characters 集成
"""

import pytest
from app.production.video_project import (
    ImageRef, Character, VideoProject,
    Track, TrackType, Timeline, Clip, AudioSegment,
)


class TestImageRef:
    def test_creation_defaults(self):
        ref = ImageRef(url="http://example.com/img.png")
        assert ref.url == "http://example.com/img.png"
        assert ref.width == 1920
        assert ref.height == 1080

    def test_creation_custom(self):
        ref = ImageRef(url="a.jpg", width=512, height=512, format="jpg")
        assert ref.width == 512
        assert ref.format == "jpg"

    def test_to_dict(self):
        ref = ImageRef(url="v.png")
        d = ref.to_dict()
        assert d["url"] == "v.png"
        assert d["width"] == 1920


class TestCharacter:
    def test_creation_minimal(self):
        c = Character(character_id="c1", name="主角")
        assert c.character_id == "c1"
        assert c.name == "主角"
        assert c.key_features == []
        assert c.reference_views == {}

    def test_creation_full(self):
        c = Character(
            character_id="c2",
            name="仙人",
            description="灰发眯眼",
            key_features=["灰发", "眯眼", "道袍"],
            consistent_prompt="a grey-haired immortal with narrowed eyes",
        )
        assert "眯眼" in c.key_features
        assert "grey-haired" in c.consistent_prompt

    def test_has_and_get_view(self):
        ref = ImageRef(url="front.png")
        c = Character(character_id="c1", name="A",
                      reference_views={"front": ref})
        assert c.has_view("front") is True
        assert c.has_view("back") is False
        assert c.get_view("front") is ref
        assert c.get_view("back") is None

    def test_set_last_frame(self):
        c = Character(character_id="c1", name="A")
        assert c.last_frame_url is None
        assert c.last_frame_index == 0
        c.set_last_frame("tail_42.png", 42)
        assert c.last_frame_url == "tail_42.png"
        assert c.last_frame_index == 42

    def test_six_views(self):
        views = {
            "front": ImageRef(url="f.png"),
            "back": ImageRef(url="b.png"),
            "left": ImageRef(url="l.png"),
            "right": ImageRef(url="r.png"),
            "left_oblique": ImageRef(url="lo.png"),
            "right_oblique": ImageRef(url="ro.png"),
        }
        c = Character(character_id="c3", name="B",
                      reference_views=views)
        for v in views:
            assert c.has_view(v)
        assert not c.has_view("top")

    def test_to_dict(self):
        c = Character(character_id="c1", name="A",
                      description="test", key_features=["x"])
        c.reference_views["front"] = ImageRef(url="f.png")
        d = c.to_dict()
        assert d["character_id"] == "c1"
        assert d["name"] == "A"
        assert "front" in d["reference_views"]


class TestVideoProjectCharacterIntegration:
    def test_project_empty_characters(self):
        p = VideoProject(project_id="p1")
        assert p.characters == []
        assert p.last_frame_index == 0

    def test_project_with_characters(self):
        c = Character(character_id="c1", name="A")
        p = VideoProject(project_id="p2", characters=[c])
        assert len(p.characters) == 1
        assert p.characters[0].name == "A"

    def test_project_to_dict_includes_characters(self):
        c = Character(character_id="c1", name="A")
        p = VideoProject(project_id="p3", characters=[c],
                         last_frame_index=5)
        d = p.to_dict()
        assert len(d["characters"]) == 1
        assert d["characters"][0]["name"] == "A"
        assert d["last_frame_index"] == 5

    def test_character_last_frame_tracking(self):
        """首尾针帧衔接 — 完整链路"""
        c = Character(character_id="c1", name="A")
        p = VideoProject(project_id="p4", characters=[c],
                         last_frame_index=0)

        # 第一镜头生成完成 → 记录尾帧
        p.characters[0].set_last_frame("shot1_tail.png", 120)
        p.last_frame_index = 120

        assert p.characters[0].last_frame_index == 120
        assert p.last_frame_index == 120

        # 第二镜头 → 使用上一尾帧作为起始帧 conditioning
        prev_frame = p.characters[0].last_frame_url
        assert prev_frame == "shot1_tail.png"