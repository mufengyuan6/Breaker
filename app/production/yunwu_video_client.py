"""YunwuVideoClient — yunwu.ai 统一视频生成客户端

通过 yunwu.ai 代理，一个客户端支持所有视频模型：
- doubao: 豆包 Seedance（Volc engine）
- kling: 快手可灵（Kuaishou engine）
- seedance: 即梦 Seedance（Jimeng engine）
- sora: OpenAI Sora
- veo: Google Veo
- pika: Pika Labs
- wan: 阿里 Wan

设计原则:
- 统一 create/poll/download 三阶段模式
- 各模型差异仅体现在 provider base_url + model_name
- fail-closed: 缺凭证抛异常
- 代理注入: proxy_url → 平行网 7890
"""
from __future__ import annotations

import base64
import json
import logging
import mimetypes
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Dict, List, Literal, Optional

logger = logging.getLogger(__name__)


# ── 错误 ──

class VideoGenError(Exception):
    """视频生成失败"""

class VideoGenConfigError(VideoGenError):
    """配置缺失（fail-closed）"""


# ── 数据模型 ──

@dataclass
class VideoGenResult:
    """视频生成结果"""
    success: bool
    video_url: str = ""
    task_id: str = ""
    model_used: str = ""
    duration: float = 0.0
    error: str = ""
    metadata: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "success": self.success,
            "video_url": self.video_url,
            "task_id": self.task_id,
            "model_used": self.model_used,
            "duration": self.duration,
            "error": self.error,
            "metadata": self.metadata,
        }


@dataclass
class ModelConfig:
    """单个模型的 yunwu.ai 配置"""
    provider: str              # "kling" / "doubao" / "seedance" / "sora" / "veo" / "pika" / "wan"
    display_name: str          # "Kling 2.1" / "Doubao Seedance"
    base_url: str              # yunwu.ai provider 路径
    t2v_model: str = ""        # text-to-video model name
    i2v_model: str = ""        # image-to-video model name
    flf2v_model: str = ""      # first-last-frame-to-video model name
    enabled: bool = True

    def get_model(self, num_reference_images: int = 0) -> str:
        """根据参考图数量选择模型"""
        if num_reference_images == 0:
            return self.t2v_model or f"{self.provider}-t2v"
        elif num_reference_images == 1:
            return self.i2v_model or self.t2v_model or f"{self.provider}-i2v"
        else:
            return self.flf2v_model or self.i2v_model or self.t2v_model or f"{self.provider}-flf2v"


# ════════════════════════════════════════════════════════════════════
# 模型注册表
# ════════════════════════════════════════════════════════════════════

# yunwu.ai 各 provider 的路径前缀
# 格式: https://yunwu.ai/{provider_path}/v1/contents/generations
_PROVIDER_PATHS: Dict[str, str] = {
    "doubao":   "volc",       # 火山引擎
    "kling":    "kling",      # 快手可灵
    "seedance": "jimeng",     # 即梦
    "sora":     "openai",     # OpenAI Sora
    "veo":      "google",     # Google Veo
    "pika":     "pika",       # Pika Labs
    "wan":      "wan",        # 阿里 Wan
}

# 各模型的 yunwu.ai model name（待用户根据实际 yunwu.ai 文档填写）
# 当前已知:
#   doubao: doubao-seedance-1-0-lite-t2v-250428 / doubao-seedance-1-0-lite-i2v-250428
# 其他模型的 model name 待确认后填入
_MODEL_NAMES: Dict[str, Dict[str, str]] = {
    "doubao": {
        "t2v":   "doubao-seedance-1-0-lite-t2v-250428",
        "i2v":   "doubao-seedance-1-0-lite-i2v-250428",
        "flf2v": "doubao-seedance-1-0-lite-i2v-250428",
    },
    "kling": {
        "t2v":   "kling-v1-6-t2v",       # 待确认
        "i2v":   "kling-v1-6-i2v",       # 待确认
        "flf2v": "kling-v1-6-i2v",       # 待确认
    },
    "seedance": {
        "t2v":   "seedance-2-0-t2v",     # 待确认
        "i2v":   "seedance-2-0-i2v",     # 待确认
        "flf2v": "seedance-2-0-i2v",     # 待确认
    },
    "sora": {
        "t2v":   "sora-2",               # 待确认
        "i2v":   "sora-2-i2v",           # 待确认
    },
    "veo": {
        "t2v":   "veo-3",                # 待确认
        "i2v":   "veo-3-i2v",            # 待确认
    },
    "pika": {
        "t2v":   "pika-2-2",             # 待确认
        "i2v":   "pika-2-2-i2v",         # 待确认
    },
    "wan": {
        "t2v":   "wan-2-2-t2v",          # 待确认
        "i2v":   "wan-2-2-i2v",          # 待确认
    },
}


def _build_model_config(provider: str, api_key: str, proxy_url: str = "",
                        base_url_override: str = "") -> ModelConfig:
    """从已知注册表构造 ModelConfig"""
    base_url = base_url_override or _PROVIDER_PATHS.get(provider, provider)
    if not base_url.startswith("http"):
        base_url = f"https://yunwu.ai/{base_url}/v1/contents/generations"
    names = _MODEL_NAMES.get(provider, {})
    return ModelConfig(
        provider=provider,
        display_name=provider.title(),
        base_url=base_url,
        t2v_model=names.get("t2v", f"{provider}-t2v"),
        i2v_model=names.get("i2v", f"{provider}-i2v"),
        flf2v_model=names.get("flf2v", f"{provider}-flf2v"),
    )


# ════════════════════════════════════════════════════════════════════
# YunwuVideoClient — 统一客户端
# ════════════════════════════════════════════════════════════════════

class YunwuVideoClient:
    """yunwu.ai 统一视频生成客户端

    一个客户端管理所有视频模型的生成请求。

    用法:
        client = YunwuVideoClient(
            api_key="sk-xxx",
            models={"doubao": {...}, "kling": {...}},
        )
        result = client.generate(
            model="kling",
            prompt="一只猫在弹钢琴",
            duration=5,
        )
    """

    POLL_INTERVAL = 3.0
    DEFAULT_TIMEOUT = 300.0
    MAX_RETRIES = 3

    def __init__(
        self,
        api_key: str,
        models: Optional[Dict[str, ModelConfig]] = None,
        proxy_url: str = "",
        default_model: str = "kling",
        timeout: float = 0.0,
    ):
        if not api_key:
            raise VideoGenConfigError(
                "YunwuVideoClient: 缺失 api_key (fail-closed)"
            )
        self.api_key = api_key
        self.proxy_url = proxy_url
        self.default_model = default_model
        self.timeout = timeout or self.DEFAULT_TIMEOUT
        self._models: Dict[str, ModelConfig] = models or {}
        self._ensure_defaults()

    def _ensure_defaults(self) -> None:
        """确保注册表至少有一个可用模型"""
        if not self._models:
            mc = _build_model_config("doubao", self.api_key, self.proxy_url)
            self._models["doubao"] = mc
            logger.info("YunwuVideoClient: 默认注册 doubao 模型")

    # ── 模型管理 ──

    def register_model(self, provider: str, config: ModelConfig) -> None:
        """注册/覆盖一个模型"""
        self._models[provider] = config

    def list_models(self) -> List[str]:
        """列出已注册模型"""
        return [m.provider for m in self._models.values() if m.enabled]

    def get_model_config(self, provider: str) -> Optional[ModelConfig]:
        """获取模型配置"""
        return self._models.get(provider)

    # ── 生成入口 ──

    def generate(
        self,
        prompt: str,
        model: str = "",
        reference_image_paths: Optional[List[str]] = None,
        resolution: Literal["480p", "720p", "1080p"] = "720p",
        aspect_ratio: str = "16:9",
        fps: Literal[16, 24] = 16,
        duration: Literal[5, 10] = 5,
    ) -> VideoGenResult:
        """同步生成视频

        Args:
            model: 模型 provider 名（"kling" / "doubao" / "seedance" / "sora" / ...）
                  留空使用 default_model
        """
        provider = model or self.default_model
        mc = self._models.get(provider)
        if mc is None:
            return VideoGenResult(
                success=False,
                error=f"未知模型 provider: {provider}，可用: {self.list_models()}",
            )
        if not mc.enabled:
            return VideoGenResult(success=False, error=f"模型 {provider} 已禁用")

        model_name = mc.get_model(len(reference_image_paths or []))
        refs = reference_image_paths or []

        try:
            task_id = self._create_task(mc.base_url, model_name, prompt, refs,
                                        resolution, aspect_ratio, fps, duration)
            logger.info("Video task created [%s/%s]: %s", provider, model_name, task_id)
            video_url = self._poll_until_done(mc.base_url, task_id)
            return VideoGenResult(
                success=True, video_url=video_url, task_id=task_id,
                model_used=f"{provider}/{model_name}",
                duration=float(duration),
                metadata={"resolution": resolution, "fps": fps, "provider": provider},
            )
        except VideoGenError as e:
            return VideoGenResult(success=False, error=str(e), model_used=provider)
        except Exception as e:
            logger.error("YunwuVideoClient [%s] unexpected: %s", provider, e)
            return VideoGenResult(success=False, error=str(e), model_used=provider)

    # ── 任务创建 ──

    def _create_task(
        self, base_url: str, model_name: str, prompt: str,
        reference_image_paths: List[str],
        resolution: str, aspect_ratio: str, fps: int, duration: int,
    ) -> str:
        """创建生成任务，返回 task_id"""
        content: list[dict] = [{
            "type": "text",
            "text": (
                f"{prompt} --rs {resolution} --rt {aspect_ratio} "
                f"--dur {duration} --fps {fps} --wm false --seed -1 --cf false"
            ),
        }]

        for idx, img_path in enumerate(reference_image_paths[:2]):
            b64 = self._image_to_b64(img_path)
            role = "first_frame" if idx == 0 else "last_frame"
            content.append({
                "type": "image_url",
                "image_url": {"url": b64},
                "role": role,
            })

        payload = {"model": model_name, "content": content}
        url = f"{base_url.rstrip('/')}/tasks"

        for attempt in range(self.MAX_RETRIES):
            try:
                resp = self._http_post(url, payload)
                task_id = (resp.get("id")
                           or resp.get("data", {}).get("task_id")
                           or resp.get("data", {}).get("id"))
                if task_id:
                    return task_id
                logger.warning("No task_id in response (attempt %d): %s",
                               attempt + 1, json.dumps(resp, ensure_ascii=False)[:200])
            except Exception as e:
                logger.warning("Create task error (attempt %d): %s", attempt + 1, e)
                if attempt == self.MAX_RETRIES - 1:
                    raise VideoGenError(
                        f"Failed to create video task after {self.MAX_RETRIES} retries: {e}"
                    )
                time.sleep(1.0 * (attempt + 1))

        raise VideoGenError("Failed to create video task: no task_id returned")

    # ── 轮询 ──

    def _poll_until_done(self, base_url: str, task_id: str) -> str:
        """轮询直到完成"""
        url = f"{base_url.rstrip('/')}/tasks/{task_id}"
        deadline = time.time() + self.timeout

        while time.time() < deadline:
            try:
                resp = self._http_get(url)
            except Exception as e:
                logger.warning("Poll error for %s: %s", task_id, e)
                time.sleep(self.POLL_INTERVAL)
                continue

            status = resp.get("status", "")
            if status == "succeeded":
                video_url = (
                    resp.get("content", {}).get("video_url")
                    or resp.get("data", {}).get("video_url")
                    or resp.get("video_url", "")
                )
                if video_url:
                    return video_url
                raise VideoGenError(
                    f"Task succeeded but no video_url: {json.dumps(resp)[:200]}"
                )

            if status == "failed":
                error_msg = (resp.get("error", {}).get("message", "")
                             or json.dumps(resp)[:200])
                raise VideoGenError(f"Video generation failed: {error_msg}")

            logger.debug("Task %s status: %s, polling...", task_id, status)
            time.sleep(self.POLL_INTERVAL)

        raise VideoGenError(
            f"Video generation timed out after {self.timeout}s for task {task_id}"
        )

    # ── HTTP ──

    def _http_post(self, url: str, payload: dict) -> dict:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        return self._do_request("POST", url, headers, data)

    def _http_get(self, url: str) -> dict:
        headers = {"Authorization": f"Bearer {self.api_key}"}
        return self._do_request("GET", url, headers, None)

    def _do_request(self, method: str, url: str, headers: dict,
                    data: Optional[bytes]) -> dict:
        req = urllib.request.Request(url, data=data, headers=headers, method=method)

        handler_args = {}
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

    @staticmethod
    def _image_to_b64(image_path: str) -> str:
        with open(image_path, "rb") as f:
            b64 = base64.b64encode(f.read()).decode("utf-8")
        mime_type, _ = mimetypes.guess_type(image_path)
        if mime_type is None:
            mime_type = "application/octet-stream"
        return f"data:{mime_type};base64,{b64}"


# ════════════════════════════════════════════════════════════════════
# 工厂
# ════════════════════════════════════════════════════════════════════

def build_yunwu_client(configs: dict, proxy_url: str = "") -> YunwuVideoClient:
    """从配置字典构造 YunwuVideoClient

    configs = api_keys.yaml → video_generation 段:
        yunwu_api_key: "sk-xxx"
        models:
          kling: { t2v_model: "kling-v1-6-t2v", enabled: true }
          doubao: { ... }
          seedance: { ... }
          sora: { ... }
    """
    api_key = configs.get("yunwu_api_key", "")
    if not api_key:
        raise VideoGenConfigError(
            "build_yunwu_client: 缺失 yunwu_api_key (fail-closed)"
        )

    proxy = proxy_url or configs.get("proxy_url", "")
    default_model = configs.get("default_model", "kling")
    timeout = float(configs.get("timeout", 0))

    models: Dict[str, ModelConfig] = {}
    models_cfg = configs.get("models", {})
    if not models_cfg:
        # 无显式配置时，自动注册已有 api_key 的模型
        pass

    for provider, cfg in models_cfg.items():
        if isinstance(cfg, dict):
            base_url = cfg.get("base_url", "")
            mc = _build_model_config(provider, api_key, proxy, base_url)
            mc.t2v_model = cfg.get("t2v_model", mc.t2v_model)
            mc.i2v_model = cfg.get("i2v_model", mc.i2v_model)
            mc.flf2v_model = cfg.get("flf2v_model", mc.flf2v_model)
            mc.enabled = cfg.get("enabled", True)
            models[provider] = mc

    client = YunwuVideoClient(
        api_key=api_key,
        models=models,
        proxy_url=proxy,
        default_model=default_model,
        timeout=timeout,
    )
    logger.info("YunwuVideoClient constructed with models: %s", client.list_models())
    return client