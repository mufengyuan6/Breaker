"""DirectorAgent 单元测试 — 对话式视频编辑"""

import pytest
from app.agents.produce.director_agent import (
    DirectorAgent, EditType, EditTarget, EditResult,
)
from app.production.video_project import (
    VideoProject, Timeline, Track, TrackType, Clip, AudioSegment,
)


# ============== Fixtures ==============

@pytest.fixture
def project():
    """带 3 个 clip 的 VideoProject"""
    p = VideoProject(project_id="p1")
    track = Track(track_type=TrackType.VIDEO)
    track.clips = [
        Clip(scene_id="s1", start_sec=0.0, end_sec=10.0),
        Clip(scene_id="s2", start_sec=10.0, end_sec=25.0),
        Clip(scene_id="s3", start_sec=25.0, end_sec=40.0),
    ]
    p.timeline.tracks = [track]
    return p


@pytest.fixture
def director(project):
    return DirectorAgent(project=project)


# ============== EditType / EditTarget / EditResult ==============

class TestEditModels:
    def test_edit_type_values(self):
        assert EditType.REPLACE.value == "replace"
        assert EditType.INSERT.value == "insert"
        assert EditType.DELETE.value == "delete"
        assert EditType.ADJUST.value == "adjust"

    def test_edit_target_to_dict(self):
        target = EditTarget(
            edit_type=EditType.REPLACE,
            scene_id="s1",
            start_sec=0.0,
            end_sec=10.0,
            description="替换开头",
            parameters={"new_content": "海浪画面"},
        )
        d = target.to_dict()
        assert d["edit_type"] == "replace"
        assert d["scene_id"] == "s1"
        assert d["parameters"]["new_content"] == "海浪画面"

    def test_edit_result_to_dict(self):
        result = EditResult(status="replaced", scene_id="s1", message="OK")
        d = result.to_dict()
        assert d["status"] == "replaced"
        assert d["scene_id"] == "s1"


# ============== Instruction Parsing ==============

class TestInstructionParsing:
    def test_parse_replace(self, director):
        parsed = director._rule_based_parse("把第30-40秒换成海浪画面")
        assert parsed["edit_type"] == "replace"
        assert "30" in parsed["time_reference"]
        assert "海浪画面" in parsed["new_content"]

    def test_parse_insert(self, director):
        parsed = director._rule_based_parse("在开头加3秒品牌Logo")
        assert parsed["edit_type"] == "insert"

    def test_parse_delete(self, director):
        parsed = director._rule_based_parse("删掉第2个场景")
        assert parsed["edit_type"] == "delete"

    def test_parse_adjust(self, director):
        parsed = director._rule_based_parse("把这段节奏加快")
        assert parsed["edit_type"] == "adjust"

    def test_parse_default_replace(self, director):
        parsed = director._rule_based_parse("修改一下画面")
        assert parsed["edit_type"] == "replace"

    def test_extract_time_reference_seconds(self, director):
        ref = director._extract_time_reference("第30-40秒")
        assert "30" in ref

    def test_extract_time_reference_keyword(self, director):
        ref = director._extract_time_reference("在开头加Logo")
        assert ref == "开头"

    def test_parse_time_reference_range(self, director):
        start, end = director._parse_time_reference("第30-40秒")
        assert start == 30.0
        assert end == 40.0

    def test_parse_time_reference_single(self, director):
        start, end = director._parse_time_reference("第5秒")
        assert start == 5.0
        assert end == 6.0

    def test_parse_time_reference_start(self, director):
        start, end = director._parse_time_reference("开头")
        assert start == 0.0

    def test_parse_time_reference_end(self, director):
        start, end = director._parse_time_reference("结尾")
        assert end is not None
        assert end > 0

    def test_parse_time_reference_empty(self, director):
        start, end = director._parse_time_reference("")
        assert start is None
        assert end is None


# ============== Locate Edit Target ==============

class TestLocateEditTarget:
    def test_locate_by_time(self, director):
        target = director.locate_edit_target("把第10-20秒换成海浪画面")
        assert target.edit_type == EditType.REPLACE
        assert target.scene_id == "s2"  # 10-25s

    def test_locate_at_start(self, director):
        target = director.locate_edit_target("把第0-5秒替换为Logo")
        assert target.scene_id == "s1"

    def test_locate_confirmed_scene_raises(self, director, project):
        project.confirm_segment("s1")
        with pytest.raises(ValueError, match="confirmed and locked"):
            director.locate_edit_target("把第0-5秒替换为Logo")

    def test_locate_no_project_raises(self):
        d = DirectorAgent()
        with pytest.raises(ValueError, match="No VideoProject"):
            d.locate_edit_target("替换画面")


# ============== Execute Edit ==============

class TestExecuteEdit:
    def test_replace_scene(self, director, project):
        target = EditTarget(
            edit_type=EditType.REPLACE,
            scene_id="s2",
            start_sec=10.0,
            end_sec=25.0,
            description="替换为海浪",
            parameters={"new_content": "海浪画面"},
        )
        result = director.execute_edit(target)
        assert result.status == "replaced"
        assert result.scene_id == "s2"

    def test_insert_scene(self, director, project):
        target = EditTarget(
            edit_type=EditType.INSERT,
            start_sec=0.0,
            description="插入Logo",
            parameters={"new_content": "品牌Logo"},
        )
        result = director.execute_edit(target)
        assert result.status == "inserted"
        assert result.scene_id is not None

    def test_delete_scene(self, director, project):
        target = EditTarget(
            edit_type=EditType.DELETE,
            scene_id="s2",
            description="删除场景2",
        )
        result = director.execute_edit(target)
        assert result.status == "deleted"
        assert result.scene_id == "s2"

    def test_adjust_scene_speed(self, director, project):
        target = EditTarget(
            edit_type=EditType.ADJUST,
            scene_id="s2",
            description="加快节奏",
            parameters={"speed": 2.0},
        )
        result = director.execute_edit(target)
        assert result.status == "adjusted"
        assert result.details["speed"] == 2.0

    def test_replace_no_scene_id_error(self, director):
        target = EditTarget(edit_type=EditType.REPLACE, description="无目标")
        result = director.execute_edit(target)
        assert result.status == "error"

    def test_delete_no_scene_id_error(self, director):
        target = EditTarget(edit_type=EditType.DELETE, description="无目标")
        result = director.execute_edit(target)
        assert result.status == "error"

    def test_no_project_error(self):
        d = DirectorAgent()
        target = EditTarget(edit_type=EditType.REPLACE, scene_id="s1")
        result = d.execute_edit(target)
        assert result.status == "error"
        assert "No VideoProject" in result.message


# ============== Edit History ==============

class TestEditHistory:
    def test_edit_history_recorded(self, director, project):
        target = EditTarget(
            edit_type=EditType.DELETE,
            scene_id="s2",
            description="删除场景2",
        )
        director.execute_edit(target)
        history = director.get_edit_history()
        assert len(history) == 1
        assert history[0]["edit_type"] == "delete"
        assert history[0]["scene_id"] == "s2"

    def test_edit_history_multiple(self, director, project):
        t1 = EditTarget(edit_type=EditType.DELETE, scene_id="s2", description="删")
        t2 = EditTarget(edit_type=EditType.INSERT, start_sec=0.0, description="加")
        director.execute_edit(t1)
        director.execute_edit(t2)
        assert len(director.get_edit_history()) == 2


# ============== Set Project ==============

class TestSetProject:
    def test_set_project(self, project):
        d = DirectorAgent()
        assert d.project is None
        d.set_project(project)
        assert d.project is project

    def test_switch_project(self, project):
        d = DirectorAgent(project=project)
        p2 = VideoProject(project_id="p2")
        d.set_project(p2)
        assert d.project is p2


# ============== VideoGenerator Callback ==============

class TestVideoGeneratorCallback:
    def test_regenerate_with_callback(self, project):
        calls = []

        def generator(scene_id, prompt, duration_sec):
            calls.append({"scene_id": scene_id, "prompt": prompt, "duration": duration_sec})
            return Clip(scene_id=scene_id, start_sec=10.0, end_sec=10.0 + duration_sec)

        d = DirectorAgent(project=project, video_generator=generator)
        target = EditTarget(
            edit_type=EditType.REPLACE,
            scene_id="s2",
            start_sec=10.0,
            end_sec=25.0,
            description="替换为海浪",
            parameters={"new_content": "海浪画面"},
        )
        result = d.execute_edit(target)
        assert result.status == "replaced"
        assert len(calls) == 1
        assert calls[0]["prompt"] == "海浪画面"

    def test_regenerate_fallback_on_error(self, project):
        def bad_generator(scene_id, prompt, duration_sec):
            raise RuntimeError("生成失败")

        d = DirectorAgent(project=project, video_generator=bad_generator)
        target = EditTarget(
            edit_type=EditType.REPLACE,
            scene_id="s2",
            parameters={"new_content": "海浪"},
        )
        result = d.execute_edit(target)
        # fallback 创建 clip，不崩溃
        assert result.status == "replaced"
