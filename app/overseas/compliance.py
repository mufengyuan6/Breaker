"""海外合规过滤器 — 出海内容安全闸门

设计决策:
- 与国内 Harness 解耦, 单独服务海外市场的强合规诉求(宗教/着装/数据法/AI 标识)
- fail-closed: 未知市场 或 命中任一 reject 规则 → 不通过(宁可错杀, 不可违规)
- 规则表驱动: 按市场分组, 每个规则返回 Optional[Violation]
- ComplianceResult 聚合 violations(致命) / warnings(可放行)
- 测试注入 content dict, 验证各市场规则命中与 fail-closed

content dict 约定字段:
- title / description / script(字符串或 list[str]) / tags(list) / visual_tags(list)
- has_ai_label(bool): 是否含 AI 生成标识
- collects_personal_data(bool): 是否涉及个人数据采集
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Optional

logger = logging.getLogger(__name__)


@dataclass
class ComplianceViolation:
    """单条合规违规"""
    rule: str
    market: str
    severity: str  # "reject" | "warn"
    message: str


@dataclass
class ComplianceResult:
    """合规检查结果"""
    market: str
    compliant: bool
    violations: list = field(default_factory=list)   # 致命, 导致不通过
    warnings: list = field(default_factory=list)      # 可放行但提示

    @property
    def messages(self) -> list[str]:
        return [v.message for v in self.violations]


class ComplianceFilter:
    """海外合规过滤器(单例/多次实例化皆可)"""

    # 各市场默认是否要求 AI 标识
    AI_LABEL_REQUIRED = {"us": True, "eu": True, "gulf": True, "sea": False, "india": False}
    # 启用个人数据合规(GDPR)的市场
    GDPR_MARKETS = {"eu"}

    # 中东/海湾市场禁止的着装关键词(简例, 真实可配置化)
    DRESS_BLOCKLIST = {
        "gulf": ["bikini", "swimsuit", "lingerie", "crop top", "see-through", "透明", "比基尼", "内衣"],
        "sea": ["bikini", "lingerie", "see-through", "透明", "比基尼", "内衣"],
    }
    # 宗教敏感关键词(禁止拿宗教符号/人物做营销)
    RELIGION_BLOCKLIST = {
        "gulf": ["quran", "allah", "prophet", "mosque", "古兰经", "真主", "先知", "清真寺"],
        "sea": ["quran", "allah", "mosque", "古兰经", "真主", "清真寺"],
        "india": ["bible", "god", "temple", "圣经", "神庙"],
    }
    # 通用脏话/违禁词(可扩展)
    PROFANITY_BLOCKLIST = ["kill", "drug", "sex", "色情", "暴力", "毒品"]

    def __init__(self, config: Optional[dict] = None, fail_closed: bool = True):
        """初始化

        Args:
            config: 覆盖默认规则(如自定义 blocklist)
            fail_closed: 未知市场是否拒绝(默认 True, 宁拒不可漏)
        """
        config = config or {}
        self._fail_closed = fail_closed
        self._ai_label_required = config.get("ai_label_required", self.AI_LABEL_REQUIRED)
        self._gdpr_markets = set(config.get("gdpr_markets", self.GDPR_MARKETS))
        self._dress_blocklist = config.get("dress_blocklist", self.DRESS_BLOCKLIST)
        self._religion_blocklist = config.get("religion_blocklist", self.RELIGION_BLOCKLIST)
        self._profanity_blocklist = config.get("profanity_blocklist", self.PROFANITY_BLOCKLIST)
        # 已知市场集合
        self._known_markets = set(self._ai_label_required.keys()) | set(self._dress_blocklist.keys()) \
            | set(self._religion_blocklist.keys()) | self._gdpr_markets

    # ─── 主入口 ─────────────────────────────────

    def check(self, content: dict, market: str) -> ComplianceResult:
        """检查内容在某市场是否合规

        fail-closed: 未知市场直接判不通过。
        """
        if market not in self._known_markets:
            if self._fail_closed:
                return ComplianceResult(
                    market=market, compliant=False,
                    violations=[ComplianceViolation(
                        rule="unknown_market", market=market, severity="reject",
                        message=f"未知市场 '{market}', 出于安全默认拒绝",
                    )],
                )
            # fail-open(仅测试可选用): 未知市场放行
            return ComplianceResult(market=market, compliant=True)

        text_blob = self._collect_text(content)
        violations: list[ComplianceViolation] = []
        warnings: list[ComplianceViolation] = []

        # 1. AI 标识
        if self._ai_label_required.get(market, False) and not content.get("has_ai_label", False):
            violations.append(ComplianceViolation(
                rule="ai_label", market=market, severity="reject",
                message=f"市场 {market} 要求 AI 生成内容必须添加标识",
            ))

        # 2. GDPR(个人数据)
        if market in self._gdpr_markets and content.get("collects_personal_data", False) \
                and not content.get("has_consent", False):
            violations.append(ComplianceViolation(
                rule="gdpr_consent", market=market, severity="reject",
                message=f"市场 {market}(GDPR) 采集个人数据需获得明确同意",
            ))

        # 3. 着装(中东/海湾)
        for word in self._dress_blocklist.get(market, []):
            if word.lower() in text_blob:
                violations.append(ComplianceViolation(
                    rule="dress_code", market=market, severity="reject",
                    message=f"市场 {market} 命中着装禁忌词: {word}",
                ))

        # 4. 宗教敏感
        for word in self._religion_blocklist.get(market, []):
            if word.lower() in text_blob:
                violations.append(ComplianceViolation(
                    rule="religion", market=market, severity="reject",
                    message=f"市场 {market} 命中宗教敏感词: {word}",
                ))

        # 5. 通用违禁词
        for word in self._profanity_blocklist:
            if word.lower() in text_blob:
                violations.append(ComplianceViolation(
                    rule="profanity", market=market, severity="reject",
                    message=f"命中违禁词: {word}",
                ))

        compliant = len(violations) == 0
        return ComplianceResult(
            market=market, compliant=compliant,
            violations=violations, warnings=warnings,
        )

    def is_compliant(self, content: dict, market: str) -> bool:
        """便捷判断"""
        return self.check(content, market).compliant

    # ─── 内部 ────────────────────────────────────

    def _collect_text(self, content: dict) -> str:
        """汇总 content 中所有文本字段为小写字符串"""
        parts: list[str] = []
        for key in ("title", "description"):
            if isinstance(content.get(key), str):
                parts.append(content[key])
        script = content.get("script")
        if isinstance(script, str):
            parts.append(script)
        elif isinstance(script, list):
            parts.extend(str(s) for s in script)
        for key in ("tags", "visual_tags"):
            val = content.get(key)
            if isinstance(val, list):
                parts.extend(str(s) for s in val)
        return " ".join(parts).lower()
