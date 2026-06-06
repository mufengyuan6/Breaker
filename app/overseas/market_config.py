"""海外市场配置 — 从 configs/markets.yaml 的 overseas 段加载

设计决策:
- MarketConfig 统一封装 tiktok / youtube 两个海外平台及其子市场(us/sea/india)
- 提供平台级与时区/语言/黄金时段/时长区间/AI 标识要求查询
- 与国内 markets 配置解耦, 便于后续扩展更多平台
- 测试可注入内联 dict, 不依赖真实 yaml
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Optional

import yaml


@dataclass
class Market:
    """子市场(如 tiktok 的 us / sea)"""

    name: str
    platform: str
    timezone: str
    language: str
    golden_hours: list = field(default_factory=list)
    enabled: bool = True


@dataclass
class OverseasPlatformConfig:
    """海外平台(tiktok / youtube_shorts)配置"""

    platform: str
    language: str
    timezone: str
    max_daily_posts: int
    content_duration_range: dict  # {"min_seconds": int, "max_seconds": int}
    ai_label_required: bool
    enabled: bool = False
    markets: list = field(default_factory=list)  # List[Market]


class MarketConfig:
    """海外市场配置入口"""

    def __init__(self, config: Optional[dict] = None):
        """config 为 markets.yaml 的 overseas 段(dict)"""
        config = config or {}
        self._platforms: dict[str, OverseasPlatformConfig] = {}
        for platform, pcfg in config.items():
            markets = []
            for m in pcfg.get("markets", []) or []:
                markets.append(
                    Market(
                        name=m.get("name", ""),
                        platform=platform,
                        timezone=m.get("timezone", pcfg.get("timezone", "UTC")),
                        language=m.get("language", pcfg.get("language", "en")),
                        golden_hours=list(m.get("golden_hours", [])),
                        enabled=True,
                    )
                )
            self._platforms[platform] = OverseasPlatformConfig(
                platform=platform,
                language=pcfg.get("language", "en"),
                timezone=pcfg.get("timezone", "UTC"),
                max_daily_posts=pcfg.get("max_daily_posts", 3),
                content_duration_range=pcfg.get(
                    "content_duration_range", {"min_seconds": 15, "max_seconds": 60}
                ),
                ai_label_required=pcfg.get("ai_label_required", True),
                enabled=pcfg.get("enabled", False),
                markets=markets,
            )

    # ─── 查询 ─────────────────────────────────────────────
    def get_platform(self, platform: str) -> Optional[OverseasPlatformConfig]:
        return self._platforms.get(platform)

    def get_market(self, platform: str, market: str) -> Optional[Market]:
        pcfg = self._platforms.get(platform)
        if not pcfg:
            return None
        for m in pcfg.markets:
            if m.name == market:
                return m
        return None

    def platforms(self) -> list[str]:
        return list(self._platforms.keys())

    def enabled_platforms(self) -> list[str]:
        return [p for p, c in self._platforms.items() if c.enabled]

    def golden_hours(self, platform: str, market: Optional[str] = None) -> list:
        if market:
            m = self.get_market(platform, market)
            if m and m.golden_hours:
                return list(m.golden_hours)
        pcfg = self._platforms.get(platform)
        if not pcfg:
            return []
        # 平台级黄金时段作为兜底(若子市场无定义)
        # markets.yaml 中平台级无 golden_hours, 取第一个子市场
        if pcfg.markets and pcfg.markets[0].golden_hours:
            return list(pcfg.markets[0].golden_hours)
        return []

    def language(self, platform: str, market: Optional[str] = None) -> str:
        if market:
            m = self.get_market(platform, market)
            if m:
                return m.language
        pcfg = self._platforms.get(platform)
        return pcfg.language if pcfg else "en"

    def timezone(self, platform: str, market: Optional[str] = None) -> str:
        if market:
            m = self.get_market(platform, market)
            if m:
                return m.timezone
        pcfg = self._platforms.get(platform)
        return pcfg.timezone if pcfg else "UTC"

    def content_duration_range(self, platform: str) -> dict:
        pcfg = self._platforms.get(platform)
        return pcfg.content_duration_range if pcfg else {"min_seconds": 15, "max_seconds": 60}

    def max_daily_posts(self, platform: str) -> int:
        pcfg = self._platforms.get(platform)
        return pcfg.max_daily_posts if pcfg else 3

    def ai_label_required(self, platform: str) -> bool:
        pcfg = self._platforms.get(platform)
        return pcfg.ai_label_required if pcfg else True

    @classmethod
    def from_yaml(cls, path: str) -> "MarketConfig":
        """从 markets.yaml 加载, 自动取 overseas 段"""
        with open(path, "r", encoding="utf-8") as f:
            full = yaml.safe_load(f)
        overseas = full.get("overseas", {})
        return cls(config=overseas)


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_MARKETS_YAML = os.path.join(PROJECT_ROOT, "configs", "markets.yaml")


def load_default() -> MarketConfig:
    """加载项目默认 markets.yaml 的海外配置"""
    return MarketConfig.from_yaml(DEFAULT_MARKETS_YAML)
