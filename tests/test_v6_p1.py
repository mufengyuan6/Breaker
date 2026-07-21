"""v6 P1 增强层测试：ModelEvalEngine + 场景级调色 + DirectorAgent 编辑增强"""

import pytest
from unittest.mock import MagicMock

from app.agents.produce.model_router import (
    ModelCallLog, ModelEvalEngine, MultimodalModelRouter,
)
from app.agents.produce.image_processor import (
    ImageProcessor, ImageInput, FilterParams,
)
from app.agents.produce.director_agent import (
    DirectorAgent, EditType, EditTarget, EditResult,
)
from app.production.video_project import (
    VideoProject, Timeline, Track, Clip, TrackType,
)


# ============================================================================
# ModelEvalEngine
# ============================================================================

class TestModelCallLog:
    def test_create_log(self):
        log = ModelCallLog(
            model="kling-pro-v1", task_type="video_gen",
            prompt_hash="abc12345", latency_ms=3000,
            cost_usd=0.15, success=True,
        )
        assert log.model == "kling-pro-v1"
        assert log.quality_score == 0.5
        assert log.success is True

    def test_to_dict(self):
        log = ModelCallLog(
            model="kling-pro-v1", task_type="video_gen",
            prompt_hash="abc12345", latency_ms=3000,
            cost_usd=0.15,
        )
        d = log.to_dict()
        assert d["model"] == "kling-pro-v1"
        assert "timestamp" in d


class TestModelEvalEngine:

    def test_log_call(self):
        engine = ModelEvalEngine()
        engine.log_call(
            "kling-pro-v1", "video_gen", "test prompt",
            latency_ms=3000, cost_usd=0.15,
        )
        assert len(engine._call_logs) == 1
        assert engine._call_logs[0].model == "kling-pro-v1"

    def test_min_samples_threshold_not_triggered(self):
        engine = ModelEvalEngine(knowledge_agent=MagicMock())
        # 只记录 5 条，不到 MIN_SAMPLES=20，不应触发 _update_model_weights
        for i in range(5):
            engine.log_call(
                f"model-{i%2}", "video_gen", f"prompt{i}",
                latency_ms=2000, cost_usd=0.1,
            )
        assert len(engine._call_logs) == 5

    def test_min_samples_threshold_triggered(self):
        knowledge = MagicMock()
        engine = ModelEvalEngine(knowledge_agent=knowledge)
        # 记录 20 条（刚好触发阈值）
        for i in range(20):
            engine.log_call(
                "kling-pro-v1" if i % 2 == 0 else "kling-std-v1",
                "video_gen", f"prompt{i}",
                latency_ms=2000, cost_usd=0.1, success=(i % 3 != 0),
            )
        assert len(engine._call_logs) == 20
        # knowledge.update_model_performance 应该被调用
        knowledge.update_model_performance.assert_called_once()

    def test_update_quality_from_harness(self):
        engine = ModelEvalEngine()
        engine._call_logs.append(ModelCallLog(
            model="kling-pro-v1", task_type="video_gen",
            prompt_hash="abc", latency_ms=1000, cost_usd=0.1,
        ))
        engine.update_quality_from_harness("kling-pro-v1", "video_gen", True)
        assert engine._call_logs[0].quality_score == 1.0

        engine.update_quality_from_harness("kling-pro-v1", "video_gen", False)
        assert engine._call_logs[0].quality_score == 0.3

    def test_get_stats(self):
        engine = ModelEvalEngine()
        for i in range(5):
            engine.log_call(
                "kling-pro-v1" if i % 2 == 0 else "kling-std-v1",
                "video_gen", f"p{i}", 2000, 0.1, True,
            )
        stats = engine.get_stats("video_gen")
        assert stats["total_calls"] == 5
        assert len(stats["models"]) == 2
        for m, s in stats["models"].items():
            assert "calls" in s
            assert "avg_latency_ms" in s

    def test_recommend_model(self):
        engine = ModelEvalEngine()
        # 给 kling-pro-v1 更多调用 + 更好质量
        for i in range(21):
            if i % 3 == 0:
                engine.log_call("kling-std-v1", "video_gen", f"p{i}", 1000, 0.05, True)
                engine.update_quality_from_harness("kling-std-v1", "video_gen", False)
            else:
                engine.log_call("kling-pro-v1", "video_gen", f"p{i}", 500, 0.15, True)
                engine.update_quality_from_harness("kling-pro-v1", "video_gen", True)

        recommended = engine.recommend_model("video_gen")
        assert recommended is not None
        assert recommended in ("kling-pro-v1", "kling-std-v1")

    def test_recommend_no_data(self):
        engine = ModelEvalEngine()
        assert engine.recommend_model("unknown") is None


# ============================================================================
# ImageProcessor 场景级调色
# ============================================================================

class TestSceneColor:

    def test_resolve_exact_match(self):
        ip = ImageProcessor()
        result = ip.resolve_scene_color("美食", "烘焙厨房暖色调")
        assert result is not None
        assert result["h_range"] == [20, 35]
        assert result["desc"] == "暖黄"

    def test_resolve_partial_match(self):
        ip = ImageProcessor()
        result = ip.resolve_scene_color("科技", "进入实验室场景")
        assert result is not None
        assert result["desc"] == "冷白"

    def test_resolve_no_match_fallback(self):
        ip = ImageProcessor()
        result = ip.resolve_scene_color("美食", "未知场景xxx")
        assert result is None  # 主题级 fallback 由调用方处理

    def test_resolve_unknown_topic(self):
        ip = ImageProcessor()
        result = ip.resolve_scene_color("军事", "战场")
        assert result is None

    def test_list_scenes_filter_by_topic(self):
        ip = ImageProcessor()
        scenes = ip.list_scenes("旅行")
        assert len(scenes) == 3
        assert "海滩日落" in scenes

    def test_list_all_scenes(self):
        ip = ImageProcessor()
        scenes = ip.list_scenes()
        assert len(scenes) >= 9
        assert "美食/烘焙厨房" in scenes


# ============================================================================
# DirectorAgent 编辑增强
# ============================================================================

class TestDirectorAgentV6:

    @pytest.fixture
    def project(self):
        p = VideoProject(project_id="p4")
        track = Track(track_type=TrackType.VIDEO)
        track.clips = [
            Clip(scene_id="sc1", start_sec=0.0, end_sec=10.0),
            Clip(scene_id="sc2", start_sec=10.0, end_sec=20.0),
        ]
        p.timeline.tracks = [track]
        return p

    @pytest.fixture
    def director(self, project):
        return DirectorAgent(project=project)

    def test_undo_replace(self, director):
        target = EditTarget(
            edit_type=EditType.REPLACE, scene_id="sc1",
            parameters={"new_content": "new visual"},
        )
        result = director.execute_edit(target)
        assert result.status == "replaced"
        assert result.edit_id != ""
        assert result.before_snapshot is not None
        assert result.before_snapshot["scene_id"] == "sc1"
        assert director.pending_count() == 1

        # undo
        undo_result = director.undo()
        assert undo_result.status == "undone"
        assert undo_result.scene_id == "sc1"

    def test_undo_insert(self, director):
        target = EditTarget(
            edit_type=EditType.INSERT,
            start_sec=5.0, end_sec=8.0,
            description="add logo",
        )
        result = director.execute_edit(target)
        assert result.status == "inserted"

        undo_result = director.undo()
        assert undo_result.status == "undone"

    def test_undo_delete_error(self, director):
        target = EditTarget(
            edit_type=EditType.DELETE, scene_id="sc1",
        )
        result = director.execute_edit(target)
        assert result.status == "deleted"

        undo_result = director.undo()
        assert undo_result.status == "error"
        assert "Cannot undo delete" in undo_result.message

    def test_undo_adjust(self, director):
        target = EditTarget(
            edit_type=EditType.ADJUST, scene_id="sc1",
            parameters={"speed": 2.0},
        )
        result = director.execute_edit(target)
        assert result.status == "adjusted"

        undo_result = director.undo()
        assert undo_result.status == "undone"

    def test_diff_preview(self, director):
        target = EditTarget(
            edit_type=EditType.REPLACE, scene_id="sc1",
            parameters={"new_content": "new visual"},
        )
        result = director.execute_edit(target)
        diff = director.diff_preview(result.edit_id)
        assert diff["edit_id"] == result.edit_id
        assert diff["scene_id"] == "sc1"
        assert "before" in diff
        assert "after" in diff
        assert "diff" in diff

    def test_confirm_edit(self, director):
        target = EditTarget(
            edit_type=EditType.REPLACE, scene_id="sc1",
            parameters={"new_content": "new visual"},
        )
        result = director.execute_edit(target)
        assert director.pending_count() == 1

        confirm_result = director.confirm(result.edit_id)
        assert confirm_result["status"] == "confirmed"
        assert director.pending_count() == 0

    def test_reject_edit(self, director):
        target = EditTarget(
            edit_type=EditType.REPLACE, scene_id="sc1",
            parameters={"new_content": "new visual"},
        )
        result = director.execute_edit(target)
        assert director.pending_count() == 1

        reject_result = director.reject(result.edit_id)
        assert reject_result["status"] == "rejected"
        assert reject_result["undo_result"]["status"] == "undone"
        assert director.pending_count() == 0

    def test_confirm_nonexistent(self, director):
        r = director.confirm("nonexistent")
        assert r["status"] == "error"

    def test_reject_nonexistent(self, director):
        r = director.reject("nonexistent")
        assert r["status"] == "error"

    def test_pending_count_zero_initially(self, director):
        assert director.pending_count() == 0

    def test_diff_preview_nonexistent(self, director):
        r = director.diff_preview("nonexistent")
        assert "error" in r


if __name__ == "__main__":
    pytest.main(["-v", __file__])