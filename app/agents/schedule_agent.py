"""ScheduleAgent — 排期Agent（带约束排期 + 平台时段 + 海外时区）

核心逻辑:
1. 接收 PRODUCTION_COMPLETED 事件
2. 根据平台 + 时区计算下一个可用 golden_hour 槽位
3. 检查约束（每日上限 + 最少间隔 + 重复检测）
4. 排入时间线
5. 委托 PublishingClient 发布
6. 发出 CONTENT_PUBLISHED 事件
"""
from __future__ import annotations
import hashlib
import logging
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Optional, Protocol
from zoneinfo import ZoneInfo

from app.agents.base import BaseAgent
from app.event_bus import Event, EventType

logger = logging.getLogger(__name__)


# ============== 时间窗口 ==============

@dataclass
class TimeWindow:
    """黄金时段窗口"""
    start_hour: int
    start_minute: int
    end_hour: int
    end_minute: int

    @classmethod
    def from_string(cls, s: str) -> "TimeWindow":
        """从 'HH:MM-HH:MM' 字符串解析"""
        parts = s.split("-")
        start_parts = parts[0].strip().split(":")
        end_parts = parts[1].strip().split(":")
        return cls(
            start_hour=int(start_parts[0]),
            start_minute=int(start_parts[1]),
            end_hour=int(end_parts[0]),
            end_minute=int(end_parts[1]),
        )

    def is_within(self, hour: int, minute: int) -> bool:
        """判断时间是否在窗口内（左闭右开）"""
        start_mins = self.start_hour * 60 + self.start_minute
        end_mins = self.end_hour * 60 + self.end_minute
        current_mins = hour * 60 + minute
        return start_mins <= current_mins < end_mins

    def to_dict(self) -> dict:
        return {
            "start": f"{self.start_hour:02d}:{self.start_minute:02d}",
            "end": f"{self.end_hour:02d}:{self.end_minute:02d}",
        }


# ============== 排期槽位 ==============

@dataclass
class ScheduleSlot:
    """排期槽位"""
    topic_id: str
    platform: str
    scheduled_time: datetime
    video_path: str = ""
    keyword: str = ""
    template: str = ""

    def to_dict(self) -> dict:
        return {
            "topic_id": self.topic_id,
            "platform": self.platform,
            "scheduled_time": self.scheduled_time.isoformat(),
            "video_path": self.video_path,
            "keyword": self.keyword,
            "template": self.template,
        }


# ============== 排期时间线 ==============

class ScheduleTimeline:
    """排期时间线 — 管理所有已排期内容"""

    def __init__(self):
        self._slots: list[ScheduleSlot] = []

    def add_slot(self, slot: ScheduleSlot) -> None:
        self._slots.append(slot)

    def get_slots_for_date(self, date: datetime) -> list[ScheduleSlot]:
        """获取某天的所有排期"""
        return [
            s for s in self._slots
            if s.scheduled_time.date() == date.date()
        ]

    def count_by_platform(self, platform: str, date: datetime) -> int:
        """统计某天某平台的排期数"""
        return sum(
            1 for s in self._slots
            if s.platform == platform
            and s.scheduled_time.date() == date.date()
        )

    def last_slot_time(self, platform: str, date: datetime) -> Optional[datetime]:
        """获取某天某平台的最后一个排期时间"""
        platform_slots = [
            s for s in self._slots
            if s.platform == platform
            and s.scheduled_time.date() == date.date()
        ]
        if not platform_slots:
            return None
        return max(s.scheduled_time for s in platform_slots)

    def has_topic_scheduled(self, topic_id: str) -> bool:
        """检查选题是否已排期"""
        return any(s.topic_id == topic_id for s in self._slots)

    def reset(self) -> None:
        """清空所有排期（供 daemon 多周期运行时避免重复选题拦截）"""
        self._slots.clear()


# ============== 发布客户端协议 ==============

class PublishingClient(Protocol):
    """发布客户端接口"""
    def publish(self, params: dict) -> dict:
        ...


class MockPublishingClient:
    """Mock 发布客户端（带仿真互动指标，用于 dry-run 验证知识闭环）

    - 以 topic_id 为随机种子，保证同选题结果可复现
    - 以 topic_score 为质量偏置：高质量选题整体指标偏高，低质量偏低，
      让复盘→知识闭环在 mock 下也能跑出有意义的反馈，而非恒为 0 分
    - 返回结构刻意与真实发布器解耦（真实发布器只回 success + post_id，
      指标由后续数据采集步骤回填），此处仅为 dry-run 提供便利

    DEPRECATED (v6): 已由 PublishingClient 真实发布 API 替代
    （app/publishing/real_client.py）。仅保留供 dry-run/离线演示使用。
    """
    DEPRECATED = True

    def __init__(self, should_fail: bool = False):
        logger.warning("MockPublishingClient is DEPRECATED (v6): 生产发布应使用 RealPublishingClient")
        self.should_fail = should_fail

    def publish(self, params: dict) -> dict:
        if self.should_fail:
            return {"success": False, "error": "Mock publish failure"}

        topic_id = params.get("topic_id", "")
        topic_score = float(params.get("topic_score", 0.0) or 0.0)
        metrics = self._simulated_metrics(topic_id, topic_score)
        confidence = self._simulated_confidence(topic_id, topic_score)

        return {
            "success": True,
            "platform": params.get("platform", ""),
            "scheduled_time": params.get("scheduled_time", ""),
            "metrics": metrics,
            "search_data_confidence": confidence,
        }

    @staticmethod
    def _seed(topic_id: str) -> int:
        digest = hashlib.sha256(topic_id.encode("utf-8")).digest()
        return int.from_bytes(digest[:8], "big")

    def _simulated_metrics(self, topic_id: str, topic_score: float) -> dict:
        """生成与选题质量正相关的仿真互动指标

        每个指标按质量 q∈[0,1] 在「低质量区间」与「高质量区间」间插值，
        再在区间内随机取样，使好选题多落在合格/优秀段、差选题多落淘汰段。
        """
        rng = random.Random(self._seed(topic_id))
        q = max(0.0, min(1.0, topic_score))

        def pick(low_lo, low_hi, high_lo, high_hi,
                 decimals: int = 4, is_int: bool = False) -> float:
            lo = low_lo + (high_lo - low_lo) * q
            hi = low_hi + (high_hi - low_hi) * q
            val = rng.uniform(lo, hi)
            return int(round(val)) if is_int else round(val, decimals)

        return {
            # ── Tier1 核心 ──
            "completion_rate_5s": pick(0.10, 0.35, 0.45, 0.70),
            "save_rate": pick(0.005, 0.015, 0.030, 0.055),
            "longtail_72h": pick(1.00, 1.20, 1.40, 1.70),
            "follower_interaction_rate": pick(0.05, 0.12, 0.22, 0.32),
            # ── Tier2 重要 ──
            "avg_play_duration": pick(5, 12, 22, 32, decimals=2),
            "like_rate": pick(0.010, 0.025, 0.045, 0.065),
            "comment_rate": pick(0.002, 0.008, 0.012, 0.020),
            "share_rate": pick(0.001, 0.005, 0.008, 0.013),
            # ── Tier3 辅助（绝对值，按存在性打分）──
            "total_plays": pick(2000, 15000, 30000, 80000, is_int=True),
            "total_likes": pick(100, 800, 2000, 6000, is_int=True),
            "total_followers": pick(10, 200, 300, 900, is_int=True),
        }

    def _simulated_confidence(self, topic_id: str, topic_score: float) -> float:
        """搜索数据置信度：同样随质量偏置"""
        rng = random.Random(self._seed(topic_id) ^ 0x9E3779B9)
        q = max(0.0, min(1.0, topic_score))
        return round(rng.uniform(0.30 + 0.40 * q, 0.50 + 0.45 * q), 4)


# ============== ScheduleAgent ==============

class ScheduleAgent(BaseAgent):
    """排期Agent — 接收生产完成事件 → 排期 → 发布

    用法:
        agent = ScheduleAgent(markets_config=config, client=mock_client)
        agent.start()
    """

    agent_id = "schedule_agent"
    subscribed_events = [EventType.PRODUCTION_COMPLETED]

    def __init__(self, markets_config: dict,
                 client: Optional[PublishingClient] = None,
                 market_registry: Optional["MarketRegistry"] = None,
                 bus=None):
        super().__init__(bus=bus)
        self.markets_config = markets_config
        self.client = client or MockPublishingClient()
        self.timeline = ScheduleTimeline()
        # 市场码一致性与路由映射(默认内置注册表)
        from app.overseas.market_registry import MarketRegistry
        self.market_registry = market_registry or MarketRegistry()
        self._platform_configs = self._build_platform_index()

    def _build_platform_index(self) -> dict[str, dict]:
        """构建平台配置索引（domestic + overseas 统一索引）

        海外平台把 golden_hours 嵌套在 markets[].golden_hours 子市场下,
        此处把子市场挂到 _sub_markets, 并把所有子市场的黄金时段聚合到顶层
        (作为不指定 market 时的兜底), 供 _calculate_next_slot 按 region 选用。
        """
        index = {}
        for region_key in ("domestic", "overseas"):
            region = self.markets_config.get(region_key, {})
            for platform_key, platform_cfg in region.items():
                if not platform_cfg.get("enabled", True):
                    continue
                enriched = dict(platform_cfg)
                sub = platform_cfg.get("markets")
                if isinstance(sub, list):
                    enriched["_sub_markets"] = {
                        m["name"]: m
                        for m in sub
                        if isinstance(m, dict) and "name" in m
                    }
                    union_gh = []
                    for m in sub:
                        union_gh.extend(m.get("golden_hours", []))
                    if not enriched.get("golden_hours"):
                        enriched["golden_hours"] = union_gh
                index[platform_key] = enriched
        return index

    def handle_event(self, event: Event) -> None:
        """处理 PRODUCTION_COMPLETED 事件"""
        payload = event.payload
        topic_id = payload.get("topic_id", "")
        success = payload.get("success", False)
        platform = payload.get("platform", "douyin")
        market = payload.get("market", "cn")

        logger.info("ScheduleAgent received production: topic=%s, platform=%s",
                     topic_id, platform)

        # 生成失败的不排期
        if not success:
            logger.info("Production failed for %s, skipping schedule", topic_id)
            return

        # 重复选题检测
        if self.timeline.has_topic_scheduled(topic_id):
            logger.info("Topic %s already scheduled, skipping", topic_id)
            return

        # 获取平台配置 — fail-closed：未知平台直接拒绝，不再静默回退 douyin
        platform_cfg = self._platform_configs.get(platform)
        if platform_cfg is None:
            logger.error(
                "Unknown platform %s for topic %s, cannot schedule (fail-closed)",
                platform, topic_id,
            )
            self.publish(EventType.SCHEDULE_FAILED, {
                "topic_id": topic_id,
                "platform": platform,
                "market": market,
                "reason": "unknown_platform",
            })
            return

        # 计算排期时间(按 market 选用对应子市场的黄金时段/时区)
        # 先归一化区域码(别名→规范码), 避免两套码不一致导致子市场匹配失败
        norm_market = self.market_registry.normalize_region(market)
        scheduled_time = self._calculate_next_slot(platform, platform_cfg, norm_market)
        if scheduled_time is None:
            logger.error(
                "No available slot for topic %s on platform %s (fail-closed)",
                topic_id, platform,
            )
            self.publish(EventType.SCHEDULE_FAILED, {
                "topic_id": topic_id,
                "platform": platform,
                "market": market,
                "reason": "no_available_slot",
            })
            return

        # 创建排期槽位
        slot = ScheduleSlot(
            topic_id=topic_id,
            platform=platform,
            scheduled_time=scheduled_time,
            video_path=payload.get("output_path", ""),
            keyword=payload.get("keyword", ""),
            template=payload.get("template", ""),
        )
        self.timeline.add_slot(slot)

        # 委托发布客户端 — 透传选题质量分，供 Mock 发布器生成偏置指标
        publish_result = self.client.publish({
            "platform": platform,
            "video_path": slot.video_path,
            "scheduled_time": scheduled_time.isoformat(),
            "topic_id": topic_id,
            "topic_score": payload.get("S_topic", 0.0),
        })

        # 发布 CONTENT_PUBLISHED 事件 — 把仿真互动指标与选题分透传给复盘Agent，
        # 否则 ReviewAgent 读不到 metrics/topic_score，复盘恒为 0 分
        self.publish(EventType.CONTENT_PUBLISHED, {
            "topic_id": topic_id,
            "keyword": payload.get("keyword", ""),
            "template": payload.get("template", ""),
            "platform": platform,
            "market": market,
            "scheduled_time": scheduled_time.isoformat(),
            "video_path": payload.get("output_path", ""),
            "publish_success": publish_result.get("success", False),
            "topic_score": payload.get("S_topic", 0.0),
            "metrics": publish_result.get("metrics", {}),
            "search_data_confidence": publish_result.get("search_data_confidence", 0.0),
            "golden_hour": True,  # 排期槽位恒落在黄金时段内
        })

        logger.info("Scheduled: topic=%s, platform=%s, time=%s",
                     topic_id, platform, scheduled_time.isoformat())

    def _calculate_next_slot(
        self,
        platform: str,
        platform_cfg: dict,
        market: str = "cn",
    ) -> Optional[datetime]:
        """计算下一个可用排期槽位

        约束:
        1. 在 golden_hours 内
        2. 不超过每日上限
        3. 与同平台上一条间隔 >= min_interval_minutes

        海外市场按 market(region 码)选用对应子市场的时区与黄金时段;
        不匹配时回退平台顶层配置。
        """
        # 选用有效配置: 海外按 region 取子市场, 否则平台顶层
        eff = platform_cfg
        if market != "cn":
            sub = platform_cfg.get("_sub_markets", {})
            eff = sub.get(market, platform_cfg)
        tz_str = eff.get("timezone", platform_cfg.get("timezone", "Asia/Shanghai"))
        tz = ZoneInfo(tz_str)
        golden_hours = [
            TimeWindow.from_string(gh)
            for gh in eff.get("golden_hours", [])
        ]
        max_daily = platform_cfg.get("max_daily_posts", 3)
        min_interval = platform_cfg.get("min_interval_minutes", 120)

        # 从当前时间开始搜索（平台时区）
        now = datetime.now(tz)

        # 搜索最多 7 天
        for day_offset in range(8):
            candidate_date = now + timedelta(days=day_offset)
            candidate_date_naive = candidate_date.date()

            # 检查每日上限
            daily_count = self.timeline.count_by_platform(platform, candidate_date)
            if daily_count >= max_daily:
                continue

            # 获取当天最后排期时间
            last_time = self.timeline.last_slot_time(platform, candidate_date)

            # 遍历 golden_hours
            for window in golden_hours:
                # 构造候选时间
                start_dt = datetime(
                    candidate_date_naive.year,
                    candidate_date_naive.month,
                    candidate_date_naive.day,
                    window.start_hour,
                    window.start_minute,
                    tzinfo=tz,
                )

                # 如果是今天，起始时间不能早于现在
                if day_offset == 0 and start_dt < now:
                    # 从当前时间往后推 min_interval
                    earliest = now + timedelta(minutes=min_interval)
                    # 对齐到最近的分钟
                    start_dt = max(start_dt, earliest)

                # 确保与上一条间隔足够
                if last_time is not None:
                    min_start = last_time + timedelta(minutes=min_interval)
                    start_dt = max(start_dt, min_start)

                # 检查是否仍在窗口内
                end_dt = datetime(
                    candidate_date_naive.year,
                    candidate_date_naive.month,
                    candidate_date_naive.day,
                    window.end_hour,
                    window.end_minute,
                    tzinfo=tz,
                )

                if start_dt < end_dt:
                    return start_dt

        return None
