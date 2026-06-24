"""Remotion 信息图渲染器 — 对接 Remotion CLI 进行信息图视频渲染

设计决策:
- RemotionRenderer 封装 CLI 调用
- InfoGraphDataBuilder 构建符合 schema 的数据 JSON
- 测试时 mock subprocess 调用
- 渲染结果输出为 mp4 文件
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from typing import Optional

logger = logging.getLogger(__name__)


@dataclass
class RemotionOutput:
    """Remotion 渲染输出"""
    video_id: str
    file_path: str
    duration: float
    composition: str
    render_time: float
    backend: str = "remotion"
    file_size: int = 0
    metadata: dict = field(default_factory=dict)


class InfoGraphDataBuilder:
    """信息图数据构建器

    根据模板 schema 构建符合要求的 JSON 数据，
    供 Remotion 渲染器使用。

    支持三种信息图模板:
    - ToolComparison: 工具对比
    - WeeklyDigest: 周报速读
    - KnowledgeCard: 知识卡片
    """

    @staticmethod
    def build_tool_comparison(
        title: str,
        tools: list[dict],
        criteria: list[str],
        winner: str,
        cta: str,
    ) -> dict:
        """构建工具对比数据

        Args:
            title: 对比标题
            tools: 工具列表，每个含 name, scores 等
            criteria: 对比维度
            winner: 获胜工具名
            cta: 行动号召

        Returns:
            符合 ToolComparison schema 的数据字典
        """
        return {
            "title": title,
            "tools": tools,
            "criteria": criteria,
            "winner": winner,
            "cta": cta,
        }

    @staticmethod
    def build_weekly_digest(
        episode_number: int,
        news_items: list[dict],
        cta: str,
    ) -> dict:
        """构建周报速读数据

        Args:
            episode_number: 期数
            news_items: 新闻列表，每个含 title, summary, source
            cta: 行动号召

        Returns:
            符合 WeeklyDigest schema 的数据字典
        """
        return {
            "episode_number": episode_number,
            "news_items": news_items,
            "cta": cta,
        }

    @staticmethod
    def build_knowledge_card(
        title: str,
        concept: str,
        steps: list[str],
        applications: list[str],
        cta: str,
    ) -> dict:
        """构建知识卡片数据

        Args:
            title: 标题
            concept: 概念说明
            steps: 步骤列表
            applications: 应用场景
            cta: 行动号召

        Returns:
            符合 KnowledgeCard schema 的数据字典
        """
        return {
            "title": title,
            "concept": concept,
            "steps": steps,
            "applications": applications,
            "cta": cta,
        }


class RemotionRenderer:
    """Remotion 渲染器

    封装 Remotion CLI 调用:
    1. 将数据 JSON 写入临时文件
    2. 调用 `npx remotion render` 命令
    3. 收集输出文件

    测试时注入 mock 的 subprocess_runner。
    """

    def __init__(
        self,
        project_path: str = "",
        subprocess_runner=None,
        config: Optional[dict] = None,
    ):
        """初始化渲染器

        Args:
            project_path: Remotion 项目路径
            subprocess_runner: 子进程执行器（测试时注入 mock）
            config: 渲染器配置
        """
        self._project_path = project_path
        self._runner = subprocess_runner
        self._config = config or {}
        self._output_dir = self._config.get(
            "output_dir",
            tempfile.gettempdir()
        )
        self._remotion_bin = self._config.get("remotion_bin", "npx remotion")

    def render(
        self,
        composition: str,
        data: dict,
        duration: float = 30.0,
        output_path: Optional[str] = None,
    ) -> Optional[RemotionOutput]:
        """渲染信息图视频

        Args:
            composition: Remotion composition 名
            data: 输入数据
            duration: 时长（秒）
            output_path: 输出文件路径

        Returns:
            RemotionOutput 或 None
        """
        video_id = str(uuid.uuid4())[:8]

        if output_path is None:
            output_path = os.path.join(
                self._output_dir,
                f"infograph_{composition}_{video_id}.mp4"
            )

        # 写入数据 JSON
        data_path = os.path.join(
            self._output_dir,
            f"infograph_data_{video_id}.json"
        )

        try:
            with open(data_path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)

            start = time.time()

            # 构建命令
            fps = self._config.get("fps", 30)
            frames = int(duration * fps)

            cmd = [
                *self._remotion_bin.split(),
                "render",
                composition,
                output_path,
                f"--frames=0-{frames}",
                f"--props=@{data_path}",
            ]

            if self._project_path:
                cmd.extend(["--project", self._project_path])

            # 执行
            if self._runner:
                result = self._runner(cmd)
            else:
                result = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=self._config.get("timeout", 300),
                )

            render_time = time.time() - start

            # 检查输出
            if not os.path.exists(output_path):
                logger.error("Remotion: output file not created: %s", output_path)
                return None

            file_size = os.path.getsize(output_path) if os.path.exists(output_path) else 0

            return RemotionOutput(
                video_id=video_id,
                file_path=output_path,
                duration=duration,
                composition=composition,
                render_time=render_time,
                file_size=file_size,
            )

        except subprocess.TimeoutExpired:
            logger.error("Remotion: render timed out for %s", composition)
            return None
        except Exception as e:
            logger.error("Remotion: render failed: %s", e)
            return None
        finally:
            # 清理临时数据文件
            if os.path.exists(data_path):
                try:
                    os.remove(data_path)
                except OSError:
                    pass

    async def render_async(
        self,
        composition: str,
        data: dict,
        duration: float = 30.0,
        output_path: Optional[str] = None,
    ) -> Optional[RemotionOutput]:
        """异步渲染"""
        import asyncio
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(
            None, self.render, composition, data, duration, output_path
        )

    def is_available(self) -> bool:
        """检查 Remotion 是否可用"""
        if self._runner is not None:
            return True  # mock runner 总是可用
        try:
            result = subprocess.run(
                ["npx", "remotion", "--version"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            return result.returncode == 0
        except Exception as e:
            logger.warning("ffmpeg probe failed: %s", e)
            return False
