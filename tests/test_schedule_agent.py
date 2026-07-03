"""ScheduleAgent 测试 — TDD

覆盖:
- 时间窗口计算（golden_hours 解析 + 下一可用槽位）
- 排期约束（每日上限 + 最少间隔 + 时区转换）
- 海外市场时区适配
- CONTENT_PUBLISHED 事件发布
- PublishingClient 抽象
- 排期冲突检测
"""
import pytest
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from unittest.mock import MagicMock

from app.event_bus import EventBus, EventType, Event
from app.agents.schedule_agent import (
    ScheduleAgent, TimeWindow, ScheduleSlot, PublishingClient,
    MockPublishingClient, ScheduleTimeline,
)


# ============== Fixtures ==============

@pytest.fixture(autouse=True)
def reset_bus():
    EventBus.reset_instance()
    yield
    EventBus.reset_instance()


@pytest.fixture
def bus():
    return EventBus.get_instance()


@pytest.fixture
def markets_config():
    return {
        "domestic": {
            "douyin": {
                "enabled": True,
                "platform": "douyin",
                "timezone": "Asia/Shanghai",
                "golden_hours": ["12:00-14:00", "19:00-22:00"],
                "max_daily_posts": 3,
                "min_interval_minutes": 120,
            },
            "xiaohongshu": {
                "enabled": True,
                "platform": "xiaohongshu",
                "timezone": "Asia/Shanghai",
                "golden_hours": ["07:00-09:00", "12:00-14:00", "20:00-22:00"],
                "max_daily_posts": 2,
                "min_interval_minutes": 180,
            },
        },
        "overseas": {
            "tiktok": {
                "enabled": True,
                "platform": "tiktok",
                "timezone": "America/Los_Angeles",
                "golden_hours": ["06:00-10:00", "19:00-23:00"],
                "max_daily_posts": 4,
                "min_interval_minutes": 60,
            },
            "youtube": {
                "enabled": True,
                "platform": "youtube_shorts",
                "timezone": "America/New_York",
                "golden_hours": ["15:00-17:00", "20:00-22:00"],
                "max_daily_posts": 3,
                "min_interval_minutes": 90,
            },
        },
    }


@pytest.fixture
def client():
    return MockPublishingClient()


@pytest.fixture
def agent(bus, markets_config, client):
    return ScheduleAgent(
        markets_config=markets_config,
        client=client,
        bus=bus,
    )


# ============== TimeWindow ==============

class TestTimeWindow:
    def test_parse_golden_hour_string(self):
        """解析 '12:00-14:00' → TimeWindow"""
        tw = TimeWindow.from_string("12:00-14:00")
        assert tw.start_hour == 12
        assert tw.start_minute == 0
        assert tw.end_hour == 14
        assert tw.end_minute == 0

    def test_parse_with_minutes(self):
        """解析 '19:30-22:15'"""
        tw = TimeWindow.from_string("19:30-22:15")
        assert tw.start_hour == 19
        assert tw.start_minute == 30
        assert tw.end_hour == 22
        assert tw.end_minute == 15

    def test_is_within(self):
        """判断时间是否在窗口内"""
        tw = TimeWindow.from_string("12:00-14:00")
        assert tw.is_within(12, 30)
        assert tw.is_within(13, 59)
        assert not tw.is_within(11, 59)
        assert not tw.is_within(14, 1)

    def test_is_within_boundary(self):
        """边界值：start 包含，end 不包含"""
        tw = TimeWindow.from_string("12:00-14:00")
        assert tw.is_within(12, 0)   # start 包含
        assert not tw.is_within(14, 0)  # end 不包含


# ============== ScheduleSlot ==============

class TestScheduleSlot:
    def test_slot_creation(self):
        slot = ScheduleSlot(
            topic_id="t1",
            platform="douyin",
            scheduled_time=datetime(2026, 7, 8, 12, 30, tzinfo=ZoneInfo("Asia/Shanghai")),
            video_path="/tmp/video.mp4",
        )
        assert slot.topic_id == "t1"
        assert slot.platform == "douyin"

    def test_slot_to_dict(self):
        slot = ScheduleSlot(
            topic_id="t1",
            platform="douyin",
            scheduled_time=datetime(2026, 7, 8, 12, 30, tzinfo=ZoneInfo("Asia/Shanghai")),
            video_path="/tmp/video.mp4",
        )
        d = slot.to_dict()
        assert d["topic_id"] == "t1"
        assert "scheduled_time" in d
        assert "2026-07-08" in d["scheduled_time"]


# ============== ScheduleTimeline ==============

class TestScheduleTimeline:
    def test_empty_timeline(self):
        tl = ScheduleTimeline()
        assert len(tl.get_slots_for_date(datetime(2026, 7, 8))) == 0

    def test_add_slot(self):
        tl = ScheduleTimeline()
        slot = ScheduleSlot(
            topic_id="t1",
            platform="douyin",
            scheduled_time=datetime(2026, 7, 8, 12, 0, tzinfo=ZoneInfo("Asia/Shanghai")),
            video_path="/tmp/v.mp4",
        )
        tl.add_slot(slot)
        assert len(tl.get_slots_for_date(datetime(2026, 7, 8))) == 1

    def test_count_by_platform(self):
        tl = ScheduleTimeline()
        for i in range(3):
            tl.add_slot(ScheduleSlot(
                topic_id=f"t{i}",
                platform="douyin",
                scheduled_time=datetime(2026, 7, 8, 12 + i, 0,
                                       tzinfo=ZoneInfo("Asia/Shanghai")),
                video_path=f"/tmp/v{i}.mp4",
            ))
        tl.add_slot(ScheduleSlot(
            topic_id="t_xhs",
            platform="xiaohongshu",
            scheduled_time=datetime(2026, 7, 8, 8, 0,
                                   tzinfo=ZoneInfo("Asia/Shanghai")),
            video_path="/tmp/vx.mp4",
        ))
        assert tl.count_by_platform("douyin", datetime(2026, 7, 8)) == 3
        assert tl.count_by_platform("xiaohongshu", datetime(2026, 7, 8)) == 1

    def test_last_slot_time(self):
        tl = ScheduleTimeline()
        t1 = datetime(2026, 7, 8, 12, 0, tzinfo=ZoneInfo("Asia/Shanghai"))
        t2 = datetime(2026, 7, 8, 19, 0, tzinfo=ZoneInfo("Asia/Shanghai"))
        tl.add_slot(ScheduleSlot("t1", "douyin", t1, "/tmp/1.mp4"))
        tl.add_slot(ScheduleSlot("t2", "douyin", t2, "/tmp/2.mp4"))
        assert tl.last_slot_time("douyin", datetime(2026, 7, 8)) == t2

    def test_last_slot_time_empty(self):
        tl = ScheduleTimeline()
        assert tl.last_slot_time("douyin", datetime(2026, 7, 8)) is None

    def test_has_topic_scheduled(self):
        tl = ScheduleTimeline()
        tl.add_slot(ScheduleSlot(
            "t1", "douyin",
            datetime(2026, 7, 8, 12, 0, tzinfo=ZoneInfo("Asia/Shanghai")),
            "/tmp/v.mp4",
        ))
        assert tl.has_topic_scheduled("t1")
        assert not tl.has_topic_scheduled("t2")


# ============== MockPublishingClient ==============

class TestMockPublishingClient:
    def test_publish_success(self):
        client = MockPublishingClient()
        result = client.publish({
            "platform": "douyin",
            "video_path": "/tmp/v.mp4",
            "scheduled_time": "2026-07-08T12:30:00+08:00",
        })
        assert result["success"]

    def test_publish_failure(self):
        client = MockPublishingClient(should_fail=True)
        result = client.publish({})
        assert not result["success"]


# ============== ScheduleAgent ==============

class TestScheduleAgent:
    def test_agent_id(self, agent):
        assert agent.agent_id == "schedule_agent"

    def test_subscribed_events(self, agent):
        assert EventType.PRODUCTION_COMPLETED in agent.subscribed_events

    def test_schedule_failed_event_type_exists(self):
        """SCHEDULE_FAILED 事件类型契约存在"""
        assert EventType.SCHEDULE_FAILED.value == "schedule_failed"

    def test_schedule_douyin_video(self, agent, bus):
        """抖音视频排期到 golden_hours"""
        results = []
        bus.subscribe("test", [EventType.CONTENT_PUBLISHED],
                      lambda e: results.append(e))

        agent.start()
        bus.publish(EventType.PRODUCTION_COMPLETED, {
            "topic_id": "t1",
            "keyword": "AI教程",
            "template": "AI工具教程_标准",
            "success": True,
            "output_path": "/tmp/v1.mp4",
            "duration": 30.0,
            "market": "cn",
            "platform": "douyin",
        }, source="produce_agent")

        assert len(results) == 1
        payload = results[0].payload
        assert payload["topic_id"] == "t1"
        assert payload["platform"] == "douyin"
        assert "scheduled_time" in payload
        # 排期应该在 golden_hours 内
        assert payload["scheduled_time"] is not None

    def test_schedule_xiaohongshu(self, agent, bus):
        """小红书排期"""
        results = []
        bus.subscribe("test", [EventType.CONTENT_PUBLISHED],
                      lambda e: results.append(e))

        agent.start()
        bus.publish(EventType.PRODUCTION_COMPLETED, {
            "topic_id": "t2",
            "keyword": "AI绘画",
            "template": "AI展示_标准",
            "success": True,
            "output_path": "/tmp/v2.mp4",
            "duration": 21.0,
            "market": "cn",
            "platform": "xiaohongshu",
        }, source="produce_agent")

        assert len(results) == 1
        assert results[0].payload["platform"] == "xiaohongshu"

    def test_schedule_overseas_tiktok(self, agent, bus):
        """海外 TikTok 排期（时区转换）"""
        results = []
        bus.subscribe("test", [EventType.CONTENT_PUBLISHED],
                      lambda e: results.append(e))

        agent.start()
        bus.publish(EventType.PRODUCTION_COMPLETED, {
            "topic_id": "t3",
            "keyword": "AI Tools",
            "template": "AI工具教程_标准",
            "success": True,
            "output_path": "/tmp/v3.mp4",
            "duration": 30.0,
            "market": "tiktok",
            "platform": "tiktok",
        }, source="produce_agent")

        assert len(results) == 1
        assert results[0].payload["platform"] == "tiktok"

    def test_failed_production_not_scheduled(self, agent, bus):
        """生成失败的视频不排期"""
        results = []
        bus.subscribe("test", [EventType.CONTENT_PUBLISHED],
                      lambda e: results.append(e))

        agent.start()
        bus.publish(EventType.PRODUCTION_COMPLETED, {
            "topic_id": "t_fail",
            "keyword": "失败视频",
            "success": False,
            "error": "render error",
            "output_path": "",
            "market": "cn",
            "platform": "douyin",
        }, source="produce_agent")

        assert len(results) == 0

    def test_daily_limit_cross_day_automatically(self, bus, markets_config):
        """每日上限 3 条，超出自动排到第二天"""
        # 抖音 max_daily_posts = 3
        agent = ScheduleAgent(markets_config=markets_config, bus=bus)
        results = []
        bus.subscribe("test", [EventType.CONTENT_PUBLISHED],
                      lambda e: results.append(e))

        agent.start()
        # 发布 4 个，第 4 个应自动排到下一天
        for i in range(4):
            bus.publish(EventType.PRODUCTION_COMPLETED, {
                "topic_id": f"t_limit_{i}",
                "keyword": f"AI视频{i}",
                "success": True,
                "output_path": f"/tmp/v{i}.mp4",
                "market": "cn",
                "platform": "douyin",
            })

        # 全部排期成功
        assert len(results) == 4
        # 检查不同天的分布：至少有一天最多3条
        from collections import Counter
        dates = Counter()
        for r in results:
            # 从 scheduled_time 提取日期
            st = r.payload.get("scheduled_time", "")
            if st:
                dates[st[:10]] += 1
        # 每天不超过 max_daily_posts=3
        assert max(dates.values()) <= 3

    def test_duplicate_topic_not_rescheduled(self, agent, bus):
        """同一选题不重复排期"""
        results = []
        bus.subscribe("test", [EventType.CONTENT_PUBLISHED],
                      lambda e: results.append(e))

        agent.start()
        bus.publish(EventType.PRODUCTION_COMPLETED, {
            "topic_id": "t_dup",
            "keyword": "重复选题",
            "success": True,
            "output_path": "/tmp/v.mp4",
            "market": "cn",
            "platform": "douyin",
        })
        bus.publish(EventType.PRODUCTION_COMPLETED, {
            "topic_id": "t_dup",
            "keyword": "重复选题",
            "success": True,
            "output_path": "/tmp/v.mp4",
            "market": "cn",
            "platform": "douyin",
        })

        assert len(results) == 1

    def test_unknown_platform_fails_closed(self, agent, bus):
        """未知平台不再静默回退 douyin，而是 fail-closed 发布 SCHEDULE_FAILED"""
        failed = []
        published = []
        bus.subscribe("test", [EventType.SCHEDULE_FAILED],
                      lambda e: failed.append(e))
        bus.subscribe("test", [EventType.CONTENT_PUBLISHED],
                      lambda e: published.append(e))

        agent.start()
        bus.publish(EventType.PRODUCTION_COMPLETED, {
            "topic_id": "t_unknown",
            "keyword": "未知平台",
            "success": True,
            "output_path": "/tmp/v.mp4",
            "market": "cn",
            "platform": "bilibili",  # 不在配置里
        })

        # 不应回退到抖音，而是明确失败
        assert len(failed) == 1
        assert failed[0].payload["platform"] == "bilibili"  # 保留原始平台，不篡改
        assert failed[0].payload["reason"] == "unknown_platform"
        assert len(published) == 0  # 不排期、不发布

    def test_no_available_slot_fails_closed(self, bus):
        """平台配置存在但无 golden_hours → 无可用时段 → fail-closed"""
        cfg = {
            "domestic": {
                "nopost": {
                    "enabled": True,
                    "platform": "nopost",
                    "timezone": "Asia/Shanghai",
                    # 故意缺失 golden_hours
                }
            },
            "overseas": {},
        }
        agent = ScheduleAgent(markets_config=cfg, bus=bus)
        failed = []
        published = []
        bus.subscribe("test", [EventType.SCHEDULE_FAILED],
                      lambda e: failed.append(e))
        bus.subscribe("test", [EventType.CONTENT_PUBLISHED],
                      lambda e: published.append(e))

        agent.start()
        bus.publish(EventType.PRODUCTION_COMPLETED, {
            "topic_id": "t_noslot",
            "keyword": "无时段",
            "success": True,
            "output_path": "/tmp/v.mp4",
            "market": "cn",
            "platform": "nopost",
        })

        assert len(failed) == 1
        assert failed[0].payload["reason"] == "no_available_slot"
        assert len(published) == 0


# ============== Integration ==============

class TestScheduleAgentIntegration:
    def test_full_pipeline_production_to_schedule(self, agent, bus):
        """完整流程: PRODUCTION_COMPLETED → 排期 → CONTENT_PUBLISHED"""
        received = []
        bus.subscribe("listener", [EventType.CONTENT_PUBLISHED],
                      lambda e: received.append(e))

        agent.start()
        bus.publish(EventType.PRODUCTION_COMPLETED, {
            "topic_id": "int1",
            "keyword": "AI教程",
            "template": "AI工具教程_标准",
            "success": True,
            "output_path": "/tmp/v.mp4",
            "duration": 30.0,
            "market": "cn",
            "platform": "douyin",
        })

        assert len(received) == 1
        payload = received[0].payload
        assert payload["topic_id"] == "int1"
        assert payload["platform"] == "douyin"
        assert "scheduled_time" in payload
        assert payload["video_path"] == "/tmp/v.mp4"


# ============== 海外嵌套 golden_hours (3b 修复) ==============

class TestOverseasNestedGoldenHours:
    """验证 ScheduleAgent 能按 market(region) 读取嵌套在
    markets[].golden_hours 下的目标时段, 而非只看平台顶层"""

    @staticmethod
    def _overseas_config():
        return {
            "domestic": {},
            "overseas": {
                "tiktok": {
                    "enabled": True,
                    "platform": "tiktok",
                    "timezone": "UTC",
                    "language": "en",
                    "max_daily_posts": 4,
                    "markets": [
                        {
                            "name": "us",
                            "timezone": "America/Los_Angeles",
                            "language": "en",
                            "golden_hours": ["06:00-10:00", "19:00-23:00"],
                        },
                        {
                            "name": "sea",
                            "timezone": "Asia/Jakarta",
                            "language": "id",
                            "golden_hours": ["11:00-13:00", "19:00-21:00"],
                        },
                    ],
                }
            },
        }

    def test_overseas_nested_golden_hours_schedules(self):
        bus = EventBus.get_instance()
        received, failed = [], []
        bus.subscribe("r", [EventType.CONTENT_PUBLISHED], lambda e: received.append(e))
        bus.subscribe("f", [EventType.SCHEDULE_FAILED], lambda e: failed.append(e))

        agent = ScheduleAgent(markets_config=self._overseas_config(),
                              client=MockPublishingClient(), bus=bus)
        agent.start()
        bus.publish(EventType.PRODUCTION_COMPLETED, {
            "topic_id": "os1", "keyword": "AI", "template": "T",
            "success": True, "output_path": "/tmp/v.mp4",
            "market": "us", "platform": "tiktok",
        })

        assert len(failed) == 0, f"不应排期失败: {failed}"
        assert len(received) == 1
        # 排期时间应在 us 子市场黄金时段(LA 时区)内
        st = datetime.fromisoformat(received[0].payload["scheduled_time"])
        assert st.tzinfo is not None
        # LA 时区下, 时段为 06-10 / 19-23
        la = st.astimezone(ZoneInfo("America/Los_Angeles"))
        hhmm = la.hour + la.minute / 60
        assert (6 <= hhmm <= 10) or (19 <= hhmm <= 23)

    def test_overseas_unknown_region_falls_back_to_union(self):
        """market 不匹配任何子市场时, 回退平台顶层(聚合了所有子市场时段) → 仍成功排期"""
        cfg = self._overseas_config()
        bus = EventBus.get_instance()
        received, failed = [], []
        bus.subscribe("r", [EventType.CONTENT_PUBLISHED], lambda e: received.append(e))
        bus.subscribe("f", [EventType.SCHEDULE_FAILED], lambda e: failed.append(e))

        agent = ScheduleAgent(markets_config=cfg,
                              client=MockPublishingClient(), bus=bus)
        agent.start()
        bus.publish(EventType.PRODUCTION_COMPLETED, {
            "topic_id": "os2", "keyword": "AI", "template": "T",
            "success": True, "output_path": "/tmp/v.mp4",
            "market": "eu", "platform": "tiktok",  # eu 不在子市场
        })
        # 顶层聚合了 us+sea 的黄金时段, 作为全局兜底 → 成功排期
        assert len(failed) == 0
        assert len(received) == 1
