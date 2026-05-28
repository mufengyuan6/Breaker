"""CLI 入口测试 — 参数解析 + 版本 + 配置加载"""

import os
import pytest
from unittest.mock import patch, MagicMock
from app.cli.main import build_parser, setup_logging, show_version, load_all_configs


class TestArgumentParser:
    """测试 CLI 参数解析"""

    def test_cycle_flag(self):
        parser = build_parser()
        args = parser.parse_args(["--cycle", "选题-生产-排期-复盘"])
        assert args.cycle == "选题-生产-排期-复盘"
        assert args.dry_run is False
        assert args.daemon is False

    def test_daemon_flag(self):
        parser = build_parser()
        args = parser.parse_args(["--daemon"])
        assert args.daemon is True
        assert args.cycle is None

    def test_dry_run_with_cycle(self):
        parser = build_parser()
        args = parser.parse_args(["--dry-run", "--cycle", "test"])
        assert args.dry_run is True
        assert args.cycle == "test"

    def test_custom_config(self):
        parser = build_parser()
        args = parser.parse_args(["--config", "/tmp/cfg"])
        assert args.config == "/tmp/cfg"

    def test_verbose_flag(self):
        parser = build_parser()
        args = parser.parse_args(["--verbose"])
        assert args.verbose is True

    def test_version_flag(self):
        parser = build_parser()
        args = parser.parse_args(["--version"])
        assert args.version is True

    def test_short_flags(self):
        """测试短参数"""
        parser = build_parser()
        args = parser.parse_args(["-c", "test", "-d", "-v", "-f", "/cfg"])
        assert args.cycle == "test"
        assert args.dry_run is True
        assert args.verbose is True
        assert args.config == "/cfg"

    def test_no_args_does_not_crash(self):
        """无参数时 print help，不应抛出异常"""
        parser = build_parser()
        args = parser.parse_args([])
        assert args.cycle is None
        assert args.daemon is False


class TestSetupLogging:
    """测试日志设置"""

    def test_setup_logging_verbose(self):
        """verbose 模式应设置 DEBUG 级别"""
        import logging
        root = logging.getLogger()
        old_level = root.level
        root.handlers.clear()
        setup_logging(verbose=True)
        try:
            assert root.level == logging.DEBUG
        finally:
            root.setLevel(old_level)

    def test_setup_logging_normal(self):
        """默认模式应设置 INFO 级别"""
        import logging
        root = logging.getLogger()
        old_level = root.level
        root.handlers.clear()
        setup_logging(verbose=False)
        try:
            assert root.level == logging.INFO
        finally:
            root.setLevel(old_level)

    def test_setup_logging_called_twice(self):
        """多次调用不应抛出异常"""
        import logging
        setup_logging(verbose=True)
        setup_logging(verbose=False)
        # 不应抛出异常
        assert True


class TestShowVersion:
    """测试版本号显示"""

    def test_show_version(self, capsys):
        show_version()
        captured = capsys.readouterr()
        assert "Breaker" in captured.out
        assert "v" in captured.out


class TestLoadAllConfigs:
    """测试配置加载"""

    def test_load_all_configs_from_path(self):
        """从实际 configs 目录加载"""
        config_dir = os.path.join(os.path.dirname(__file__), "..", "configs")
        configs = load_all_configs(config_dir)
        assert len(configs) >= 10
        assert "topic_scoring" in configs
        assert "harness_rules" in configs
        assert "markets" in configs

    def test_load_all_configs_non_existent_dir(self):
        """不存在的目录应返回空字典"""
        configs = load_all_configs("/nonexistent/config/dir")
        assert configs == {}

    def test_load_all_configs_yaml_invalid(self, tmp_path):
        """损坏的 YAML 文件应跳过不抛异常"""
        bad_yaml = tmp_path / "bad.yaml"
        bad_yaml.write_text("{{ invalid yaml: [}", encoding="utf-8")
        good_yaml = tmp_path / "good.yaml"
        good_yaml.write_text("key: value", encoding="utf-8")
        configs = load_all_configs(str(tmp_path))
        assert "good" in configs
        assert configs["good"]["key"] == "value"
        assert "bad" in configs
        assert configs["bad"] == {}


class TestMainFunction:
    """测试 main 函数入口"""

    def test_main_version(self):
        """main 函数调用 --version 不应抛出异常"""
        with patch("sys.argv", ["breaker", "--version"]):
            from app.cli.main import main
            main()
            # 应正常执行
            assert True

    def test_main_no_args(self):
        """无参数时 print help，不应抛出异常"""
        with patch("sys.argv", ["breaker"]):
            from app.cli.main import main
            main()
            assert True

    def test_main_cycle(self):
        """--cycle 不应抛出异常（骨架模式），但会 sys.exit(0)"""
        import sys
        with patch("sys.argv", ["breaker", "--cycle", "test"]):
            from app.cli.main import main
            with pytest.raises(SystemExit) as exc_info:
                main()
            assert exc_info.value.code == 0


class TestNewCliCommands:
    """grill-me 后新增的运维命令: --run-once / --health / --drain-dead-letters"""

    def test_parser_new_flags(self):
        parser = build_parser()
        a = parser.parse_args(["--run-once", "--dry-run"])
        assert a.run_once is True
        assert a.dry_run is True
        a2 = parser.parse_args(["--health"])
        assert a2.health is True
        a3 = parser.parse_args(["--drain-dead-letters"])
        assert a3.drain_dead_letters is True

    def test_main_run_once_does_not_crash(self, tmp_path, monkeypatch):
        # 用临时 config 目录(指向项目真实 configs 的拷贝太重, 这里用最小配置)
        cfg_dir = tmp_path / "configs"
        cfg_dir.mkdir()
        (cfg_dir / "topic.yaml").write_text("min_score_threshold: 0.6\n", encoding="utf-8")
        (cfg_dir / "templates.yaml").write_text(
            "templates:\n  - name: T1\n    enabled: true\n    render_engine: video_generator\n"
            "    duration_range: {min: 15, max: 30}\n    structure: [hook]\n"
            "render_engine_mapping: {video_generator: [T1]}\n",
            encoding="utf-8",
        )
        (cfg_dir / "markets.yaml").write_text(
            "domestic:\n  douyin:\n    enabled: true\n    timezone: Asia/Shanghai\n"
            "    golden_hours: ['12:00-14:00']\n    max_daily_posts: 3\n"
            "overseas: {}\n",
            encoding="utf-8",
        )
        (cfg_dir / "review.yaml").write_text("min_sample_size: 2\n", encoding="utf-8")

        from app.cli.main import main
        from app.event_bus import EventBus
        EventBus.get_instance().reset_instance()
        with patch("sys.argv", ["breaker", "--run-once", "--dry-run", "--config", str(cfg_dir)]):
            with pytest.raises(SystemExit) as exc_info:
                main()
            assert exc_info.value.code == 0

    def test_main_health_does_not_crash(self, tmp_path):
        cfg_dir = tmp_path / "configs"
        cfg_dir.mkdir()
        (cfg_dir / "topic.yaml").write_text("min_score_threshold: 0.6\n", encoding="utf-8")
        (cfg_dir / "templates.yaml").write_text(
            "templates: []\nrender_engine_mapping: {}\n", encoding="utf-8")
        (cfg_dir / "markets.yaml").write_text("domestic: {}\noverseas: {}\n", encoding="utf-8")
        (cfg_dir / "review.yaml").write_text("min_sample_size: 2\n", encoding="utf-8")

        from app.cli.main import main
        from app.event_bus import EventBus
        EventBus.get_instance().reset_instance()
        with patch("sys.argv", ["breaker", "--health", "--config", str(cfg_dir)]):
            main()
        assert True
