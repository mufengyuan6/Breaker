"""HTTP 请求重试工具（grill-me G2）

真实外部 API 在限流/抖动时返回 429 / 5xx 是常态。本模块提供统一的:
- 指数退避（backoff_base * 2**(attempt-1)）
- 尊重响应头 Retry-After
- 仅对 retryable 错误重试（429/5xx）；4xx 等业务错误立即抛出，避免无谓重试

所有真实适配器（采集 / 翻译 / 发布）统一复用，避免各自造轮子。
"""
from __future__ import annotations

import asyncio
import logging
from typing import Awaitable, Callable, Optional

from app.overseas.http_client import APIRequestError

logger = logging.getLogger(__name__)


async def request_with_retry(
    call: Callable[[], Awaitable[dict]],
    *,
    max_retries: int = 3,
    backoff_base: float = 0.5,
    sleep: Optional[Callable[[float], Awaitable[None]]] = None,
) -> dict:
    """对可重入请求工厂做带退避的重试。

    Args:
        call: 无参工厂，每次调用返回一个 awaitable 请求。
              使用工厂而非直接传协程，是因为已 await 的协程不能二次复用。
        max_retries: 最大尝试次数（含首次）。
        backoff_base: 基础退避秒数。
        sleep: 异步 sleep（默认 asyncio.sleep；测试可注入 no-op 加速）。

    Raises:
        APIRequestError: 不可重试错误立即抛出；可重试错误在耗尽重试后抛出。
    """
    sleep_fn = sleep or asyncio.sleep
    last_exc: Optional[Exception] = None

    for attempt in range(1, max_retries + 1):
        try:
            return await call()
        except APIRequestError as e:
            last_exc = e
            if not getattr(e, "retryable", False):
                raise  # 不可重试（如 4xx）→ 立即抛出，不浪费时间
            if attempt >= max_retries:
                break
            delay = backoff_base * (2 ** (attempt - 1))
            retry_after = getattr(e, "retry_after", None)
            if retry_after is not None:
                delay = max(delay, float(retry_after))
            logger.warning(
                "HTTP request failed (attempt %d/%d, retryable): %s; backoff %.2fs",
                attempt, max_retries, e, delay,
            )
            await sleep_fn(delay)

    # 重试耗尽
    assert last_exc is not None
    raise last_exc
