"""Feature Flag — 信任等级 = 功能开关集合，Agent 不硬编码 if-else"""

from typing import Dict


class FeatureFlag:
    """功能开关系统
    
    信任等级 = 功能开关集合。Agent 决策点查 FLAGS 字典，不硬编码 if-else。
    新增功能只需在 FLAGS 里加一行，不改 Agent 代码。
    
    用法:
    flag = FeatureFlag(trust_level="L2")
    if flag.is_enabled("auto_publish"):
        await publish(video)
    """

    FLAGS = {
        # v2 已有
        "auto_publish":            {"L1": False, "L2": True,  "L3": True},
        "auto_next_topic":         {"L1": False, "L2": False, "L3": True},
        "skip_checkpoint_a":       {"L1": False, "L2": False, "L3": True},
        "skip_checkpoint_b":       {"L1": False, "L2": True,  "L3": True},
        "ab_test_auto_apply":      {"L1": False, "L2": False, "L3": True},
        "shadow_test_enabled":     {"L1": False, "L2": True,  "L3": True},
        "batch_production":        {"L1": True,  "L2": True,  "L3": True},
        "auto_maintain_style":     {"L1": False, "L2": False, "L3": True},
        # v3 新增
        "cost_aware_routing":      {"L1": False, "L2": True,  "L3": True},
        "llm_cache_enabled":       {"L1": True,  "L2": True,  "L3": True},
        "pre_llm_guard":           {"L1": True,  "L2": True,  "L3": True},
        "in_llm_guard":            {"L1": True,  "L2": True,  "L3": True},
        "trace_enabled":           {"L1": False, "L2": True,  "L3": True},
    }

    def __init__(self, trust_level: str = "L1"):
        self.trust_level = trust_level
        self._overrides: Dict[str, bool] = {}

    def is_enabled(self, flag_name: str) -> bool:
        """查询功能开关状态"""
        if flag_name in self._overrides:
            return self._overrides[flag_name]

        flag_def = self.FLAGS.get(flag_name)
        if flag_def is None:
            return False  # 未知开关默认关闭（fail-closed）

        return flag_def.get(self.trust_level, False)

    def set_override(self, flag_name: str, value: bool):
        """用户手动覆盖（L2 用户可覆盖部分开关）"""
        self._overrides[flag_name] = value

    def get_all_flags(self) -> Dict[str, bool]:
        """获取当前信任等级下所有开关状态"""
        return {name: self.is_enabled(name) for name in self.FLAGS}