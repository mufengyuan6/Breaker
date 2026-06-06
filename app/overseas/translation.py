"""多语言翻译层 — 出海内容本地化

设计决策:
- TranslationProvider 协议: 真实翻译服务(DeepL/Google/自研 LLM)的薄接口
- TranslationLayer: 业务封装, 注入 provider; 无 provider 时返回原文(降级, 仅 logging)
- 提供 translate / translate_batch / detect_language / translate_topic / localize_script
  覆盖话题名/描述、脚本多行、批量文本
- 测试注入内存 MockProvider, 断言调用次数与参数
"""
from __future__ import annotations

import logging
from typing import Optional, Protocol, runtime_checkable

logger = logging.getLogger(__name__)


@runtime_checkable
class TranslationProvider(Protocol):
    """翻译服务提供方协议"""

    def translate(self, text: str, target_lang: str, source_lang: str = "auto") -> str:
        ...

    def detect_language(self, text: str) -> str:
        ...


class TranslationLayer:
    """多语言翻译层

    将中文选题/脚本翻译为目标海外市场语言(en/ar/ja 等)。
    """

    # 话题类文案需要翻译的字段
    TOPIC_TEXT_FIELDS = ("name", "description", "title")
    # 脚本类文案的字段(值为字符串列表)
    SCRIPT_LINE_FIELD = "lines"

    def __init__(
        self,
        provider: Optional[TranslationProvider] = None,
        config: Optional[dict] = None,
    ):
        """初始化

        Args:
            provider: 翻译服务提供方(测试注入 MockProvider)
            config: 配置(target_lang 默认等)
        """
        self._provider = provider
        self._config = config or {}

    # ─── 基础翻译 ─────────────────────────────────

    def translate(
        self,
        text: str,
        target_lang: str,
        source_lang: str = "auto",
    ) -> str:
        """翻译单段文本

        无 provider 时返回原文(降级)。
        """
        if self._provider is None:
            logger.warning("No translation provider, returning source text")
            return text
        return self._provider.translate(text, target_lang, source_lang)

    def translate_batch(
        self,
        texts: list[str],
        target_lang: str,
        source_lang: str = "auto",
    ) -> list[str]:
        """批量翻译

        逐条调用 provider.translate; 任一条失败保留原文并继续。
        """
        if self._provider is None:
            return list(texts)
        out = []
        for t in texts:
            try:
                out.append(self._provider.translate(t, target_lang, source_lang))
            except Exception as e:
                logger.error("translate_batch item failed: %s", e)
                out.append(t)
        return out

    def detect_language(self, text: str) -> str:
        """检测语言; 无 provider 返回 'auto'"""
        if self._provider is None:
            return "auto"
        return self._provider.detect_language(text)

    # ─── 业务封装 ─────────────────────────────────

    def translate_topic(self, topic: dict, target_lang: str) -> dict:
        """翻译话题里的文本字段(name/description/title), 返回新 dict

        非文本字段原样保留。
        """
        result = dict(topic)
        for field in self.TOPIC_TEXT_FIELDS:
            if field in result and isinstance(result[field], str):
                result[field] = self.translate(result[field], target_lang)
        return result

    def localize_script(self, script: dict, target_lang: str) -> dict:
        """翻译脚本的多行文本(script["lines"] 为字符串列表)

        返回新 dict, 其余字段保留。
        """
        result = dict(script)
        lines = script.get(self.SCRIPT_LINE_FIELD)
        if isinstance(lines, list):
            result[self.SCRIPT_LINE_FIELD] = self.translate_batch(
                [str(x) for x in lines], target_lang,
            )
        return result
