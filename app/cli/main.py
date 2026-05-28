"""Breaker CLI entry point.

Usage:
    breaker --run-once --dry-run            # Single full pipeline (dry-run)
    breaker --daemon                        # Daemon mode (polling)
    breaker --health                        # Health check (dead letters + visibility)
    breaker --drain-dead-letters            # Export & clear dead letter queue

Options:
    --run-once, -r         Run full pipeline once (dry-run by default)
    --daemon               Daemon mode, polling per collection_schedule.yaml
    --dry-run, -d          Dry-run mode, no external calls
    --health               Health check
    --drain-dead-letters   Export & clear dead letters
    --config, -f PATH      Custom config directory (default ./configs)
    --verbose, -v          Verbose logging
    --version              Show version
"""
from __future__ import annotations
import argparse
import asyncio
import logging
import os
import sys

logger = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="breaker",
        description="Breaker — AI-powered short video production & operations platform",
    )
    parser.add_argument(
        "--cycle", "-c",
        help="运行一次完整循环，格式: '选题-生产-排期-复盘'",
    )
    parser.add_argument(
        "--daemon",
        action="store_true",
        help="守护模式，按配置轮询",
    )
    parser.add_argument(
        "--run-once", "-r",
        action="store_true",
        help="跑一次完整链路(四 Agent 经 EventBus 串联), 默认 dry-run",
    )
    parser.add_argument(
        "--health",
        action="store_true",
        help="健康检查：死信队列 + 各阶段事件可见性",
    )
    parser.add_argument(
        "--drain-dead-letters",
        action="store_true",
        help="导出并清空 EventBus 死信队列(运维排查)",
    )
    parser.add_argument(
        "--dry-run", "-d",
        action="store_true",
        help="预演模式，不执行外部调用",
    )
    parser.add_argument(
        "--real",
        action="store_true",
        help="真实模式：dry_run=False，使用 configs/api_keys.yaml 中的真实后端"
             "（需设置 YUNWU_API_KEY 等环境变量；fail-closed 缺密钥即报错）",
    )
    parser.add_argument(
        "--config", "-f",
        default=None,
        help="自定义配置文件目录（默认 ./configs）",
    )
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="详细日志模式",
    )
    parser.add_argument(
        "--version",
        action="store_true",
        help="显示版本号",
    )
    return parser


def setup_logging(verbose: bool = False) -> None:
    """设置日志配置：支持 verbose + 环境变量 LOG_LEVEL

    优先级：环境变量 LOG_LEVEL > verbose 标志 > 默认 INFO
    """
    import os
    log_level_str = os.getenv("LOG_LEVEL", "").strip()
    log_level = logging.INFO

    if log_level_str:
        level_map = {"DEBUG": logging.DEBUG, "INFO": logging.INFO, "WARNING": logging.WARNING, "ERROR": logging.ERROR}
        if log_level_str.upper() in level_map:
            log_level = level_map[log_level_str.upper()]
        else:
            logger.warning("Unknown LOG_LEVEL '%s', using INFO", log_level_str)
    elif verbose:
        log_level = logging.DEBUG

    # JSON 格式（生产环境常用，便于日志聚合）
    log_format = os.getenv("LOG_FORMAT", "").strip().lower()
    if log_format == "json":
        from app.logging_json import JsonFormatter
        handler = logging.StreamHandler()
        handler.setLevel(log_level)
        handler.setFormatter(JsonFormatter())
        logging.basicConfig(level=log_level, handlers=[handler], force=True)
        logger.debug("JSON logging enabled (stdlib JsonFormatter)")
    else:
        # 默认 text 格式
        fmt = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
        logging.basicConfig(
            level=log_level,
            format=fmt,
            datefmt="%Y-%m-%d %H:%M:%S",
            force=True,
        )

    # 可选的日志文件（通过 LOG_FILE 环境变量启用，便于生产排障）
    log_file = os.getenv("LOG_FILE", "").strip()
    if log_file:
        fh = logging.FileHandler(log_file, encoding="utf-8")
        fh.setLevel(log_level)
        fh.setFormatter(logging.Formatter(fmt, datefmt="%Y-%m-%d %H:%M:%S"))
        logging.getLogger().addHandler(fh)
        logging.getLogger(__name__).info("Log file enabled: %s", log_file)

    logging.getLogger(__name__).debug(
        "Logging configured: level=%s, format=%s",
        log_level, "json" if log_format == "json" else "text")


def show_version() -> None:
    try:
        from importlib.metadata import version
        v = version("breaker")
    except ImportError:
        v = "0.1.0 (dev)"
    print(f"Breaker v{v}")


def load_all_configs(config_dir: str) -> dict[str, dict]:
    """加载所有配置文件到字典（自动展开 ${ENV} 环境变量）"""
    from app.config_loader import load_config_dir
    return load_config_dir(config_dir, expand=True)


async def run_cycle(cycle_spec: str, configs: dict, dry_run: bool) -> None:
    """执行一次完整循环"""
    logger.info("Starting cycle: %s (dry_run=%s)", cycle_spec, dry_run)
    # Phase 1+ 中填充具体逻辑
    # 目前是骨架
    from app.harness.base import BaseHarness
    from app.harness.rules import register_builtin_rules

    harness = BaseHarness()
    register_builtin_rules(harness)

    # 模拟一个完整检查
    ctx = {
        "video": {
            "duration": 30,
            "aspect_ratio": "9:16",
            "file_size": 1024,
            "resolution_height": 1080,
            "ai_label_checked": True,
            "script": "段1\n\n段2\n\n段3\n\n关注哦",
        },
        "market": {"code": "cn", "language": "zh"},
        "analysis": {
            "retention_2s": 0.7,
            "ai_artifact_score": 0.1,
        },
        "output": {"title": "ok", "script": "...", "tags": []},
        "template": {"min_duration": 20, "max_duration": 60},
        "config": {
            "max_duration": 60,
            "required_fields": ["title", "script", "tags"],
            "min_script_segments": 3,
        },
    }
    result = harness.run(ctx)
    if result.passed:
        logger.info("✅ Cycle harness check passed")
    else:
        logger.warning("❌ Cycle harness check failed at layer: %s", result.rejected_at_layer)


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    setup_logging(args.verbose)

    if args.version:
        show_version()
        return

    config_dir = args.config or os.getenv("QHAO_CONFIG_DIR") or os.path.join(os.getcwd(), "configs")
    if not os.path.isdir(config_dir):
        logger.error("Config directory not found: %s", config_dir)
        sys.exit(1)

    configs = load_all_configs(config_dir)

    if args.run_once or args.cycle:
        from app.pipeline import run_once
        # --cycle 是轻量预演，默认 dry_run=True；--real 强制 dry_run=False
        is_dry = (not args.real) and (bool(args.dry_run) or bool(args.cycle))
        summary = run_once(configs, dry_run=is_dry)
        import json
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        if summary.get("dead_letters", 0) != 0:
            logger.warning("链路运行产生 %d 条死信", summary["dead_letters"])
            sys.exit(1)
        sys.exit(0)
    elif args.health:
        from app.pipeline import health_check
        import json
        print(json.dumps(health_check(), ensure_ascii=False, indent=2))
    elif args.drain_dead_letters:
        from app.pipeline import drain_dead_letters
        import json
        letters = drain_dead_letters()
        print(json.dumps(letters, ensure_ascii=False, indent=2))
    elif args.daemon:
        from app.daemon import DaemonMode
        daemon = DaemonMode(dry_run=bool(args.dry_run))
        daemon.start()
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
