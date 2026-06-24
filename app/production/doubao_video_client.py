"""Doubao Seedance 视频生成客户端 — DEPRECATED，请用 YunwuVideoClient

v6.1: 本模块保留用于向后兼容，新代码请使用:
    from app.production.yunwu_video_client import YunwuVideoClient

Diff: YunwuVideoClient 支持 7 个模型统一代理（Kling/Doubao/Seedance/Sora/Veo/Pika/Wan），
DoubaoVideoClient 仅支持 Doubao Seedance 单一模型。
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import mimetypes
import os
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Dict, List, Literal, Optional

logger = logging.getLogger(__name__)


class VideoGenError(Exception):
    """视频生成失败"""


class VideoGenConfigError(VideoGenError):
    """配置缺失（fail-closed）"""


@dataclass
class VideoGenResult:
    """视频生成结果"""
    success: bool
    video_url: str = ""
    task_id: str = ""
    duration: float = 0.0
    error: str = ""
    metadata: dict = field(default_factory=dict)


class DoubaoVideoClient:
    """Doubao Seedance 视频生成客户端

    通过 yunwu.ai 代理调用字节豆包 Seedance 模型。

    用法:
        client = DoubaoVideoClient(api_key="sk-xxx")
        result = client.generate_video(
            prompt="一只猫在弹钢琴",
            duration=5,
            resolution="720p",
        )
        if result.success:
            print(result.video_url)
    """

    DEFAULT_BASE_URL = "https://yunwu.ai/volc/v1/contents/generations"
    DEFAULT_T2V_MODEL = "doubao-seedance-1-0-lite-t2v-250428"
    DEFAULT_FF2V_MODEL = "doubao-seedance-1-0-lite-i2v-250428"
    DEFAULT_FLF2V_MODEL = "doubao-seedance-1-0-lite-i2v-250428"

    POLL_INTERVAL = 3.0       # 轮询间隔（秒）
    DEFAULT_TIMEOUT = 300.0   # 默认超时（秒）
    MAX_RETRIES = 3           # 最大重试次数

    def __init__(
        self,
        api_key: str,
        base_url: str = "",
        proxy_url: str = "",
        t2v_model: str = "",
        ff2v_model: str = "",
        flf2v_model: str = "",
        timeout: float = 0.0,
    ):
        if not api_key:
            raise VideoGenConfigError(
                "DoubaoVideoClient: 缺失 api_key (fail-closed, 不返回 mock 结果)"
            )
        self.api_key = api_key
        self.base_url = (base_url or self.DEFAULT_BASE_URL).rstrip("/")
        self.proxy_url = proxy_url
        self.t2v_model = t2v_model or self.DEFAULT_T2V_MODEL
        self.ff2v_model = ff2v_model or self.DEFAULT_FF2V_MODEL
        self.flf2v_model = flf2v_model or self.DEFAULT_FLF2V_MODEL
        self.timeout = timeout or self.DEFAULT_TIMEOUT

    # ── 公开接口 ──

    def generate_video(
        self,
        prompt: str,
        reference_image_paths: Optional[List[str]] = None,
        resolution: Literal["480p", "720p", "1080p"] = "720p",
        aspect_ratio: str = "16:9",
        fps: Literal[16, 24] = 16,
        duration: Literal[5, 10] = 5,
    ) -> VideoGenResult:
        """同步生成视频（创建任务 + 轮询 + 返回结果）"""
        try:
            task_id = self._create_task(
                prompt, reference_image_paths or [],
                resolution, aspect_ratio, fps, duration,
            )
            logger.info("Video task created: %s", task_id)
            video_url = self._poll_until_done(task_id)
            return VideoGenResult(
                success=True,
                video_url=video_url,
                task_id=task_id,
                duration=float(duration),
                metadata={"resolution": resolution, "fps": fps},
            )
        except VideoGenError as e:
            return VideoGenResult(success=False, error=str(e))
        except Exception as e:
            logger.error("DoubaoVideoClient unexpected error: %s", e)
            return VideoGenResult(success=False, error=str(e))

    async def generate_video_async(
        self,
        prompt: str,
        reference_image_paths: Optional[List[str]] = None,
        resolution: Literal["480p", "720p", "1080p"] = "720p",
        aspect_ratio: str = "16:9",
        fps: Literal[16, 24] = 16,
        duration: Literal[5, 10] = 5,
    ) -> VideoGenResult:
        """异步生成视频"""
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            None, self.generate_video,
            prompt, reference_image_paths,
            resolution, aspect_ratio, fps, duration,
        )

    # ── 任务创建 ──

    def _create_task(
        self,
        prompt: str,
        reference_image_paths: List[str],
        resolution: str,
        aspect_ratio: str,
        fps: int,
        duration: int,
    ) -> str:
        """创建视频生成任务，返回 task_id"""
        # 选择模型
        if len(reference_image_paths) == 0:
            model = self.t2v_model
        elif len(reference_image_paths) == 1:
            model = self.ff2v_model
        elif len(reference_image_paths) >= 2:
            model = self.flf2v_model
        else:
            model = self.t2v_model

        # 构建 content
        content: list[dict] = [
            {
                "type": "text",
                "text": (
                    f"{prompt} --rs {resolution} --rt {aspect_ratio} "
                    f"--dur {duration} --fps {fps} --wm false --seed -1 --cf false"
                ),
            }
        ]

        for idx, img_path in enumerate(reference_image_paths[:2]):
            b64 = self._image_to_b64(img_path)
            role = "first_frame" if idx == 0 else "last_frame"
            content.append({
                "type": "image_url",
                "image_url": {"url": b64},
                "role": role,
            })

        payload = {"model": model, "content": content}
        url = f"{self.base_url}/tasks"

        for attempt in range(self.MAX_RETRIES):
            try:
                resp = self._http_post(url, payload)
                task_id = resp.get("id")
                if task_id:
                    return task_id
                # 某些代理返回 task_id 在 data 字段
                task_id = resp.get("data", {}).get("task_id") or resp.get("data", {}).get("id")
                if task_id:
                    return task_id
                logger.warning("No task_id in response (attempt %d): %s",
                               attempt + 1, json.dumps(resp, ensure_ascii=False)[:200])
            except Exception as e:
                logger.warning("Create task error (attempt %d): %s", attempt + 1, e)
                if attempt == self.MAX_RETRIES - 1:
                    raise VideoGenError(f"Failed to create video task after {self.MAX_RETRIES} retries: {e}")
                time.sleep(1.0 * (attempt + 1))

        raise VideoGenError("Failed to create video task: no task_id returned")

    # ── 轮询 ──

    def _poll_until_done(self, task_id: str) -> str:
        """轮询任务直到完成，返回视频 URL"""
        url = f"{self.base_url}/tasks/{task_id}"
        deadline = time.time() + self.timeout

        while time.time() < deadline:
            try:
                resp = self._http_get(url)
            except Exception as e:
                logger.warning("Poll error for task %s: %s", task_id, e)
                time.sleep(self.POLL_INTERVAL)
                continue

            status = resp.get("status", "")
            if status == "succeeded":
                # 尝试多种响应结构
                video_url = (
                    resp.get("content", {}).get("video_url")
                    or resp.get("data", {}).get("video_url")
                    or resp.get("video_url", "")
                )
                if video_url:
                    return video_url
                raise VideoGenError(f"Task succeeded but no video_url in response: {json.dumps(resp)[:200]}")

            if status == "failed":
                error_msg = resp.get("error", {}).get("message", "") or json.dumps(resp)[:200]
                raise VideoGenError(f"Video generation failed: {error_msg}")

            # 仍在处理中
            logger.debug("Task %s status: %s, polling...", task_id, status)
            time.sleep(self.POLL_INTERVAL)

        raise VideoGenError(f"Video generation timed out after {self.timeout}s for task {task_id}")

    # ── HTTP 工具 ──

    def _http_post(self, url: str, payload: dict) -> dict:
        """POST JSON 请求"""
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        return self._do_request("POST", url, headers, data)

    def _http_get(self, url: str) -> dict:
        """GET 请求"""
        headers = {"Authorization": f"Bearer {self.api_key}"}
        return self._do_request("GET", url, headers, None)

    def _do_request(self, method: str, url: str, headers: dict, data: Optional[bytes]) -> dict:
        """执行 HTTP 请求（支持代理）"""
        req = urllib.request.Request(url, data=data, headers=headers, method=method)

        # 代理处理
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
        """图片文件转 base64 data URI"""
        with open(image_path, "rb") as f:
            b64 = base64.b64encode(f.read()).decode("utf-8")
        mime_type, _ = mimetypes.guess_type(image_path)
        if mime_type is None:
            mime_type = "application/octet-stream"
        return f"data:{mime_type};base64,{b64}"


# ─── 工厂 ───

def build_doubao_video_client(config: dict) -> DoubaoVideoClient:
    """从配置字典构造 DoubaoVideoClient

    config 示例 (configs/api_keys.yaml → video_generation.doubao):
        api_key: "sk-xxx"
        base_url: "https://yunwu.ai/volc/v1/contents/generations"  # 可选
        proxy_url: "http://127.0.0.1:7890"  # 可选
        t2v_model: "doubao-seedance-1-0-lite-t2v-250428"  # 可选
        timeout: 300  # 可选
    """
    api_key = config.get("api_key", "")
    if not api_key:
        raise VideoGenConfigError(
            "build_doubao_video_client: 缺失 api_key (fail-closed)"
        )
    return DoubaoVideoClient(
        api_key=api_key,
        base_url=config.get("base_url", ""),
        proxy_url=config.get("proxy_url", ""),
        t2v_model=config.get("t2v_model", ""),
        ff2v_model=config.get("ff2v_model", ""),
        flf2v_model=config.get("flf2v_model", ""),
        timeout=float(config.get("timeout", 0)),
    )
