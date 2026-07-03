"""Knowledge — Agent 知识库模块

设计决策:
- 存储 Agent 运行历史、复盘结果、策略参数清单，支持检索与去重
- 前端用 SQLite（或 json/jsonl），后端提供 Query/Batch 查询接口
- 用 dict list + pickle/fastjson 序列化（测试友好）
- 提供去重/归档/版本管理（面向长期运营）
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Optional, Protocol

try:
    import sqlite3
except ImportError:
    sqlite3 = None

logger = logging.getLogger(__name__)


@dataclass
class KnowledgeRecord:
    """知识库记录
    - type: topic/produce/schedule/review/system_insight
    - payload: 记录内容
    - metadata: 额外标记（platform/region/agent）
    - created_at: 记录时间
    """
    type: str
    payload: dict
    metadata: Optional[dict] = None
    created_at: float = field(default_factory=lambda: time.time())

    def to_dict(self) -> dict:
        return asdict(self)


class KnowledgeRepository(Protocol):
    """知识库协议"""
    def upsert(self, record: KnowledgeRecord) -> bool:
        ...

    def query(
        self,
        type: Optional[str] = None,
        metadata_filter: Optional[dict] = None,
        limit: int = 100,
    ) -> list[KnowledgeRecord]:
        ...

    def query_recent(self, limit: int = 50) -> list[KnowledgeRecord]:
        ...

    def purge_old(self, older_than_seconds: int) -> int:
        """归档/删除超过指定小时数的记录"""
        ...


class SimpleKnowledgeRepository:
    """基于内存的知识库（测试）"""
    def __init__(self, max_size: int = 1000):
        self._records: list[KnowledgeRecord] = []
        self.max_size = max_size

    def upsert(self, record: KnowledgeRecord) -> bool:
        """upsert: 已存在则覆盖，不存在则追加"""
        existing = self._find_by_metadata(record.payload.get("id"), record.metadata)
        if existing:
            existing.payload = record.payload  # overwrite
            existing.created_at = record.created_at
            existing.metadata = record.metadata
            return False
        self._records.append(record)
        return True

    def query(self, type: Optional[str] = None, metadata_filter: Optional[dict] = None, limit: int = 100) -> list[KnowledgeRecord]:
        result = self._records
        if type:
            result = [r for r in result if r.type == type]
        if metadata_filter:
            for key, val in metadata_filter.items():
                result = [r for r in result if r.metadata and r.metadata.get(key) == val]
        return sorted(result, key=lambda r: r.created_at, reverse=True)[:limit]

    def query_recent(self, limit: int = 50) -> list[KnowledgeRecord]:
        return sorted(self._records, key=lambda r: r.created_at, reverse=True)[:limit]

    def purge_old(self, older_than_seconds: int) -> int:
        cutoff = time.time() - older_than_seconds
        original = len(self._records)
        self._records = [r for r in self._records if r.created_at > cutoff]
        return original - len(self._records)

    def _find_by_metadata(self, record_id: Optional[str], metadata: Optional[dict]) -> Optional[KnowledgeRecord]:
        """根据 id 或 metadata 查找"""
        for r in self._records:
            if r.payload.get("id") == record_id:
                return r
        return None


class SQLiteKnowledgeRepository:
    """SQLite 知识库（生产）"""
    def __init__(self, db_path: str):
        self.db_path = db_path
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS knowledge (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    type TEXT NOT NULL,
                    payload TEXT NOT NULL, -- JSON
                    metadata TEXT, -- JSON
                    created_at INTEGER NOT NULL,
                    UNIQUE(id) ON CONFLICT REPLACE
                );
                CREATE INDEX IF NOT EXISTS idx_type ON knowledge(type);
                CREATE INDEX IF NOT EXISTS idx_created ON knowledge(created_at DESC);
            """)

    def upsert(self, record: KnowledgeRecord) -> bool:
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute("""
                    INSERT OR REPLACE INTO knowledge (type, payload, metadata, created_at)
                    VALUES (?, ?, ?, ?)
                """, (record.type, json.dumps(record.payload, ensure_ascii=False),
                     json.dumps(record.metadata or {}, ensure_ascii=False),
                     int(record.created_at)))
            return True
        except Exception as e:
            logger.error("Knowledge upsert error: %s", e)
            return False

    def query(self, type: Optional[str] = None, metadata_filter: Optional[dict] = None, limit: int = 100) -> list[KnowledgeRecord]:
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.cursor()
            query = "SELECT type, payload, metadata, created_at FROM knowledge WHERE 1=1"
            params: list = []
            if type:
                query += " AND type = ?"
                params.append(type)
            if metadata_filter:
                # metadata_filter 字段逐个过滤 metadata 列
                for key, val in metadata_filter.items():
                    where = "(payload LIKE ? OR metadata LIKE ?)"
                    query += f" AND {where}"
                    pattern = f'%"{key}": "{val}"%'
                    params.append(pattern)
                    params.append(pattern)
            query += " ORDER BY created_at DESC LIMIT ?"
            params.append(limit)
            cur.execute(query, params)
            rows = cur.fetchall()
            return [KnowledgeRecord(type=r[0], payload=json.loads(r[1]), metadata=json.loads(r[2]), created_at=r[3]) for r in rows]

    def query_recent(self, limit: int = 50) -> list[KnowledgeRecord]:
        return self.query(limit=limit)

    def purge_old(self, older_than_seconds: int) -> int:
        with sqlite3.connect(self.db_path) as conn:
            cutoff = int(time.time() - older_than_seconds)
            cur = conn.execute(
                "DELETE FROM knowledge WHERE created_at < ?", (cutoff,)
            )
            return cur.rowcount


def KnowledgeProvider(repo: KnowledgeRepository):
    """知识库使用层

    返回带有 record_topic / record_strategy 方法的便捷管理器。
    通过闭包捕获 repo，避免 self 绑定问题。
    """
    import types

    def record_topic(topic: dict, agent_id: str):
        record = KnowledgeRecord(
            type="topic",
            payload={"id": topic.get("id"), "name": topic.get("name"), "heat": topic.get("heat_score")},
        )
        record.metadata = {"agent": agent_id, "platform": topic.get("platform", "unknown")}
        repo.upsert(record)

    def record_strategy(strategy: str, params: dict, result: dict):
        record = KnowledgeRecord(
            type="system_insight",
            payload={"strategy": strategy, "params": params, "result": result},
        )
        repo.upsert(record)

    manager = types.SimpleNamespace()
    manager.record_topic = record_topic
    manager.record_strategy = record_strategy
    return manager
