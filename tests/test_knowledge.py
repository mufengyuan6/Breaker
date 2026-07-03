"""Knowledge 知识库模块测试"""
from __future__ import annotations

import pytest
import time
import tempfile
import os

from app.knowledge import KnowledgeRecord, SimpleKnowledgeRepository, SQLiteKnowledgeRepository, KnowledgeProvider


def test_simple_repository_upsert():
    repo = SimpleKnowledgeRepository(max_size=10)
    record = KnowledgeRecord(type="topic", payload={"id": "t1", "name": "cat"})
    assert repo.upsert(record) is True  # 新增
    assert repo.upsert(record) is False  # 已存在，返回 False


def test_simple_repository_query():
    repo = SimpleKnowledgeRepository()
    repo.upsert(KnowledgeRecord(type="topic", payload={"id": "t1"}, metadata={"agent": "topic_agent"}))
    repo.upsert(KnowledgeRecord(type="produce", payload={"id": "p1"}))
    repo.upsert(KnowledgeRecord(type="topic", payload={"id": "t2"}))

    # 按类型查询
    topics = repo.query(type="topic", limit=5)
    assert len(topics) == 2
    assert topics[0].payload["id"] == "t2"
    assert topics[1].payload["id"] == "t1"

    # 按 metadata 过滤
    topic1 = repo.query(metadata_filter={"agent": "topic_agent"}, limit=5)
    assert len(topic1) == 1
    assert topic1[0].payload["id"] == "t1"


def test_simple_repository_purge_old():
    repo = SimpleKnowledgeRepository()
    now = time.time()
    repo.upsert(KnowledgeRecord(type="topic", payload={"id": "t1"}, created_at=now))
    repo.upsert(KnowledgeRecord(type="topic", payload={"id": "t2"}, created_at=now - 3660))  # 1小时前

    purged = repo.purge_old(3600)  # 删除1小时前
    assert purged == 1
    assert len(repo.query()) == 1
    assert repo.query()[0].payload["id"] == "t1"


def test_simple_repository_limit():
    repo = SimpleKnowledgeRepository()
    for i in range(15):
        repo.upsert(KnowledgeRecord(type="topic", payload={"id": f"t{i}"}))
    result = repo.query(limit=3)
    assert len(result) == 3
    assert result[0].payload["id"] == "t14"


def test_sqlite_repository_persist(tmp_path):
    db_path = str(tmp_path / "knowledge.db")
    repo = SQLiteKnowledgeRepository(db_path)
    record = KnowledgeRecord(type="topic", payload={"id": "t_sqlite", "name": "dog"})
    assert repo.upsert(record) is True

    # 重新打开查询
    repo2 = SQLiteKnowledgeRepository(db_path)
    results = repo2.query(limit=5)
    assert len(results) == 1
    assert results[0].payload["id"] == "t_sqlite"


def test_knowledge_provider_method_exists():
    repo = SimpleKnowledgeRepository()
    manager = KnowledgeProvider(repo)
    assert hasattr(manager, "record_topic")
    assert hasattr(manager, "record_strategy")

    # 简单断言调用不会报错
    manager.record_topic({"id": "test", "name": "test"}, "topic_agent")
    manager.record_strategy("template_match", {"keyword": "cat"}, {"success": True})


def test_knowledge_record_to_dict():
    record = KnowledgeRecord(
        type="review",
        payload={"video_id": "v1", "score": 85},
        metadata={"platform": "douyin", "agent": "review_agent"},
    )
    d = record.to_dict()
    assert d["type"] == "review"
    assert d["payload"]["video_id"] == "v1"
