"""市场码一致性与路由映射层

grill-me 发现的设计缺口: 链路用区域码(us/sea/india), 合规层默认带 gulf/eu
等, 两套码不统一 → 合规校验可能命错市场。

本模块作为唯一映射源:
- normalize_region: 别名归一(USA→us, southeast_asia→sea ...)
- to_compliance_market: 区域码 → 合规市场码
- is_known_region: 校验区域是否在已知集合(供 fail-closed 拒绝未知区域)
- 可注入 markets.yaml 子市场, 自动扩展 known_regions
"""
from __future__ import annotations

import logging
from typing import Optional

logger = logging.getLogger(__name__)

DEFAULT_REGION_ALIASES = {
    "america": "us", "usa": "us", "united_states": "us", "us": "us",
    "southeast_asia": "sea", "sea": "sea",
    "india": "india", "in": "india",
    "gulf": "gulf", "middle_east": "gulf",
    "eu": "eu", "europe": "eu",
    "cn": "cn", "china": "cn",
}

REGION_TO_COMPLIANCE = {
    "us": "us", "sea": "sea", "india": "india",
    "gulf": "gulf", "eu": "eu", "cn": "cn",
}


class MarketRegistry:
    """市场码路由映射(可注入配置扩展)"""

    def __init__(self, config: Optional[dict] = None):
        cfg = config or {}
        self.aliases = {**DEFAULT_REGION_ALIASES, **(cfg.get("region_aliases", {}) or {})}
        self.region_to_compliance = {
            **REGION_TO_COMPLIANCE,
            **(cfg.get("region_to_compliance", {}) or {}),
        }
        # 已知区域集合(去重后的别名值)
        self.known_regions = set(self.aliases.values())
        # 可选: 从 markets 配置注入的子市场名, 纳入已知区域
        for sub in (cfg.get("sub_markets") or []):
            self.known_regions.add(sub)

    def normalize_region(self, region: str) -> str:
        """别名归一; 空值回退 cn; 未知值原样返回(交由 is_known_region 判定)"""
        if not region:
            return "cn"
        r = str(region).strip().lower()
        return self.aliases.get(r, r)

    def to_compliance_market(self, region: str) -> str:
        """区域码 → 合规市场码(未知则原样)"""
        norm = self.normalize_region(region)
        return self.region_to_compliance.get(norm, norm)

    def is_known_region(self, region: str) -> bool:
        return self.normalize_region(region) in self.known_regions


def build_registry_from_markets(markets_config: dict) -> MarketRegistry:
    """从 markets.yaml 构建注册表(注入所有子市场名为已知区域)"""
    sub_markets = []
    for region_key in ("domestic", "overseas"):
        region = (markets_config or {}).get(region_key, {})
        for plat_cfg in region.values():
            for m in plat_cfg.get("markets", []) or []:
                if isinstance(m, dict) and m.get("name"):
                    sub_markets.append(m["name"])
    return MarketRegistry(config={"sub_markets": sub_markets})
