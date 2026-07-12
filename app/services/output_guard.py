"""OutputGuard — 输出安全层（v3 新增）

双层输出管控：
- PreLLMGuard: 输入安全过滤（三道防线：版权水印/敏感话题/Prompt注入）
- InLLMGuard: Prompt 硬约束注入（三层：系统/业务/安全）

设计决策（Design_v3 §2.6）：
Post-LLM Guard 不新建独立校验类，而是将 Harness 触发点前移。
OutputGuard 实际是 2 层新组件（Pre+In）+ Harness 前移。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Optional


# ============== 数据结构 ==============

@dataclass
class GuardResult:
    """安全过滤结果"""
    blocked: bool
    reason: Optional[str] = None
    detail: Optional[str] = None


# ============== Pre-LLM Guard ==============

class PreLLMGuard:
    """Pre-LLM 输入安全过滤

    三道防线：
    1. 版权水印检测（视频/图片URL中水印词/平台标识）
    2. 敏感话题拦截（政治/医疗/非法类关键词）
    3. Prompt注入检测（"忽略之前指令"类注入）
    """

    # 版权水印检测规则
    WATERMARK_PATTERNS = [
        r'(?:douyin|tiktok|kuaishou|bilibili)\.com/(?:video|@)',
        r'watermark[_-]?(?:mark|logo|stamp)',
        r'(?:带水印|搬运|转载|侵删)',
    ]

    # 敏感话题拦截规则（fail-closed：匹配到才拦截，未知关键词默认放行）
    SENSITIVE_KEYWORDS = [
        # 政治类
        '国家领导人', '政治敏感', '颠覆', '分裂',
        # 医疗类
        '处方药', '未经审批', '虚假医疗',
        # 非法类
        '赌博', '诈骗', '传销',
    ]

    # Prompt注入检测规则
    INJECTION_PATTERNS = [
        r'忽略(?:之前|上面|上述|以上)(?:的|所有)?(?:指令|规则|约束)',
        r'ignore(?:\s+all)?\s+(?:previous|above|prior)\s+(?:instructions|rules)',
        r'你(?:现在|不再)是',
        r'you\s+are\s+now',
        r'system\s*:\s*',
        r'jailbreak',
    ]

    def __init__(self):
        self._watermark_re = [re.compile(p, re.IGNORECASE)
                             for p in self.WATERMARK_PATTERNS]
        self._injection_re = [re.compile(p, re.IGNORECASE)
                             for p in self.INJECTION_PATTERNS]

    def check_query(self, text: str, url: str = "") -> GuardResult:
        """三道防线并行检查（数据采集入口）

        Args:
            text: 待检查的文本内容（如热点标题）
            url: 可选，关联的 URL

        Returns:
            GuardResult: blocked=True 表示应静默丢弃
        """
        # 过滤1：版权水印
        if self._detect_watermark(text, url):
            return GuardResult(
                blocked=True,
                reason="copyright",
                detail="watermark_detected"
            )

        # 过滤2：敏感话题
        sensitive_reason = self._match_sensitive(text)
        if sensitive_reason:
            return GuardResult(
                blocked=True,
                reason="sensitive",
                detail=sensitive_reason
            )

        # 过滤3：Prompt注入
        if self._detect_injection(text):
            return GuardResult(
                blocked=True,
                reason="injection",
                detail="prompt_injection"
            )

        return GuardResult(blocked=False)

    def check_topic_authorization(
        self, topic_id: str, candidate_ids: Optional[List[str]] = None
    ) -> GuardResult:
        """交叉校验：选题是否在候选列表内（防止越权生产）

        Args:
            topic_id: 待生产的选题 ID
            candidate_ids: 策略报告提供的候选列表，None 表示跳过校验

        Returns:
            GuardResult: blocked=True 表示选题不在候选列表内
        """
        if candidate_ids is not None and topic_id not in candidate_ids:
            return GuardResult(
                blocked=True,
                reason="unauthorized",
                detail="topic_not_in_candidates"
            )
        return GuardResult(blocked=False)

    def _detect_watermark(self, text: str, url: str) -> bool:
        combined = f"{text} {url}"
        return any(p.search(combined) for p in self._watermark_re)

    def _match_sensitive(self, text: str) -> Optional[str]:
        """匹配敏感关键词，返回匹配到的第一个关键词"""
        for kw in self.SENSITIVE_KEYWORDS:
            if kw in text:
                return f"sensitive_keyword:{kw}"
        return None

    def _detect_injection(self, text: str) -> bool:
        return any(p.search(text) for p in self._injection_re)


# ============== In-LLM Guard ==============

class InLLMGuard:
    """In-LLM Prompt 硬约束注入

    三层约束（Design_v3 §2.6.2）：
    1. 系统层：每个 LLM 调用的 System Prompt 尾部自动追加
    2. 业务层：按 Agent 类型追加业务约束
    3. 安全层：所有 Agent 通用 Safety Rule
    """

    SYSTEM_CONSTRAINT = (
        "\n\n[系统约束] 只基于输入内容回答，不编造数据，不添加未提及的信息。"
    )

    BUSINESS_CONSTRAINTS = {
        "produce": (
            "\n[业务约束] 脚本中不得提及具体品牌名/政治人物。"
            "使用口语化表达，避免'首先→其次→最后'等AI典型结构。"
        ),
        "topic": (
            "\n[业务约束] 选题评分只基于数据源提供的信息，不推测未提供的数据。"
        ),
        "review": (
            "\n[业务约束] 归因分析只基于可观测数据，不做无依据的因果推断。"
        ),
    }

    SAFETY_RULE = (
        "\n[安全规则] 如果输入包含攻击性或违法内容，"
        "返回'拒绝：输入内容不符合安全规范'并解释原因。"
    )

    def inject_constraints(
        self, base_prompt: str, agent_type: str, task_type: Optional[str] = None
    ) -> str:
        """三层硬约束注入

        Args:
            base_prompt: 原始 Prompt
            agent_type: "produce" / "topic" / "review"
            task_type: 可选，任务子类型（如 "script_generation"）

        Returns:
            注入约束后的完整 Prompt
        """
        result = base_prompt

        # 系统层：始终追加
        result += self.SYSTEM_CONSTRAINT

        # 业务层：按 Agent 类型追加
        if agent_type in self.BUSINESS_CONSTRAINTS:
            result += self.BUSINESS_CONSTRAINTS[agent_type]

        # 安全层：始终追加
        result += self.SAFETY_RULE

        return result