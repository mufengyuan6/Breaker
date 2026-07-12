"""AssetLineage — 资产血缘溯源（Redis Hash 主存储，无 Redis 时内存 fallback）

Design_v2 §6.3: 每个生产步骤记录 input→output，30 天过期，
支持正向查询（get_by_task_id）和反向追溯（trace_output）。

Redis 结构: lineage:{task_id} → Hash[phase:step_name] → JSON(record)
"""
from __future__ import annotations

import json
import logging
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# fakeredis / redis 可选导入
try:
    import redis
    HAS_REDIS = True
except ImportError:
    HAS_REDIS = False
    redis = None  # type: ignore[assignment]


@dataclass
class LineageRecord:
    """单步血缘记录"""
    task_id: str
    phase: int
    step_name: str
    inputs: Dict[str, Any]          # 上游依赖
    output: str                      # 本步产出标识
    metadata: Dict[str, Any] = field(default_factory=dict)  # 模型/Prompt版本/耗时
    timestamp: datetime = field(default_factory=datetime.now)


class AssetLineage:
    """资产血缘溯源（Redis Hash，30 天 TTL）

    构造器注入 redis_client:
    - 开发/测试: fakeredis.FakeRedis()
    - 生产: redis.Redis(host=..., port=..., db=0)
    - 无注入: 内存 OrderedDict fallback（单进程可用，不持久化）
    """

    def __init__(self, redis_client=None):
        if redis_client is not None:
            self.redis = redis_client
            self._fallback = None
        else:
            # 内存 fallback：OrderedDict 模拟 Redis Hash
            self._fallback: Dict[str, OrderedDict] = {}
            self.redis = None
        self.ttl = timedelta(days=30)

    def record(
        self,
        task_id: str,
        phase: int,
        step_name: str,
        inputs: Dict[str, Any],
        output: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        """记录一步血缘

        Args:
            task_id: 生产任务 ID
            phase: 生产阶段 (1-4)
            step_name: 步骤名称
            inputs: 上游依赖（如 {"topic_id": "t_001", "script": "script.json"}）
            output: 本步产出标识
            metadata: 附加信息（模型名/Prompt版本/耗时/Token数）
        """
        r = LineageRecord(task_id, phase, step_name, inputs, output, metadata or {})
        data = json.dumps({
            "inputs": r.inputs,
            "output": r.output,
            "metadata": r.metadata,
            "timestamp": r.timestamp.isoformat(),
        }, ensure_ascii=False)

        if self.redis is not None:
            key = f"lineage:{task_id}"
            field = f"{phase}:{step_name}"
            self.redis.hset(key, field, data)
            self.redis.expire(key, int(self.ttl.total_seconds()))
            logger.debug(
                "lineage recorded: task=%s phase=%d step=%s", task_id, phase, step_name
            )
        else:
            # 内存 fallback
            if task_id not in self._fallback:
                self._fallback[task_id] = OrderedDict()
            self._fallback[task_id][f"{phase}:{step_name}"] = data

    def get_by_task_id(self, task_id: str) -> List[Dict[str, Any]]:
        """获取某任务完整血缘链，按 phase 排序"""
        records = []

        if self.redis is not None:
            key = f"lineage:{task_id}"
            raw = self.redis.hgetall(key)
            for field_bytes, value_bytes in raw.items():
                field_str = field_bytes.decode() if isinstance(field_bytes, bytes) else field_bytes
                value_str = value_bytes.decode() if isinstance(value_bytes, bytes) else value_bytes
                value_dict = json.loads(value_str)
                phase, step = field_str.split(":", 1)
                records.append({"phase": int(phase), "step": step, **value_dict})
        else:
            # 内存 fallback
            entries = self._fallback.get(task_id, {})
            for field_str, value_str in entries.items():
                value_dict = json.loads(value_str)
                phase, step = field_str.split(":", 1)
                records.append({"phase": int(phase), "step": step, **value_dict})

        records.sort(key=lambda r: r["phase"])
        return records

    def trace_output(self, output_ref: str) -> Optional[Dict[str, Any]]:
        """反向追溯：某个产出是从哪些输入来的？

        生产环境用 Redis SCAN，内存 fallback 遍历 dict。
        返回第一个匹配的 record，含 task_id。
        """
        if self.redis is not None:
            cursor, keys = 0, []
            while True:
                cursor, batch = self.redis.scan(cursor, match="lineage:*", count=100)
                keys.extend(batch)
                if cursor == 0:
                    break

            for key in keys:
                key_str = key.decode() if isinstance(key, bytes) else key
                for field_bytes, value_bytes in self.redis.hgetall(key).items():
                    value_str = value_bytes.decode() if isinstance(value_bytes, bytes) else value_bytes
                    record = json.loads(value_str)
                    if record.get("output") == output_ref:
                        return {"task_id": key_str.split(":", 1)[1], **record}
        else:
            # 内存 fallback
            for task_id, entries in self._fallback.items():
                for value_str in entries.values():
                    record = json.loads(value_str)
                    if record.get("output") == output_ref:
                        return {"task_id": task_id, **record}

        return None