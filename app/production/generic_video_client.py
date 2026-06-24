"""GenericOpenAIVideoClient — 厂家直连、配置驱动的统一视频生成客户端

用户拒绝 yunwu.ai 代理后，改为直连各厂家官方 API。
本客户端兼容 OpenAI 风格的 T2V 接口（Kling v1 / Doubao-Volcengine / Sora /
Pika / Wan 大多遵循）：

    POST {base_url}  → { "model":..., "prompt":..., "duration":..., "aspect_ratio":... }
    GET  {poll_url}  → { "status": "succeeded"|..., "video_url": ... }

各家差异通过配置收敛（poll_url 模板、status/video_url 取数路径、请求体扩展字段），
因此新增/更换厂家 **无需改代码**，只改 configs/api_keys.yaml。

fail-closed: 缺 api_key 抛 VideoGenConfigError，不静默回退 mock。
"""
from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from app.production.yunwu_video_client import (
    VideoGenConfigError,
    VideoGenError,
    VideoGenResult,
)

logger = logging.getLogger(__name__)


# ── 厂家规格 ──

@dataclass
class ProviderSpec:
    """单个厂家的直连配置（从 configs/api_keys.yaml 读取）"""

    provider: str
    display_name: str
    base_url: str
    api_key: str
    model: str
    enabled: bool = True
    # 轮询地址模板，{task_id} 占位；缺省 = base_url + "/{task_id}"
    poll_url: str = ""
    # 请求体附加字段（厂家特有，如 Kling 的 mode / Doubao 的 content 结构）
    request_extra: Dict[str, Any] = field(default_factory=dict)
    # 授权头 scheme: "bearer"（默认）| "token"
    auth_scheme: str = "bearer"
    # 创建任务后取 task_id 的路径（点分），缺省尝试常见位置
    task_id_paths: List[str] = field(default_factory=lambda: [
        "id", "task_id", "data.id", "data.task_id", "data.task.id",
    ])
    # 轮询响应中取 status 的点分路径，缺省 "status"
    status_path: str = "status"
    # 轮询响应中取 video_url 的候选点分路径（按顺序尝试）
    video_url_paths: List[str] = field(default_factory=lambda: [
        "video_url", "content.video_url", "content.url",
        "outputs.0.video_url", "outputs.0.url",
        "data.video_url", "data.url", "videos.0.url", "url",
    ])


def _dig(obj: Any, path: str) -> Any:
    """点分路径取值，找不到返回 None"""
    cur = obj
    for part in path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list):
            try:
                cur = cur[int(part)]
            except (ValueError, IndexError):
                return None
        else:
            return None
    return cur


class GenericOpenAIVideoClient:
    """厂家直连统一视频生成客户端

    用法:
        client = GenericOpenAIVideoClient(
            providers={"kling": ProviderSpec(...), "doubao": ProviderSpec(...)},
            default_model="kling",
        )
        result = client.generate(prompt="一只猫在弹钢琴", model="kling", duration=5)
    """

    POLL_INTERVAL = 3.0
    DEFAULT_TIMEOUT = 300.0
    MAX_RETRIES = 3

    def __init__(
        self,
        providers: Dict[str, ProviderSpec],
        proxy_url: str = "",
        default_model: str = "",
        timeout: float = 0.0,
    ):
        if not providers:
            raise VideoGenConfigError(
                "GenericOpenAIVideoClient: 未提供任何厂家配置 (fail-closed)"
            )
        self._providers = {k: v for k, v in providers.items() if v.enabled}
        if not self._providers:
            raise VideoGenConfigError(
                "GenericOpenAIVideoClient: 所有厂家均 disabled (fail-closed)"
            )
        self.proxy_url = proxy_url
        self.default_model = default_model or next(iter(self._providers))
        self.timeout = timeout or self.DEFAULT_TIMEOUT

    # ── 模型管理 ──

    def list_models(self) -> List[str]:
        return [p.provider for p in self._providers.values()]

    def get_provider(self, provider: str) -> Optional[ProviderSpec]:
        return self._providers.get(provider)

    # ── 生成入口 ──

    def generate(
        self,
        prompt: str,
        model: str = "",
        reference_image_paths: Optional[List[str]] = None,
        resolution: str = "720p",
        aspect_ratio: str = "9:16",
        fps: int = 16,
        duration: int = 5,
    ) -> VideoGenResult:
        provider = model or self.default_model
        spec = self._providers.get(provider)
        if spec is None:
            return VideoGenResult(
                success=False,
                error=f"未知厂家: {provider}，可用: {self.list_models()}",
            )

        try:
            task_id = self._create_task(spec, prompt, resolution, aspect_ratio, fps, duration)
            logger.info("Video task created [%s/%s]: %s", provider, spec.model, task_id)
            video_url = self._poll_until_done(spec, task_id)
            return VideoGenResult(
                success=True,
                video_url=video_url,
                task_id=task_id,
                model_used=f"{provider}/{spec.model}",
                duration=float(duration),
                metadata={"resolution": resolution, "fps": fps, "provider": provider},
            )
        except VideoGenError as e:
            return VideoGenResult(success=False, error=str(e), model_used=provider)
        except Exception as e:  # noqa: BLE001 — 统一兜底为失败结果
            logger.error("GenericOpenAIVideoClient [%s] unexpected: %s", provider, e)
            return VideoGenResult(success=False, error=str(e), model_used=provider)

    # ── 任务创建 ──

    def _create_task(
        self,
        spec: ProviderSpec,
        prompt: str,
        resolution: str,
        aspect_ratio: str,
        fps: int,
        duration: int,
    ) -> str:
        body: Dict[str, Any] = {
            "model": spec.model,
            "prompt": prompt,
            "duration": duration,
            "aspect_ratio": aspect_ratio,
            "resolution": resolution,
            "fps": fps,
        }
        # 厂家特有字段
        for k, v in (spec.request_extra or {}).items():
            body.setdefault(k, v)
        # 参考图（i2v/flf2v）
        refs = list(spec.request_extra.get("_reference_images", []) or [])
        if refs:
            body["reference_images"] = refs

        url = spec.base_url
        for attempt in range(self.MAX_RETRIES):
            try:
                resp = self._http_post(url, body, spec)
                if not resp:
                    raise VideoGenError("empty response on task create")
                task_id = self._extract_task_id(resp)
                if task_id:
                    # 同步返回 video_url（极少数厂家同步出片）
                    sync_url = self._extract_video_url(resp)
                    if sync_url:
                        # 直接塞回，poll 阶段会原样返回
                        self._sync_cache[task_id] = sync_url
                    return task_id
                logger.warning("No task_id in response (attempt %d): %s",
                               attempt + 1, json.dumps(resp, ensure_ascii=False)[:200])
            except VideoGenError as e:
                if attempt == self.MAX_RETRIES - 1:
                    raise
                logger.warning("Create task error (attempt %d): %s", attempt + 1, e)
            time.sleep(1.0 * (attempt + 1))

        raise VideoGenError("Failed to create video task: no task_id returned")

    def _extract_task_id(self, resp: dict) -> str:
        for p in ("id", "task_id", "data.id", "data.task_id", "data.task.id"):
            v = _dig(resp, p)
            if v:
                return str(v)
        return ""

    def _extract_video_url(self, resp: dict) -> str:
        for p in self.video_url_paths:
            v = _dig(resp, p)
            if v:
                return str(v)
        return ""

    # ── 轮询 ──

    def _poll_until_done(self, spec: ProviderSpec, task_id: str) -> str:
        # 同步出片：直接返回
        if task_id in self._sync_cache:
            return self._sync_cache.pop(task_id)

        poll_url = spec.poll_url or f"{spec.base_url.rstrip('/')}/{task_id}"
        deadline = time.time() + self.timeout

        while time.time() < deadline:
            try:
                resp = self._http_get(poll_url, spec)
            except Exception as e:  # noqa: BLE001
                logger.warning("Poll error for %s: %s", task_id, e)
                time.sleep(self.POLL_INTERVAL)
                continue

            status = _dig(resp, spec.status_path) or _dig(resp, "status") or ""
            if str(status).lower() in ("succeeded", "success", "completed", "ready"):
                video_url = self._extract_video_url(resp)
                if video_url:
                    return video_url
                raise VideoGenError(
                    f"Task succeeded but no video_url: {json.dumps(resp)[:200]}"
                )
            if str(status).lower() in ("failed", "error", "rejected"):
                msg = (_dig(resp, "error.message") or _dig(resp, "message")
                       or _dig(resp, "data.message") or json.dumps(resp)[:200])
                raise VideoGenError(f"Video generation failed: {msg}")

            logger.debug("Task %s status=%s, polling...", task_id, status)
            time.sleep(self.POLL_INTERVAL)

        raise VideoGenError(
            f"Video generation timed out after {self.timeout}s for task {task_id}"
        )

    # ── HTTP ──

    def _auth_header(self, spec: ProviderSpec) -> str:
        if spec.auth_scheme == "token":
            return f"Token {spec.api_key}"
        return f"Bearer {spec.api_key}"

    def _http_post(self, url: str, payload: dict, spec: ProviderSpec) -> dict:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {
            "Authorization": self._auth_header(spec),
            "Content-Type": "application/json",
        }
        return self._do_request("POST", url, headers, data)

    def _http_get(self, url: str, spec: ProviderSpec) -> dict:
        headers = {"Authorization": self._auth_header(spec)}
        return self._do_request("GET", url, headers, None)

    def _do_request(self, method: str, url: str, headers: dict, data: Optional[bytes]) -> dict:
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        handler_args: Dict[str, Any] = {}
        if self.proxy_url:
            proxy_handler = urllib.request.ProxyHandler({
                "http": self.proxy_url,
                "https": self.proxy_url,
            })
            handler_args["handlers"] = [proxy_handler]

        opener = urllib.request.build_opener(**handler_args)
        try:
            with opener.open(req, timeout=30) as resp:
                body = resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            raise VideoGenError(f"HTTP {e.code} for {url}: {body[:200]}")
        except urllib.error.URLError as e:
            raise VideoGenError(f"URL error for {url}: {e.reason}")

        if not body:
            return {}
        try:
            return json.loads(body)
        except json.JSONDecodeError as e:
            raise VideoGenError(f"Invalid JSON from {url}: {e}")

    # 同步出片缓存
    _sync_cache: Dict[str, str] = {}


# ════════════════════════════════════════════════════════════════════
# 工厂
# ════════════════════════════════════════════════════════════════════

def _is_real_key(key: str) -> bool:
    return bool(key) and not str(key).startswith("${")


def build_generic_video_client(config: dict, proxy_url: str = "") -> GenericOpenAIVideoClient:
    """从 configs/api_keys.yaml → video_generation 构造厂家直连客户端

    config:
        backend: "generic"（默认）
        providers:
          kling:
            enabled: true
            base_url: "https://api.klingai.com/v1/videos/generations"
            api_key: "${KLING_API_KEY}"
            model: "kling-v1-6-t2v"
            request_extra: { mode: "std" }   # 可选
            poll_url: "..."                    # 可选（默认 base_url/{task_id}）
    """
    providers_cfg = config.get("providers", {}) or {}
    proxy = proxy_url or config.get("proxy_url", "")
    timeout = float(config.get("timeout", 0))

    providers: Dict[str, ProviderSpec] = {}
    for provider, cfg in providers_cfg.items():
        if not isinstance(cfg, dict):
            continue
        api_key = cfg.get("api_key", "")
        spec = ProviderSpec(
            provider=provider,
            display_name=cfg.get("display_name", provider.title()),
            base_url=cfg.get("base_url", ""),
            api_key=api_key,
            model=cfg.get("model", ""),
            enabled=bool(cfg.get("enabled", True)),
            poll_url=cfg.get("poll_url", ""),
            request_extra=cfg.get("request_extra", {}) or {},
            auth_scheme=cfg.get("auth_scheme", "bearer"),
            status_path=cfg.get("status_path", "status"),
            video_url_paths=cfg.get("video_url_paths", [
                "video_url", "content.video_url", "content.url",
                "outputs.0.video_url", "outputs.0.url",
                "data.video_url", "data.url", "videos.0.url", "url",
            ]),
        )
        providers[provider] = spec

    # fail-closed: 至少一个 enabled 且 key 真实可用
    usable = [p for p in providers.values() if p.enabled and _is_real_key(p.api_key) and p.base_url and p.model]
    if not usable:
        raise VideoGenConfigError(
            "build_generic_video_client: 未配置任何可用视频厂家 (fail-closed)。\n"
            "请在 configs/api_keys.yaml → video_generation.providers 中至少启用一个厂家，\n"
            "并填写 api_key（环境变量，如 ${KLING_API_KEY}）与 base_url、model。"
        )

    default_model = config.get("default_model", "")
    if default_model and default_model in providers:
        pass
    elif usable:
        default_model = usable[0].provider
    else:
        default_model = next(iter(providers))

    client = GenericOpenAIVideoClient(
        providers=providers,
        proxy_url=proxy,
        default_model=default_model,
        timeout=timeout,
    )
    logger.info("GenericOpenAIVideoClient constructed, enabled providers: %s", client.list_models())
    return client


def video_key_present(video_cfg: dict) -> bool:
    """判断 video_generation 段是否已配置可用厂家 key（用于 agent_bridge 真实模式探测）"""
    backend = video_cfg.get("backend", "generic")
    if backend == "yunwu":
        return _is_real_key(video_cfg.get("yunwu_api_key", ""))
    providers_cfg = video_cfg.get("providers", {}) or {}
    for cfg in providers_cfg.values():
        if isinstance(cfg, dict) and cfg.get("enabled", True) and _is_real_key(cfg.get("api_key", "")):
            return True
    return False
