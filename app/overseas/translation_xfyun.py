"""翻译层真实适配器 — 讯飞云(xf-yun)OpenAI 兼容接口

设计决策:
- 实现 TranslationProvider 协议, 可直接注入现有 TranslationLayer(零改动).
- 走 OpenAI 兼容 /chat/completions, 模型 astron-code-latest(按项目 LLM 偏好).
- 复用 HTTPTransport 抽象(可注入 FakeTransport 测试, 真实 UrllibTransport 部署).
- fail-closed: 缺失 api_key 抛 ConfigurationError, 不返回原文伪装成功.
- 重试: 默认 3 次, 间隔递增; _sleep 可注入(测试不真睡).
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
from typing import Awaitable, Callable, Optional

from app.overseas.http_client import (
    APIRequestError,
    ConfigurationError,
    HTTPTransport,
    UrllibTransport,
)

logger = logging.getLogger(__name__)

# 项目统一 LLM 配置(见 user memory)
DEFAULT_API_URL = "https://maas-coding-api.cn-huabei-1.xf-yun.com/v2"
DEFAULT_MODEL = "astron-code-latest"

SYSTEM_TRANSLATE = (
    "You are a professional translator. Translate the user's text into the "
    "target language. Output ONLY the translated text, no explanations, no "
    "quotes. Preserve formatting."
)
SYSTEM_DETECT = (
    "You are a language detector. Reply with ONLY the ISO 639-1 language code "
    "(e.g. zh, en, ja, ar, es) of the given text. No explanations."
)


class XfYunTranslationProvider:
    """基于讯飞云 OpenAI 兼容接口的翻译 Provider"""

    def __init__(
        self,
        config: Optional[dict] = None,
        transport: Optional[HTTPTransport] = None,
        max_retries: int = 3,
        backoff_base: float = 0.5,
        async_sleep: Optional[Callable[[float], "Awaitable"]] = None,
        use_default_key: bool = True,
    ):
        cfg = config or {}
        # 允许通过 config 覆盖; 默认使用项目统一 key（从环境变量读取，支持测试 monkeypatch）
        _default_env = os.environ.get("BREAKER_XF_YUN_API_KEY", "") if use_default_key else ""
        self.api_key = cfg.get("api_key") or _default_env
        self.api_url = (cfg.get("api_url") or DEFAULT_API_URL).rstrip("/")
        self.model = cfg.get("model") or DEFAULT_MODEL
        self.max_retries = cfg.get("max_retries", max_retries)
        self.backoff_base = float(cfg.get("backoff_base", backoff_base))
        self._async_sleep = async_sleep  # 测试可注入 no-op；默认 asyncio.sleep
        if not self.api_key:
            raise ConfigurationError(
                "xf-yun 翻译缺失 api_key 且未启用默认 key (fail-closed)"
            )
        self.transport = transport or UrllibTransport(
            timeout=cfg.get("timeout", 15.0)
        )

    # ── 协议方法 ──

    def translate(self, text: str, target_lang: str, source_lang: str = "auto") -> str:
        user = (
            f"Translate the following text from {source_lang} to {target_lang}:\n\n"
            f"{text}"
        )
        content = self._chat(SYSTEM_TRANSLATE, user)
        return content.strip()

    def detect_language(self, text: str) -> str:
        content = self._chat(SYSTEM_DETECT, text)
        # 取首个单词/码(模型可能偶发附说明)
        token = content.strip().split()[0] if content.strip() else "auto"
        return token.lower()

    # ── 内部: 带重试的 chat 调用 ──

    def _chat(self, system: str, user: str) -> str:
        from app.overseas.retry import request_with_retry

        url = self.api_url + "/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0.1,
            "stream": False,
        }
        resp = self._run_coro(
            request_with_retry(
                lambda: self.transport.request("POST", url, headers=headers, json=body),
                max_retries=self.max_retries,
                backoff_base=self.backoff_base,
                sleep=self._async_sleep,
            )
        )
        return self._extract_content(resp)

    @staticmethod
    def _extract_content(resp: dict) -> str:
        try:
            return resp["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as e:
            raise APIRequestError(f"xf-yun 响应结构异常: {e} -> {resp}") from e

    @staticmethod
    def _run_coro(coro):
        """在同步上下文运行传输层协程(翻译层是同步协议)

        兼容 Python 3.13：主线程无事件循环时新建；已存在运行中的循环时，
        在独立线程跑新事件循环，避免 'event loop is already running'。
        """
        try:
            loop = asyncio.get_event_loop()
            if loop.is_closed():
                raise RuntimeError("loop closed")
            if loop.is_running():
                import concurrent.futures
                with concurrent.futures.ThreadPoolExecutor(1) as ex:
                    return ex.submit(
                        lambda: asyncio.new_event_loop().run_until_complete(coro)
                    ).result()
            return loop.run_until_complete(coro)
        except RuntimeError:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            return loop.run_until_complete(coro)
