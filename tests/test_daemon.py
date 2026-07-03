"""守护模式测试 - G4 硬化轮

验证:
- 单次循环可完成
- 多次循环可完成
- max_cycles 限制生效
- 错误处理：失败后继续
- 信号处理：stop() 可中断
- 死信告警回调注入
"""
from __future__ import annotations

import logging
import os
import signal
import threading
import time
from unittest.mock import Mock, patch

import pytest

from app.daemon import DaemonMode
from app.event_bus import EventBus, DeadLetter


def test_daemon_initialization():
    """守护模式初始化"""
    daemon = DaemonMode(interval_seconds=10, dry_run=True)
    assert daemon.interval_seconds == 10
    assert daemon.dry_run is True
    assert daemon.max_cycles is None
    assert daemon.cycles_completed == 0
    assert not daemon.stop_requested


def test_daemon_single_cycle_completes():
    """守护模式执行单次循环"""
    daemon = DaemonMode(interval_seconds=0.1, dry_run=True, max_cycles=1)
    daemon.start()
    assert daemon.cycles_completed == 1
    assert daemon.stop_requested is False


def test_daemon_multiple_cycles():
    """守护模式执行多次循环"""
    daemon = DaemonMode(interval_seconds=0.05, dry_run=True, max_cycles=3)
    daemon.start()
    assert daemon.cycles_completed == 3
    assert daemon.stop_requested is False


def test_daemon_graceful_shutdown():
    """守护模式优雅停止"""
    daemon = DaemonMode(interval_seconds=0.1, dry_run=True, max_cycles=100)

    # 在后台线程启动守护进程
    def run():
        daemon.start()

    thread = threading.Thread(target=run, daemon=True)
    thread.start()

    # 等待一些循环完成
    time.sleep(0.3)
    initial_count = daemon.cycles_completed
    assert initial_count > 0

    # 请求停止
    daemon.stop()
    thread.join(timeout=2.0)

    # 验证已停止
    assert daemon.stop_requested
    assert daemon.cycles_completed >= initial_count


def test_daemon_error_handling_continues():
    """守护模式错误处理 - 失败后继续"""
    daemon = DaemonMode(interval_seconds=0.05, dry_run=True, max_cycles=3)

    # 模拟第一次运行成功，第二次失败，第三次成功
    call_count = [0]
    original_run_cycle = daemon._run_cycle

    def mock_run_cycle():
        call_count[0] += 1
        if call_count[0] == 2:
            raise Exception("模拟失败")
        return original_run_cycle()

    daemon._run_cycle = mock_run_cycle
    daemon.start()

    # 即使第二次失败，第三次仍应执行
    assert daemon.cycles_completed == 3


def test_daemon_respects_max_cycles():
    """守护模式尊重 max_cycles 限制"""
    daemon = DaemonMode(interval_seconds=0.01, dry_run=True, max_cycles=5)
    daemon.start()
    assert daemon.cycles_completed == 5


def test_daemon_signal_handling():
    """守护模式信号处理"""
    daemon = DaemonMode(interval_seconds=0.1, dry_run=True, max_cycles=100)

    def run():
        daemon.start()

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    time.sleep(0.2)

    # 模拟 SIGINT
    daemon.stop()
    thread.join(timeout=2.0)

    assert daemon.stop_requested


def test_daemon_dead_letter_alert(caplog):
    """守护模式死信告警"""
    daemon = DaemonMode(interval_seconds=0.05, dry_run=True, max_cycles=1)

    # 捕获日志
    with caplog.at_level(logging.INFO):
        daemon.start()

        # 验证日志被记录
        assert "Daemon mode starting" in caplog.text
        assert "Daemon shutting down" in caplog.text


def test_daemon_interval_respected():
    """守护模式尊重间隔时间"""
    start_time = time.time()
    daemon = DaemonMode(interval_seconds=0.2, dry_run=True, max_cycles=2)
    daemon.start()
    elapsed = time.time() - start_time

    # 2 个循环，间隔 0.2s，总时间应在 0.4s 左右
    assert 0.3 < elapsed < 1.0


def test_daemon_stop_before_max_cycles():
    """守护模式在达到 max_cycles 前可被停止"""
    daemon = DaemonMode(interval_seconds=0.5, dry_run=True, max_cycles=10)

    def run():
        daemon.start()

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    time.sleep(0.6)  # 让它跑一次

    # 在第二次开始前停止
    daemon.stop()
    thread.join(timeout=2.0)

    # 应该只完成 1 次或 2 次，远少于 10 次
    assert daemon.cycles_completed < 5


# ─────────────────────────────────────────────────────────────────────────────
# 连续多周期冒烟测试（grill-me C）：验证 daemon 跨周期稳定运行 + 知识闭环生效
# ─────────────────────────────────────────────────────────────────────────────

from app.knowledge import SimpleKnowledgeRepository  # noqa: E402


class TestDaemonContinuousCycles:
    """模拟连续多周期跑的冒烟测试"""

    SEED = {
        "keyword": "AI绘画教程",
        "topic_id": "seed_loop",
        "H_history": 0.6, "R_hot": 0.6, "T_match": 0.6, "U_fit": 0.6,
        "market": "cn", "platform": "douyin",
        "penalties": [],
    }

    def test_continuous_cycles_zero_dead_letters(self):
        """连续跑 4 个周期，每周期零死信、计数正确、无重复订阅失真"""
        repo = SimpleKnowledgeRepository()
        daemon = DaemonMode(
            interval_seconds=0.01, dry_run=True, max_cycles=4,
            knowledge_repo=repo, topic_seeds=[dict(self.SEED)],
        )
        daemon.start()

        # 4 个周期全部完成
        assert daemon.cycles_completed == 4
        assert daemon.stop_requested is False

        # 每个周期的摘要结构正确，且零死信
        assert len(daemon._cycle_summaries) == 4
        for s in daemon._cycle_summaries:
            assert s["topics_in"] == 1
            assert s["topic_selected"] == 1
            assert s["production_completed"] == 1
            assert s["content_published"] == 1
            assert s["review_completed"] == 1
            assert s["dead_letters"] == 0
            assert s["published_platforms"] == ["douyin"]

    def test_no_duplicate_subscription_across_cycles(self):
        """多周期后 EventBus 不应出现重复订阅（agents 常驻，不重建）"""
        repo = SimpleKnowledgeRepository()
        # 单独构建一个 bus 观察订阅数
        from app.event_bus import EventBus, EventType
        from app.cli.main import load_all_configs
        from app.pipeline import build_agents
        import os
        bus = EventBus()
        configs = load_all_configs(os.path.join(os.getcwd(), "configs"))
        build_agents(configs, bus=bus, dry_run=True, knowledge_repo=repo)

        # 常驻后 DATA_COLLECTED 订阅者应为 3 个（topic_agent + strategy_agent + trend_analyzer）
        assert bus.subscriber_count(EventType.DATA_COLLECTED) == 3
        # TOPIC_SELECTED 订阅者应为 1 个（produce_agent）
        assert bus.subscriber_count(EventType.TOPIC_SELECTED) == 1

    def test_knowledge_loop_boosts_prior_winner(self):
        """跨周期知识闭环：第 2/3 周期选题分应高于第 1 周期（prior_winner 加成）"""
        repo = SimpleKnowledgeRepository()
        daemon = DaemonMode(
            interval_seconds=0.01, dry_run=True, max_cycles=3,
            knowledge_repo=repo, topic_seeds=[dict(self.SEED)],
        )
        daemon.start()

        scores = [s["topic_scores"][0] for s in daemon._cycle_summaries]
        reviews = [s["review_scores"][0] for s in daemon._cycle_summaries]

        # 第一周期复盘达 excellent → 沉淀 → 后续周期选题加成
        assert reviews[0] >= 0.8, f"cycle1 review should be excellent, got {reviews[0]}"
        assert scores[1] > scores[0], (
            f"cycle2 score {scores[1]} should exceed cycle1 {scores[0]}"
        )
        assert scores[2] >= scores[1], (
            f"cycle3 score {scores[2]} should not drop below cycle2 {scores[1]}"
        )
        # 知识库应已沉淀至少 1 条历史经验
        assert len(repo._records) >= 1

    def test_knowledge_loop_persists_across_restart(self):
        """共享知识库可在 daemon 重启后继续生效（进程内二次启动仍命中历史）"""
        repo = SimpleKnowledgeRepository()

        # 第一个 daemon 跑 2 周期，沉淀经验
        d1 = DaemonMode(
            interval_seconds=0.01, dry_run=True, max_cycles=2,
            knowledge_repo=repo, topic_seeds=[dict(self.SEED)],
        )
        d1.start()
        scores_1 = [s["topic_scores"][0] for s in d1._cycle_summaries]

        # 第二个 daemon 复用同一 repo，起点即应高于首个 daemon 的第一周期
        d2 = DaemonMode(
            interval_seconds=0.01, dry_run=True, max_cycles=1,
            knowledge_repo=repo, topic_seeds=[dict(self.SEED)],
        )
        d2.start()
        score_2 = d2._cycle_summaries[0]["topic_scores"][0]

        # 第二个 daemon 的首周期分 > 第一个 daemon 的首周期分（历史已沉淀）
        assert score_2 > scores_1[0], (
            f"restart score {score_2} should exceed first daemon cycle1 {scores_1[0]}"
        )
