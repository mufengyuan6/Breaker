"""TraceManager — 全链路追踪管理器（v3 新增，P2）

独立于 Asset Lineage：
- Lineage: 单任务内 input→output 血缘（ProduceAgent Phase 0-4）
- Trace: 跨 Agent 的完整调用链（TopicAgent→ProduceAgent→ReviewAgent）

数据结构（Design_v3 §2.9）：
- Redis: trace:{trace_id} → 概览 + trace:{trace_id}:steps → 步骤详情（7天活跃）
- MySQL: trace_records + trace_steps（30天归档）

事件类型（v3 新增）：
- TRACE_STARTED: 追踪开始
- TRACE_STEP_COMPLETED: 追踪步骤完成（内部使用）
- TRACE_ARCHIVED: 追踪归档
"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any, Dict, List, Optional
from uuid import uuid4

logger = logging.getLogger(__name__)


class TraceManager:
    """全链路追踪管理器

    用法:
        tm = TraceManager(redis_client=r, db_session=db)
        trace_id = tm.start_trace("TOPIC_SELECTED", user_id)
        tm.append_step(trace_id, {"step_name": "phase1_script", "status": "completed", ...})
        full_trace = tm.get_trace(trace_id)
    """

    def __init__(self, redis_client=None, db_session=None):
        """
        Args:
            redis_client: Redis 客户端（活跃追踪存储）
            db_session: SQLAlchemy/DBAPI session（归档存储，可 None 降级）
        """
        self._redis = redis_client
        self._db = db_session

    def start_trace(self, event_type: str, user_id: str) -> str:
        """用户操作入口开始追踪

        Args:
            event_type: 触发事件类型（如 "TOPIC_SELECTED"）
            user_id: 用户 ID

        Returns:
            trace_id: 唯一追踪标识
        """
        trace_id = f"trace_{uuid4().hex[:12]}"

        overview = json.dumps({
            "start": datetime.now().isoformat(),
            "user_id": user_id,
            "event_chain": [event_type],
            "status": "in_progress",
        }, default=str)

        if self._redis:
            try:
                self._redis.hset(f"trace:{trace_id}", "overview", overview)
                self._redis.expire(f"trace:{trace_id}", 86400 * 7)  # 7 天活跃
            except Exception as e:
                logger.warning("Redis trace start failed: %s", e)

        # 发布追踪开始事件
        try:
            from app.event_bus import EventBus, EventType
            EventBus.publish(
                EventType.TRACE_STARTED,
                "trace_manager",
                {"trace_id": trace_id, "event_type": event_type, "user_id": user_id},
            )
        except Exception:
            pass  # EventBus 不可用时静默跳过

        return trace_id

    def append_step(self, trace_id: str, step: Dict[str, Any]) -> None:
        """追加追踪步骤

        Args:
            trace_id: 追踪 ID
            step: 步骤信息 dict，必须含 "step_name" 和 "status"
                 可选 "metadata"（dict）附加信息
        """
        step["timestamp"] = datetime.now().isoformat()

        if self._redis:
            try:
                step_key = f"trace:{trace_id}:steps"
                step_index = self._redis.hlen(step_key)
                self._redis.hset(
                    step_key,
                    str(step_index),
                    json.dumps(step, default=str),
                )

                # 更新概览 last_step 和 status
                overview_raw = self._redis.hget(f"trace:{trace_id}", "overview")
                if overview_raw:
                    overview_text = (
                        overview_raw.decode()
                        if isinstance(overview_raw, bytes)
                        else overview_raw
                    )
                    overview = json.loads(overview_text)
                    overview["last_step"] = step.get("step_name")
                    if step.get("status") == "failed":
                        overview["status"] = "failed"
                    self._redis.hset(
                        f"trace:{trace_id}",
                        "overview",
                        json.dumps(overview, default=str),
                    )
            except Exception as e:
                logger.warning("Trace step append failed: %s", e)

    def get_trace(self, trace_id: str) -> Optional[Dict]:
        """获取完整追踪链

        Args:
            trace_id: 追踪 ID

        Returns:
            {"trace_id": str, "overview": dict, "steps": [dict, ...]}
            如果不存在返回 None
        """
        if self._redis:
            try:
                overview_raw = self._redis.hget(f"trace:{trace_id}", "overview")
                if overview_raw:
                    overview_text = (
                        overview_raw.decode()
                        if isinstance(overview_raw, bytes)
                        else overview_raw
                    )
                    overview = json.loads(overview_text)

                    steps_raw = self._redis.hgetall(f"trace:{trace_id}:steps")
                    steps = []
                    if steps_raw:
                        sorted_items = sorted(
                            steps_raw.items(),
                            key=lambda x: int(x[0].decode() if isinstance(x[0], bytes) else x[0])
                        )
                        for k, v in sorted_items:
                            v_text = v.decode() if isinstance(v, bytes) else v
                            steps.append(json.loads(v_text))

                    return {
                        "trace_id": trace_id,
                        "overview": overview,
                        "steps": steps,
                    }
            except Exception as e:
                logger.warning("Failed to read trace from Redis: %s", e)

        # 尝试从 DB 归档读取
        return self._get_from_db(trace_id)

    def archive_trace(self, trace_id: str) -> None:
        """归档追踪到 MySQL（30 天保留）

        追踪完成后（status=completed/failed），将数据从 Redis 迁移到 MySQL，
        删除 Redis 活跃数据。

        Args:
            trace_id: 追踪 ID
        """
        trace_data = self.get_trace(trace_id)
        if not trace_data:
            return

        if self._db:
            try:
                overview = trace_data["overview"]
                self._db.execute(
                    "INSERT INTO trace_records "
                    "(trace_id, user_id, event_chain, status, started_at, completed_at, archived_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        trace_id,
                        overview.get("user_id", ""),
                        json.dumps(overview.get("event_chain", []), default=str),
                        overview.get("status", "completed"),
                        overview.get("start", ""),
                        overview.get("completed_at", datetime.now().isoformat()),
                        datetime.now(),
                    )
                )

                for i, step in enumerate(trace_data.get("steps", [])):
                    self._db.execute(
                        "INSERT INTO trace_steps "
                        "(trace_id, step_index, step_name, status, metadata, timestamp) "
                        "VALUES (?, ?, ?, ?, ?, ?)",
                        (
                            trace_id,
                            i,
                            step.get("step_name", ""),
                            step.get("status", "completed"),
                            json.dumps(step.get("metadata", {}), default=str),
                            step.get("timestamp", ""),
                        )
                    )

                self._db.commit()
            except Exception as e:
                logger.warning("Trace archive to DB failed: %s", e)
                try:
                    self._db.rollback()
                except Exception:
                    pass

        # 发布归档事件
        try:
            from app.event_bus import EventBus, EventType
            EventBus.publish(
                EventType.TRACE_ARCHIVED,
                "trace_manager",
                {"trace_id": trace_id},
            )
        except Exception:
            pass

        # 删除 Redis 活跃数据
        if self._redis:
            try:
                self._redis.delete(f"trace:{trace_id}", f"trace:{trace_id}:steps")
            except Exception as e:
                logger.warning("Failed to delete Redis trace data: %s", e)

    def _get_from_db(self, trace_id: str) -> Optional[Dict]:
        """从 MySQL 归档读取追踪"""
        if self._db is None:
            return None

        try:
            row = self._db.execute(
                "SELECT trace_id, user_id, event_chain, status, started_at "
                "FROM trace_records WHERE trace_id = ?",
                (trace_id,)
            ).fetchone()

            if not row:
                return None

            overview = {
                "trace_id": row[0],
                "user_id": row[1],
                "event_chain": json.loads(row[2]) if row[2] else [],
                "status": row[3],
                "start": str(row[4]) if row[4] else "",
            }

            step_rows = self._db.execute(
                "SELECT step_index, step_name, status, metadata, timestamp "
                "FROM trace_steps WHERE trace_id = ? ORDER BY step_index",
                (trace_id,)
            ).fetchall()

            steps = []
            for sr in step_rows:
                steps.append({
                    "step_index": sr[0],
                    "step_name": sr[1],
                    "status": sr[2],
                    "metadata": json.loads(sr[3]) if sr[3] else {},
                    "timestamp": str(sr[4]) if sr[4] else "",
                })

            return {
                "trace_id": trace_id,
                "overview": overview,
                "steps": steps,
            }
        except Exception as e:
            logger.warning("Failed to read trace from DB: %s", e)
            return None