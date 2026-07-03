"""KnowledgeAgent + SQLiteKnowledgeRepository 集成测试"""
import os
import time

from app.knowledge import SQLiteKnowledgeRepository, KnowledgeRecord
from app.agents.knowledge_agent import KnowledgeAgent
from app.event_bus import Event, EventType

# 使用项目 data/ 目录；测试完不清理（沙箱限制），只验证功能
_DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data")
os.makedirs(_DATA_DIR, exist_ok=True)


class TestSQLiteKnowledgeRepository:

    def test_upsert_and_query(self):
        # 每个测试用独立 PID-timestamp db 避免冲突
        db_path = os.path.join(_DATA_DIR, f"test_know_a_{os.getpid()}_{int(time.time())}.db")
        repo = SQLiteKnowledgeRepository(db_path=db_path)
        rec = KnowledgeRecord(
            type="review_feedback",
            payload={"topic_id": "t1", "level": "excellent"},
            metadata={"keyword": "AI绘画", "platform": "douyin"},
        )
        assert repo.upsert(rec) is True
        results = repo.query(type="review_feedback", limit=10)
        assert len(results) == 1
        assert results[0].payload["topic_id"] == "t1"
        assert results[0].metadata["keyword"] == "AI绘画"

    def test_query_by_metadata_filter(self):
        db_path = os.path.join(_DATA_DIR, f"test_know_b_{os.getpid()}_{int(time.time())}.db")
        repo = SQLiteKnowledgeRepository(db_path=db_path)
        repo.upsert(KnowledgeRecord(
            type="review_feedback",
            payload={"topic_id": "t1", "level": "excellent"},
            metadata={"keyword": "AI绘画", "platform": "douyin"},
        ))
        repo.upsert(KnowledgeRecord(
            type="review_feedback",
            payload={"topic_id": "t2", "level": "good"},
            metadata={"keyword": "Prompt工程", "platform": "xiaohongshu"},
        ))
        results = repo.query(
            type="review_feedback",
            metadata_filter={"level": "excellent"},
            limit=10,
        )
        assert len(results) == 1
        assert results[0].payload["topic_id"] == "t1"

    def test_purge_old(self):
        db_path = os.path.join(_DATA_DIR, f"test_know_d_{os.getpid()}_{int(time.time())}.db")
        repo = SQLiteKnowledgeRepository(db_path=db_path)
        old_time = time.time() - 10000
        repo.upsert(KnowledgeRecord(
            type="review_feedback", payload={"topic_id": "old"},
            metadata={}, created_at=old_time,
        ))
        repo.upsert(KnowledgeRecord(
            type="review_feedback", payload={"topic_id": "new"},
            metadata={},
        ))
        purged = repo.purge_old(older_than_seconds=5000)
        assert purged == 1
        remaining = repo.query_recent()
        assert len(remaining) == 1
        assert remaining[0].payload["topic_id"] == "new"


class TestKnowledgeAgentWithSQLite:

    def test_stores_and_queries_prior_winner(self):
        db_path = os.path.join(_DATA_DIR, f"test_know_e_{os.getpid()}_{int(time.time())}.db")
        repo = SQLiteKnowledgeRepository(db_path=db_path)
        agent = KnowledgeAgent(config={}, repo=repo)
        agent.start()

        assert agent.is_prior_winner("AI绘画") is False

        agent.handle_event(Event(
            type=EventType.FEEDBACK_APPLIED,
            payload={
                "topic_id": "t1", "keyword": "AI绘画",
                "overall_score": 0.92, "level": "excellent",
                "platform": "douyin",
            },
            source="review_agent",
        ))

        assert agent.stored_count() == 1

        # 验证 SQLite 中有数据
        all_records = repo.query()
        assert len(all_records) == 1

        # prior_winner 查询
        assert agent.is_prior_winner("AI绘画") is True
        assert agent.is_prior_winner("不存在") is False

    def test_disabled_agent_no_store(self):
        db_path = os.path.join(_DATA_DIR, f"test_know_f_{os.getpid()}_{int(time.time())}.db")
        repo = SQLiteKnowledgeRepository(db_path=db_path)
        agent = KnowledgeAgent(config={"enabled": False}, repo=repo)
        agent.start()

        agent.handle_event(Event(
            type=EventType.FEEDBACK_APPLIED,
            payload={"topic_id": "t1", "keyword": "AI绘画", "level": "excellent"},
            source="review_agent",
        ))
        assert agent.stored_count() == 0