"""CopyComplianceGuard — 文案/图文合规闸（fail-closed）

与 Harness L3 去 AI 味双轨：
- L3 管「像不像机器」（不阻断）
- L3b 本模块管「发不发得出」（可阻断）

配置：configs/compliance_lexicon.yaml
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# 内置最小词库（配置缺失时仍 fail-closed，但可用内置做检测）
_BUILTIN_CATEGORIES: Dict[str, List[str]] = {
    "ad_absolute": ["国家级", "世界级", "绝对有效", "第一品牌"],
    "medical_beauty": ["包治", "根治", "永久消除"],
    "finance_promise": ["稳赚", "保本", "日入过万"],
    "platform_sensitive": [],
    "competitor_attack": [],
}

_BUILTIN_PLATFORMS: Dict[str, Dict[str, Any]] = {
    "xiaohongshu": {
        "max_title_chars": 20,
        "max_body_chars": 1000,
        "require_no_external_contact": True,
    },
    "douyin": {
        "max_title_chars": 30,
        "max_body_chars": 500,
    },
}

_HIGH_SEVERITY = {"medical_beauty", "finance_promise", "lexicon_missing"}


class CopyComplianceGuard:
    """fail-closed 合规闸"""

    def __init__(self, lexicon_path: Optional[str] = None, lexicon: Optional[dict] = None):
        self.lexicon: Optional[dict] = lexicon
        self.lexicon_loaded = False
        self.lexicon_path = lexicon_path or "configs/compliance_lexicon.yaml"
        if lexicon is not None:
            self.lexicon_loaded = True
        else:
            self._try_load(self.lexicon_path)

    def _try_load(self, path: str) -> None:
        p = Path(path)
        if not p.is_file():
            logger.warning("compliance lexicon missing: %s (fail-closed)", path)
            self.lexicon = None
            self.lexicon_loaded = False
            return
        try:
            import yaml  # type: ignore
            data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
            self.lexicon = data
            self.lexicon_loaded = True
        except Exception as e:
            logger.error("compliance lexicon load failed: %s", e)
            self.lexicon = None
            self.lexicon_loaded = False

    def _categories(self) -> Dict[str, List[str]]:
        if self.lexicon and "categories" in self.lexicon:
            return self.lexicon["categories"] or {}
        return _BUILTIN_CATEGORIES

    def _platform_limits(self, platform: str) -> Dict[str, Any]:
        if self.lexicon and "platforms" in self.lexicon:
            return (self.lexicon["platforms"] or {}).get(platform, {})
        return _BUILTIN_PLATFORMS.get(platform, {})

    def _severity(self, category: str) -> str:
        return "high" if category in _HIGH_SEVERITY else "medium"

    def check(
        self,
        text: str,
        platform: str = "xiaohongshu",
        stage: str = "post_generate",
        title: str = "",
    ) -> Dict[str, Any]:
        """
        返回:
          pass, hits, block_skip, allow_rewrite, require_manual_ack, stage
        """
        # 词库完全未加载且无内置 → 严格 fail-closed
        # 设计：文件缺失时仍用内置词表检测，但标记 lexicon_file_missing
        hits: List[Dict[str, Any]] = []
        require_manual_ack = False

        if not self.lexicon_loaded:
            # 配置损坏/缺失：不允许「静默通过」——若无命中词也要人工确认才能自动发布
            require_manual_ack = True
            hits.append({
                "category": "lexicon_missing",
                "term": "",
                "severity": "high",
                "message": "词库未加载，拒绝自动通过",
            })

        full = f"{title}\n{text}" if title else (text or "")
        for cat, terms in self._categories().items():
            for t in terms or []:
                if t and t in full:
                    hits.append({
                        "category": cat,
                        "term": t,
                        "severity": self._severity(cat),
                        "message": f"命中违禁词: {t}",
                    })

        limits = self._platform_limits(platform)
        max_title = limits.get("max_title_chars")
        max_body = limits.get("max_body_chars")
        if max_title is not None and title and len(title) > int(max_title):
            hits.append({
                "category": "platform_limit",
                "term": "title_length",
                "severity": "medium",
                "message": f"标题超限 {len(title)}/{max_title}",
            })
        body = text or ""
        if max_body is not None and len(body) > int(max_body):
            hits.append({
                "category": "platform_limit",
                "term": "body_length",
                "severity": "medium",
                "message": f"正文超限 {len(body)}/{max_body}",
            })

        if limits.get("require_no_external_contact"):
            for marker in ("微信", "vx", "VX", "加我", "私信联系"):
                if marker in full:
                    hits.append({
                        "category": "platform_sensitive",
                        "term": marker,
                        "severity": "medium",
                        "message": f"疑似站外导流: {marker}",
                    })

        # lexicon_missing 单独：有人工确认路径
        real_hits = [h for h in hits if h["category"] != "lexicon_missing"]
        high = any(h.get("severity") == "high" and h["category"] != "lexicon_missing" for h in hits)
        # 仅 lexicon_missing 时 pass=False 但 block_skip=True（禁止跳过）直到人工 ack
        only_lexicon = bool(hits) and not real_hits

        passed = len(hits) == 0
        return {
            "pass": passed,
            "hits": hits,
            "block_skip": high or only_lexicon or require_manual_ack,
            "allow_rewrite": (not high) and len(real_hits) > 0,
            "require_manual_ack": require_manual_ack,
            "stage": stage,
            "platform": platform,
        }

    def assert_pass_or_raise(self, result: Dict[str, Any]) -> None:
        if result.get("pass"):
            return
        if result.get("block_skip"):
            raise ComplianceBlockedError(result.get("hits", []))


class ComplianceBlockedError(Exception):
    def __init__(self, hits: List[Dict[str, Any]]):
        self.hits = hits
        super().__init__(f"compliance_blocked: {hits}")
