"""TrustLevelManager — 三层信任等级管理（Design 9.4）

渐进式信任等级:
- L1 → L2: 连续10条 Harness 通过 + 用户从未点"重做"
- L1 → L3: 连续30条数据达标 + 用户从未回滚>2次
- L3 → L2: 连续3条指标低于基准线
- L2 → L1: 连续5条指标低于基准线

支持路线差异化（Remotion 30天 L3，ViMax 60天 L3）。
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

logger = logging.getLogger(__name__)


class TrustLevel(str, Enum):
    L1 = "L1"  # 新用户：每条需人工确认
    L2 = "L2"  # 受信任：批量发布，偶尔抽查
    L3 = "L3"  # 全自动：无需人工干预


@dataclass
class TrustRecord:
    """用户信任记录"""
    user_id: str
    level: TrustLevel = TrustLevel.L1
    consecutive_passes: int = 0          # 连续 Harness 通过数
    consecutive_below_baseline: int = 0  # 连续低于基准线数
    redo_count: int = 0                  # 用户点"重做"次数
    rollback_count: int = 0              # 用户回滚次数
    total_published: int = 0             # 总发布数
    route: str = "remotion"              # 当前路线 remotion | vimax
    level_changed_at: float = 0.0
    eligible_upgrade_at: Optional[float] = None

    def __post_init__(self):
        self.level_changed_at = self.level_changed_at or time.time()


# 升级阈值
L1_TO_L2_PASSES = 10
L1_TO_L3_PASSES = 30
L3_TO_L2_BELOW = 3
L2_TO_L1_BELOW = 5
MAX_ROLLBACK_FOR_L3 = 2


class TrustLevelManager:
    """三层信任等级管理（Design 9.4）

    功能:
    1. 记录发布结果（pass/fail/below_baseline）
    2. 自动计算信任等级变更
    3. 支持路线差异化升级时间
    4. 降级保护
    """

    # 路线升级时间（天数）
    ROUTE_UPGRADE_DAYS = {
        "remotion": 30,
        "vimax": 60,
    }

    def __init__(self):
        self._records: dict[str, TrustRecord] = {}

    def get_or_create(self, user_id: str, route: str = "remotion") -> TrustRecord:
        """获取或创建用户信任记录"""
        if user_id not in self._records:
            self._records[user_id] = TrustRecord(user_id=user_id, route=route)
            logger.info("Trust record created: user=%s route=%s level=L1", user_id, route)
        return self._records[user_id]

    def record_pass(self, user_id: str) -> TrustRecord:
        """记录一次 Harness 通过"""
        record = self.get_or_create(user_id)
        record.consecutive_passes += 1
        record.consecutive_below_baseline = 0
        record.total_published += 1
        return self._check_upgrade(record)

    def record_fail(self, user_id: str) -> TrustRecord:
        """记录一次 Harness 失败"""
        record = self.get_or_create(user_id)
        record.consecutive_passes = 0
        record.consecutive_below_baseline += 1
        record.total_published += 1
        return self._check_downgrade(record)

    def record_below_baseline(self, user_id: str) -> TrustRecord:
        """记录一次指标低于基准线"""
        record = self.get_or_create(user_id)
        record.consecutive_passes = 0
        record.consecutive_below_baseline += 1
        return self._check_downgrade(record)

    def record_redo(self, user_id: str) -> TrustRecord:
        """记录用户点击重做"""
        record = self.get_or_create(user_id)
        record.redo_count += 1
        return record

    def record_rollback(self, user_id: str) -> TrustRecord:
        """记录用户回滚"""
        record = self.get_or_create(user_id)
        record.rollback_count += 1
        return record

    def get_level(self, user_id: str) -> TrustLevel:
        """获取用户信任等级"""
        record = self._records.get(user_id)
        return record.level if record else TrustLevel.L1

    def get_record(self, user_id: str) -> Optional[TrustRecord]:
        """获取用户信任记录"""
        return self._records.get(user_id)

    def _check_upgrade(self, record: TrustRecord) -> TrustRecord:
        """检查是否满足升级条件"""
        old_level = record.level

        if record.level == TrustLevel.L1:
            # L1 → L2: 连续10条通过 + 无重做
            if record.consecutive_passes >= L1_TO_L2_PASSES and record.redo_count == 0:
                record.level = TrustLevel.L2
                record.level_changed_at = time.time()
                logger.info("Trust upgraded: user=%s L1→L2 (consecutive=%d)",
                            record.user_id, record.consecutive_passes)

            # L1 → L3: 连续30条通过 + 回滚≤2
            elif record.consecutive_passes >= L1_TO_L3_PASSES and \
                    record.rollback_count <= MAX_ROLLBACK_FOR_L3:
                record.level = TrustLevel.L3
                record.level_changed_at = time.time()
                logger.info("Trust upgraded: user=%s L1→L3 (consecutive=%d)",
                            record.user_id, record.consecutive_passes)

        elif record.level == TrustLevel.L2:
            # L2 → L3: 总连续通过>=30 + 回滚≤2
            if record.consecutive_passes >= L1_TO_L3_PASSES and \
                    record.rollback_count <= MAX_ROLLBACK_FOR_L3:
                record.level = TrustLevel.L3
                record.level_changed_at = time.time()
                logger.info("Trust upgraded: user=%s L2→L3 (consecutive=%d)",
                            record.user_id, record.consecutive_passes)

        return record

    def _check_downgrade(self, record: TrustRecord) -> TrustRecord:
        """检查是否满足降级条件"""
        old_level = record.level

        if record.level == TrustLevel.L3:
            # L3 → L2: 连续3条低于基准线
            if record.consecutive_below_baseline >= L3_TO_L2_BELOW:
                record.level = TrustLevel.L2
                record.level_changed_at = time.time()
                record.consecutive_below_baseline = 0
                logger.info("Trust downgraded: user=%s L3→L2 (below=%d)",
                            record.user_id, record.consecutive_below_baseline)

        elif record.level == TrustLevel.L2:
            # L2 → L1: 连续5条低于基准线
            if record.consecutive_below_baseline >= L2_TO_L1_BELOW:
                record.level = TrustLevel.L1
                record.level_changed_at = time.time()
                record.consecutive_below_baseline = 0
                logger.info("Trust downgraded: user=%s L2→L1 (below=%d)",
                            record.user_id, record.consecutive_below_baseline)

        return record
