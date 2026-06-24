"""Edge-TTS 真实配音后端

使用 edge-tts（微软 Edge 在线 TTS）生成真实配音音频文件。
替代 ProduceAgent 中的 Mock TTS（按字数估算时长 + 假 URL）。

设计决策:
- edge-tts 免费、无需 API key、音质好、支持中英文
- 输出真实 .mp3 文件到临时目录
- 返回 AudioSegment 列表，duration_sec 由 edge-tts 精确计算
- fail-closed: edge-tts 不可用时抛异常，不回退 mock
- 支持多音色（中文女声/男声/英文女声）
"""
from __future__ import annotations

import asyncio
import logging
import os
import tempfile
import time
from typing import Optional

from app.production.video_project import AudioSegment

logger = logging.getLogger(__name__)


class TTSConfigError(Exception):
    """TTS 配置缺失（fail-closed）"""


class TTSGenerationError(Exception):
    """TTS 生成失败"""


# 音色映射：平台/市场 → edge-tts voice
VOICE_MAP = {
    # 中文女声
    "zh-CN-XiaoxiaoNeural": "zh-CN-XiaoxiaoNeural",       # 默认女声，自然
    "zh-CN-YunxiNeural": "zh-CN-YunxiNeural",             # 男声，新闻播报
    "zh-CN-YunyangNeural": "zh-CN-YunyangNeural",         # 男声，专业
    # 英文女声
    "en-US-JennyNeural": "en-US-JennyNeural",             # 默认英文女声
    "en-US-GuyNeural": "en-US-GuyNeural",                 # 英文男声
}

# 默认音色选择
DEFAULT_VOICE_CN = "zh-CN-XiaoxiaoNeural"
DEFAULT_VOICE_EN = "en-US-JennyNeural"


class EdgeTTSBackend:
    """Edge-TTS 真实配音后端

    用法:
        tts = EdgeTTSBackend(voice="zh-CN-XiaoxiaoNeural")
        segments = tts.generate("开场：AI绘画教程\\n正文：核心要点")
        for seg in segments:
            print(seg.audio_url, seg.duration_sec)
    """

    def __init__(
        self,
        voice: str = "",
        rate: str = "+0%",
        volume: str = "+0%",
        output_dir: str = "",
        proxy_url: str = "",
    ):
        self.voice = voice or DEFAULT_VOICE_CN
        self.rate = rate
        self.volume = volume
        self.output_dir = output_dir or tempfile.gettempdir()
        self.proxy_url = proxy_url
        os.makedirs(self.output_dir, exist_ok=True)

    def generate(self, script_text: str, market: str = "cn") -> list[AudioSegment]:
        """将脚本按行拆分，逐行生成配音

        Args:
            script_text: 多行脚本文本
            market: 市场码（cn 用中文音色，其他用英文音色）

        Returns:
            AudioSegment 列表，每个包含真实音频文件路径和精确时长
        """
        voice = self._select_voice(market)
        lines = [l.strip() for l in script_text.split("\n") if l.strip()]

        if not lines:
            return []

        # 尝试导入 edge-tts
        try:
            import edge_tts
        except ImportError:
            raise TTSConfigError(
                "edge-tts 未安装。请运行: pip install edge-tts "
                "(fail-closed, 不回退 mock TTS)"
            )

        segments: list[AudioSegment] = []
        accumulated = 0.0

        for i, line in enumerate(lines):
            scene_id = f"s{i}"
            output_path = os.path.join(self.output_dir, f"tts_{scene_id}.mp3")

            try:
                duration_sec = self._generate_single(
                    edge_tts, line, voice, output_path,
                )
            except Exception as e:
                logger.error("TTS generation failed for scene %s: %s", scene_id, e)
                raise TTSGenerationError(
                    f"TTS 生成失败 (scene={scene_id}): {e}"
                )

            seg = AudioSegment(
                scene_id=scene_id,
                text=line,
                duration_sec=round(duration_sec, 2),
                start_sec=round(accumulated, 2),
                end_sec=round(accumulated + duration_sec, 2),
                audio_url=output_path,  # 真实文件路径
            )
            segments.append(seg)
            accumulated += duration_sec

        logger.info(
            "EdgeTTS: generated %d segments, total %.1fs, voice=%s",
            len(segments), accumulated, voice,
        )
        return segments

    def _generate_single(
        self,
        edge_tts_module,
        text: str,
        voice: str,
        output_path: str,
    ) -> float:
        """生成单段配音，返回精确时长（秒）"""
        communicate = edge_tts_module.Communicate(
            text, voice,
            rate=self.rate, volume=self.volume,
        )

        # 如果有代理，设置环境变量
        old_proxy = None
        if self.proxy_url:
            import os as _os
            old_proxy = _os.environ.get("https_proxy")
            _os.environ["https_proxy"] = self.proxy_url

        try:
            # 运行异步生成
            loop = self._get_or_create_loop()
            loop.run_until_complete(communicate.save(output_path))
        finally:
            if old_proxy is not None:
                import os as _os
                if old_proxy:
                    _os.environ["https_proxy"] = old_proxy
                else:
                    _os.environ.pop("https_proxy", None)

        # 从文件获取精确时长
        duration = self._get_audio_duration(output_path)
        return duration

    def _select_voice(self, market: str) -> str:
        """根据市场选择音色"""
        if market != "cn" and self.voice == DEFAULT_VOICE_CN:
            return DEFAULT_VOICE_EN
        return self.voice

    @staticmethod
    def _get_audio_duration(file_path: str) -> float:
        """获取音频文件时长（秒）"""
        try:
            # 优先用 mutagen（轻量）
            from mutagen.mp3 import MP3
            audio = MP3(file_path)
            return audio.info.length
        except ImportError:
            pass
        except Exception as e:
            logger.warning("mutagen MP3 duration detection failed for %s: %s", file_path, e)
            pass

        try:
            # 备选：pydub
            from pydub import AudioSegment as PydubSegment
            audio = PydubSegment.from_mp3(file_path)
            return len(audio) / 1000.0
        except ImportError:
            pass
        except Exception as e:
            logger.warning("pydub MP3 duration detection failed for %s: %s", file_path, e)
            pass

        # 最终兜底：从文件大小估算（128kbps MP3）
        file_size = os.path.getsize(file_path)
        estimated = (file_size * 8) / (128 * 1000)
        logger.warning(
            "No mutagen/pydub available, estimating duration from file size: %.1fs",
            estimated,
        )
        return max(1.0, estimated)

    @staticmethod
    def _get_or_create_loop() -> asyncio.AbstractEventLoop:
        """获取或创建事件循环（兼容 Python 3.13）"""
        try:
            loop = asyncio.get_event_loop()
            if loop.is_closed():
                raise RuntimeError("loop closed")
            if loop.is_running():
                # 在独立线程中运行新循环
                import concurrent.futures
                # 这种情况下不能直接 run_until_complete
                # 创建新循环
                new_loop = asyncio.new_event_loop()
                return new_loop
            return loop
        except RuntimeError:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            return loop


def build_edge_tts_backend(config: dict) -> EdgeTTSBackend:
    """从配置字典构造 EdgeTTSBackend

    config 示例 (configs/api_keys.yaml → tts):
        voice: "zh-CN-XiaoxiaoNeural"  # 可选
        rate: "+0%"                     # 可选，语速调整
        volume: "+0%"                   # 可选，音量调整
        output_dir: "/tmp/breaker_tts"  # 可选
        proxy_url: "http://127.0.0.1:7890"  # 可选
    """
    return EdgeTTSBackend(
        voice=config.get("voice", ""),
        rate=config.get("rate", "+0%"),
        volume=config.get("volume", "+0%"),
        output_dir=config.get("output_dir", ""),
        proxy_url=config.get("proxy_url", ""),
    )
