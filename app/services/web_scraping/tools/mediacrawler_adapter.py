"""
MediaCrawler 适配器 — 公开内容/评论采集（第 2.5 层）

MediaCrawler 是基于 Playwright 的社交媒体爬虫项目，覆盖：
  小红书 / 抖音 / 快手 / B站 / 微博 / 贴吧 / 知乎

仓库：https://github.com/NanmiCoder/MediaCrawler (48k stars)
Python: 3.9.6+，依赖 Playwright

集成方式：子进程调用 main.py（不安装为 Python 库，避免依赖冲突）
  - 支持的命令：
      python main.py --platform xhs --lt qrcode --type search    # 关键词搜索
      python main.py --platform xhs --lt qrcode --type detail     # 指定帖子ID
  - 配置文件：config/base_config.py 设 ENABLE_GET_COMMENTS 等开关
  - 输出：data/ 目录下的 CSV/JSON

适配器职责：
  1. 把 toolkit 统一的平台参数映射到 MediaCrawler 命令行参数
  2. 子进程执行 + 解析 JSON 输出
  3. 把结果装回 toolkit 标准 dict 格式

使用前提：
  - 用户已 clone MediaCrawler 仓库到本地
  - 已 pip install -r requirements.txt + playwright install
  - 通过环境变量 MEDIACRAWLER_PATH 指定仓库路径（默认 ~/MediaCrawler）

不安装也不影响 toolkit 运行——调度器会自动跳过此层。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

# 平台名映射：toolkit 内部命名 → MediaCrawler --platform 参数
PLATFORM_MAP = {
    "小红书": "xhs",
    "xhs": "xhs",
    "抖音": "dy",
    "douyin": "dy",
    "快手": "ks",
    "kuaishou": "ks",
    "B站": "bili",
    "bilibili": "bili",
    "微博": "wb",
    "weibo": "wb",
    "贴吧": "tieba",
    "tieba": "tieba",
    "知乎": "zhihu",
    "zhihu": "zhihu",
}

# 爬取类型：search=关键词搜索 / detail=指定帖子ID
CRAWL_TYPE_MAP = {
    "search": "search",
    "detail": "detail",
    "creator": "creator",  # 创作者主页
}


class MediaCrawlerAdapter:
    """MediaCrawler 子进程适配器"""

    def __init__(
        self,
        repo_path: Optional[str] = None,
        python_exe: Optional[str] = None,
        login_type: str = "qrcode",   # qrcode / cookie / phone
        enable_comments: bool = True,
        save_format: str = "json",
        save_path: Optional[str] = None,
        timeout: int = 600,           # 子进程最长 10 分钟（扫码登录需要时间）
    ):
        self.repo_path = Path(
            repo_path or os.environ.get("MEDIACRAWLER_PATH", str(Path.home() / "MediaCrawler"))
        )
        self.python_exe = python_exe or sys.executable
        self.login_type = login_type
        self.enable_comments = enable_comments
        self.save_format = save_format
        self.save_path = save_path
        self.timeout = timeout
        self._checked = False

    # ─── 可用性检查 ────────────────────────────────────────────────

    def is_available(self) -> bool:
        """检查 MediaCrawler 是否已安装到本地"""
        if self._checked:
            return self._available
        self._checked = True

        if not self.repo_path.exists():
            self._available = False
            return False

        main_py = self.repo_path / "main.py"
        if not main_py.exists():
            self._available = False
            return False

        self._available = True
        return True

    # ─── 平台/类型映射 ────────────────────────────────────────────

    @staticmethod
    def _map_platform(platform: str) -> str:
        return PLATFORM_MAP.get(platform, platform)

    # ─── 内部：子进程执行 ──────────────────────────────────────────

    def _run(
        self,
        platform: str,
        crawl_type: str = "search",
        keywords: Optional[str] = None,
        post_ids: Optional[List[str]] = None,
        extra_args: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """执行 MediaCrawler 子进程"""
        if not self.is_available():
            return {
                "success": False,
                "error": f"MediaCrawler 仓库未找到: {self.repo_path}",
                "platform": platform,
            }

        cmd = [
            self.python_exe, "main.py",
            "--platform", platform,
            "--lt", self.login_type,
            "--type", crawl_type,
        ]

        if keywords and crawl_type == "search":
            # MediaCrawler 通过环境变量或 config 文件传关键词
            # 这里通过 --keywords 参数（如果支持）或环境变量
            cmd.extend(["--keywords", keywords])

        if post_ids and crawl_type == "detail":
            cmd.extend(["--post-ids", ",".join(post_ids)])

        if extra_args:
            cmd.extend(extra_args)

        # 执行结果默认保存在 data/ 目录
        data_dir = self.repo_path / "data"
        if self.save_path:
            data_dir = Path(self.save_path)
        data_dir.mkdir(parents=True, exist_ok=True)

        try:
            # 注意：扫码登录模式下需要 TTY，子进程可能要用户在终端扫二维码
            # 这里建议用户先在仓库目录手动跑一次完成登录缓存，再让本适配器调用
            result = subprocess.run(
                cmd,
                cwd=str(self.repo_path),
                capture_output=True,
                text=True,
                timeout=self.timeout,
                encoding="utf-8",
                errors="replace",
            )
            if result.returncode != 0:
                return {
                    "success": False,
                    "error": result.stderr[:500] or result.stdout[:500],
                    "platform": platform,
                    "returncode": result.returncode,
                }
        except subprocess.TimeoutExpired:
            return {
                "success": False,
                "error": f"子进程超时 ({self.timeout}s)",
                "platform": platform,
            }
        except Exception as e:
            return {
                "success": False,
                "error": str(e),
                "platform": platform,
            }

        # 解析输出文件（JSON）
        outputs = self._parse_output_files(platform, data_dir)
        return {
            "success": True,
            "platform": platform,
            "crawl_type": crawl_type,
            "results": outputs,
            "raw_stdout": result.stdout[:1000],
        }

    def _parse_output_files(self, platform: str, data_dir: Path) -> List[Dict]:
        """解析 MediaCrawler 输出的 JSON 文件"""
        outputs = []
        # MediaCrawler 默认按平台+日期生成文件，如 xhs_2026-07-26.json
        candidates = list(data_dir.glob(f"{platform}*.json")) + list(data_dir.glob(f"*{platform}*.json"))

        for jf in candidates:
            try:
                with open(jf, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, list):
                    outputs.extend(data)
                elif isinstance(data, dict):
                    if "data" in data and isinstance(data["data"], list):
                        outputs.extend(data["data"])
                    else:
                        outputs.append(data)
            except Exception:
                continue

        return outputs

    # ─── 公开接口 ─────────────────────────────────────────────────

    def search(
        self,
        platform: str,
        keywords: str,
        max_results: int = 20,
    ) -> Dict[str, Any]:
        """关键词搜索帖子"""
        return self._run(
            platform=self._map_platform(platform),
            crawl_type="search",
            keywords=keywords,
            extra_args=["--max-results", str(max_results)] if max_results else None,
        )

    def get_posts(
        self,
        platform: str,
        post_ids: List[str],
    ) -> Dict[str, Any]:
        """按帖子ID列表获取详情"""
        return self._run(
            platform=self._map_platform(platform),
            crawl_type="detail",
            post_ids=post_ids,
        )

    def get_comments(
        self,
        platform: str,
        post_ids: Optional[List[str]] = None,
        keywords: Optional[str] = None,
        max_results: int = 100,
    ) -> Dict[str, Any]:
        """
        采集评论（评论采集开关在 MediaCrawler config 中开启）

        Args:
            platform: 平台名（小红书/抖音/...）
            post_ids: 帖子ID列表（detail 模式）
            keywords: 关键词（search 模式，先搜帖子再采评论）
            max_results: 最大评论数

        Returns:
            dict: 评论采集结果
        """
        crawl_type = "detail" if post_ids else "search"
        return self._run(
            platform=self._map_platform(platform),
            crawl_type=crawl_type,
            keywords=keywords,
            post_ids=post_ids,
            extra_args=["--comments", "--max-comments", str(max_results)],
        )

    def get_creator_posts(
        self,
        platform: str,
        creator_id: str,
    ) -> Dict[str, Any]:
        """采集指定创作者主页的帖子"""
        return self._run(
            platform=self._map_platform(platform),
            crawl_type="creator",
            extra_args=["--creator-id", creator_id],
        )


# ─── 工厂函数 ──────────────────────────────────────────────────────────

def create_mediacrawler(
    repo_path: Optional[str] = None,
    login_type: str = "qrcode",
    enable_comments: bool = True,
    save_format: str = "json",
    timeout: int = 600,
) -> MediaCrawlerAdapter:
    """
    创建 MediaCrawler 适配器实例

    用法:
        mc = create_mediacrawler()
        if mc.is_available():
            result = mc.get_comments(platform='小红书', keywords='AI 绘画')
    """
    return MediaCrawlerAdapter(
        repo_path=repo_path,
        login_type=login_type,
        enable_comments=enable_comments,
        save_format=save_format,
        timeout=timeout,
    )
