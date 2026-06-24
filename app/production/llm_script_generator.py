"""LLM 脚本生成器 — 使用讯飞 LLM API 生成短视频脚本和钩子

替代 MockScriptGenerator，通过 OpenAI 兼容接口调用讯飞模型。
支持:
- generate_script: 根据选题关键词生成完整短视频脚本
- generate_hook: 根据脚本内容生成 3 秒钩子文案

设计决策:
- 使用用户偏好的讯飞 API（astron-code-latest）
- OpenAI 兼容接口，零额外依赖
- fail-closed: 缺 api_key 抛异常
- 重试: API 不稳定时自动重试（最多 3 次，间隔递增）
"""
from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Optional

logger = logging.getLogger(__name__)


class ScriptGenError(Exception):
    """脚本生成失败"""


class ScriptGenConfigError(ScriptGenError):
    """配置缺失（fail-closed）"""


class LLMScriptGenerator:
    """LLM 驱动的短视频脚本生成器

    用法:
        gen = LLMScriptGenerator(api_key="xxx", base_url="https://...")
        script = gen.generate_script({"keyword": "AI绘画教程"})
        hook = gen.generate_hook(script, {"keyword": "AI绘画教程"})
    """

    DEFAULT_API_URL = "https://maas-coding-api.cn-huabei-1.xf-yun.com/v2/chat/completions"
    DEFAULT_MODEL = "astron-code-latest"
    MAX_RETRIES = 3

    # ── 系统提示词 ──

    _SCRIPT_SYSTEM = (
        "你是一个短视频脚本专家。根据用户给出的选题关键词，生成一段适合短视频的完整脚本。\n"
        "要求：\n"
        "1. 每行一个场景，用换行分隔\n"
        "2. 每行包含：画面描述 + 口播文案\n"
        "3. 总时长控制在 15-45 秒\n"
        "4. 开头必须有强钩子（悬念/反常识/数字冲击）\n"
        "5. 结尾有明确 CTA（关注/点赞/收藏）\n"
        "6. 语言风格：口语化、节奏快、信息密度高\n"
        "7. 只输出脚本内容，不要输出任何解释或标注"
    )

    _HOOK_SYSTEM = (
        "你是一个短视频钩子专家。根据给定的脚本内容，生成一个 3 秒内的强钩子文案。\n"
        "要求：\n"
        "1. 长度不超过 15 个字\n"
        "2. 使用以下技巧之一：悬念/反常识/数字冲击/痛点共鸣\n"
        "3. 只输出钩子文案，不要输出任何解释"
    )

    def __init__(
        self,
        api_key: str = "",
        base_url: str = "",
        model: str = "",
        proxy_url: str = "",
    ):
        self.api_key = api_key
        self.base_url = (base_url or self.DEFAULT_API_URL).rstrip("/")
        self.model = model or self.DEFAULT_MODEL
        self.proxy_url = proxy_url

        if not self.api_key:
            raise ScriptGenConfigError(
                "LLMScriptGenerator: 缺失 api_key (fail-closed, 不返回 mock 脚本)"
            )

    def generate_script(self, topic: dict) -> str:
        """根据选题生成短视频脚本"""
        keyword = topic.get("keyword", "未知选题")
        market = topic.get("market", "cn")
        platform = topic.get("platform", "douyin")

        user_msg = (
            f"选题关键词：{keyword}\n"
            f"目标平台：{platform}\n"
            f"目标市场：{market}\n"
            f"请生成短视频脚本。"
        )

        return self._call_llm(self._SCRIPT_SYSTEM, user_msg)

    def generate_hook(self, script: str, topic: dict) -> str:
        """根据脚本生成 3 秒钩子"""
        keyword = topic.get("keyword", "")
        user_msg = (
            f"选题关键词：{keyword}\n"
            f"脚本内容：\n{script}\n\n"
            f"请生成 3 秒钩子。"
        )

        return self._call_llm(self._HOOK_SYSTEM, user_msg)

    # ── LLM 调用 ──

    def _call_llm(self, system_prompt: str, user_msg: str) -> str:
        """调用 LLM API，返回文本结果"""
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_msg},
            ],
            "temperature": 0.8,
            "max_tokens": 1024,
        }

        for attempt in range(self.MAX_RETRIES):
            try:
                result = self._http_post(payload)
                content = (
                    result.get("choices", [{}])[0]
                    .get("message", {})
                    .get("content", "")
                ).strip()
                if content:
                    return content
                logger.warning("LLM returned empty content (attempt %d)", attempt + 1)
            except Exception as e:
                logger.warning("LLM call error (attempt %d): %s", attempt + 1, e)
                if attempt == self.MAX_RETRIES - 1:
                    raise ScriptGenError(
                        f"LLM 调用失败（重试 {self.MAX_RETRIES} 次后）: {e}"
                    )
                time.sleep(1.0 * (attempt + 1))

        raise ScriptGenError("LLM 返回空内容")

    def _http_post(self, payload: dict) -> dict:
        """POST JSON 到 LLM API"""
        url = self.base_url
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        req = urllib.request.Request(url, data=data, headers=headers, method="POST")

        handler_args = {}
        if self.proxy_url:
            proxy_handler = urllib.request.ProxyHandler({
                "http": self.proxy_url,
                "https": self.proxy_url,
            })
            handler_args["handlers"] = [proxy_handler]

        opener = urllib.request.build_opener(**handler_args)

        try:
            with opener.open(req, timeout=60) as resp:
                body = resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            raise ScriptGenError(f"HTTP {e.code}: {body[:200]}")
        except urllib.error.URLError as e:
            raise ScriptGenError(f"URL error: {e.reason}")

        try:
            return json.loads(body)
        except json.JSONDecodeError as e:
            raise ScriptGenError(f"Invalid JSON: {e}")


def build_llm_script_generator(config: dict) -> LLMScriptGenerator:
    """从配置字典构造 LLMScriptGenerator

    config 示例 (configs/api_keys.yaml → llm):
        api_key: "xxx"
        base_url: "https://maas-coding-api.cn-huabei-1.xf-yun.com/v2"
        model: "astron-code-latest"
        proxy_url: "http://127.0.0.1:7890"  # 可选
    """
    api_key = config.get("api_key", "")
    if not api_key:
        raise ScriptGenConfigError(
            "build_llm_script_generator: 缺失 api_key (fail-closed)"
        )
    return LLMScriptGenerator(
        api_key=api_key,
        base_url=config.get("base_url", ""),
        model=config.get("model", ""),
        proxy_url=config.get("proxy_url", ""),
    )
