"""Overseas 子包 — 海外市场模块

功能:
- TikTokCollector / YouTubeShortsCollector — 海外数据采集
- MarketConfig — 市场配置（语言/时区/合规）
- Translation  — 多语言翻译
- Compliance   — 海外合规检查（中东着装/宗教/GDPR）
"""
from __future__ import annotations

from app.overseas.market_config import MarketConfig, Market, OverseasPlatformConfig
from app.overseas.collector_tiktok import TikTokCollector
from app.overseas.collector_youtube import YouTubeShortsCollector
from app.overseas.translation import TranslationLayer, TranslationProvider
from app.overseas.compliance import (
    ComplianceFilter,
    ComplianceResult,
    ComplianceViolation,
)

__all__ = [
    "MarketConfig",
    "Market",
    "OverseasPlatformConfig",
    "TikTokCollector",
    "YouTubeShortsCollector",
    "TranslationLayer",
    "TranslationProvider",
    "ComplianceFilter",
    "ComplianceResult",
    "ComplianceViolation",
]
