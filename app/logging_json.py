"""JSON 日志格式器 — 纯 stdlib 实现，零外部依赖

用法:
    import logging
    from app.logging_json import JsonFormatter
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    logging.getLogger().addHandler(handler)

环境变量 LOG_FORMAT=json 自动启用（setup_logging 已接入）。
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone


class JsonFormatter(logging.Formatter):
    """输出每行一条 JSON 的日志格式器

    输出示例:
    {"timestamp": "2026-07-13T00:30:00.123Z", "level": "INFO",
     "logger": "app.pipeline", "message": "Pipeline started", "event_id": "abc123"}
    """

    def __init__(self, fmt: str | None = None, datefmt: str | None = None):
        super().__init__(fmt=fmt, datefmt=datefmt)

    def format(self, record: logging.LogRecord) -> str:
        log_entry: dict = {
            "timestamp": datetime.now(timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%S.") + f"{datetime.now(timezone.utc).microsecond // 1000:03d}Z",
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }

        # 附加 extra 字段（如 event_id / agent_id / topic_id 等）
        for key in ("event_id", "agent_id", "topic_id", "cycle_id",
                     "platform", "error_type", "retry_count"):
            val = getattr(record, key, None)
            if val is not None:
                log_entry[key] = val

        # 异常信息
        if record.exc_info and record.exc_info[0]:
            log_entry["exception"] = {
                "type": record.exc_info[0].__name__,
                "message": str(record.exc_info[1]),
            }

        return json.dumps(log_entry, ensure_ascii=False, default=str)
