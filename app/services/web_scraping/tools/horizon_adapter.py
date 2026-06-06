"""
Horizon 适配器 — 每日热点/趋势简报信号源（第 0.5 层）

两种工作模式：
1. 本地文件模式（默认）：读 Horizon 的 data/summaries/ 目录 Markdown 简报，解析为结构化条目
2. MCP 模式（预留）：通过 Horizon MCP Server 获取结构化数据（需外部 MCP 框架连接）

Horizon 仓库：https://github.com/Thysrael/Horizon (MIT, Python 3.11+)
安装：git clone → cd Horizon → uv sync
配置：uv run horizon-wizard（交互式配置兴趣关键词+源）

HorizonItem 字段：
  title, url, heat(float 0-10), source_platform, timestamp, summary, comments_summary
"""

from __future__ import annotations

import re
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional


@dataclass
class HorizonItem:
    """一条热点条目"""
    title: str
    url: str
    heat: float = 0.0          # Horizon AI 评分 0-10
    source_platform: str = ""  # hn / reddit / rss / telegram / github / twitter
    timestamp: str = ""
    summary: str = ""
    comments_summary: str = ""

    def to_dict(self) -> dict:
        return {
            "title": self.title,
            "url": self.url,
            "heat": self.heat,
            "source": self.source_platform,
            "timestamp": self.timestamp,
            "summary": self.summary,
            "comments_summary": self.comments_summary,
        }


class HorizonAdapter:
    """Horizon 热点简报适配器"""

    def __init__(
        self,
        horizon_path: Optional[str] = None,
        proxy_url: str = "http://127.0.0.1:7890",
    ):
        self.horizon_path = Path(
            horizon_path or os.environ.get("HORIZON_PATH", str(Path.home() / "Horizon"))
        )
        self.proxy_url = proxy_url

    # ─── Markdown 解析 ────────────────────────────────────────────

    def _parse_markdown_briefing(self, md_path: Path) -> List[HorizonItem]:
        """
        解析 Horizon 输出的 Markdown 简报文件

        Horizon 简报格式（典型）：
            ## [标题](URL)
            **Score:** 8.5 | **Source:** HN
            摘要文字...
            > 社区讨论摘要
        """
        items = []
        try:
            content = md_path.read_text(encoding="utf-8")
        except Exception:
            return items

        # 按 "## [" 或 "### " 或 "---" 分块，兼容不同 Horizon 版本格式
        blocks = re.split(r"(?=^## \[)|(?=^### \[)", content, flags=re.MULTILINE)

        for block in blocks:
            # 匹配 ## [标题](URL) 格式
            m_title = re.search(r"^##\s*\[(.+?)\]\((.+?)\)", block, re.MULTILINE)
            if not m_title:
                # 兼容 ### 标题 without link
                m_h3 = re.search(r"^###\s+(.+)", block, re.MULTILINE)
                if m_h3:
                    title = m_h3.group(1).strip()
                    # 从块中找第一个 http 链接作为 url
                    m_url = re.search(r"(https?://\S+)", block)
                    url = m_url.group(1) if m_url else ""
                else:
                    continue
            else:
                title = m_title.group(1).strip()
                url = m_title.group(2)

            if not title:
                continue

            # 先去掉 ** 粗体标记，简化后续正则匹配
            block_clean = block.replace("**", "")

            heat = 0.0
            m_heat = re.search(r"Score\s*:\s*(\d+\.?\d*)", block_clean)
            if m_heat:
                heat = float(m_heat.group(1))

            source_platform = ""
            m_src = re.search(r"Source\s*:\s*(\S+)", block_clean)
            if m_src:
                source_platform = m_src.group(1).strip("|* ")

            # 提取摘要：跳过标题行和 Score/Source 行，取前 3-5 行非空文字
            lines = block.split("\n")
            summary_lines = []
            for line in lines:
                stripped = line.strip()
                if not stripped:
                    continue
                if stripped.startswith("#"):
                    continue
                if re.match(r"^\*{0,2}(Score|Source|热度|来源)", stripped, re.IGNORECASE):
                    continue
                if stripped.startswith("> "):
                    # 引用行作为 comments_summary
                    continue
                summary_lines.append(stripped)
                if len(summary_lines) >= 5:
                    break

            summary = " ".join(summary_lines)[:500]

            # 从文件名提取日期（通常 YYYY-MM-DD.md 或 horizon-YYYY-MM-DD.md）
            timestamp = ""
            date_match = re.search(r"(\d{4}-\d{2}-\d{2})", md_path.stem)
            if date_match:
                timestamp = date_match.group(1)

            items.append(HorizonItem(
                title=title,
                url=url,
                heat=heat,
                source_platform=source_platform,
                summary=summary,
                timestamp=timestamp,
            ))

        return items

    # ─── 核心接口 ────────────────────────────────────────────────

    def discover(
        self,
        topic: str = "",
        max_results: int = 20,
        date: Optional[str] = None,
    ) -> List[HorizonItem]:
        """
        发现热点条目

        Args:
            topic: 关键词过滤（可选，空=不过滤）
            max_results: 最大返回条目数
            date: 指定日期 YYYY-MM-DD（可选，默认取最近简报）

        Returns:
            list[HorizonItem]: 按 heat 降序排列的热点条目
        """
        summaries_dir = self.horizon_path / "data" / "summaries"
        if not summaries_dir.exists():
            return []

        # 按修改时间倒序取简报文件
        md_files = sorted(
            summaries_dir.glob("*.md"),
            key=lambda f: f.stat().st_mtime,
            reverse=True,
        )
        if not md_files:
            return []

        # 指定日期 → 筛选文件名含该日期的
        if date:
            dated = [f for f in md_files if date in f.name]
            if dated:
                md_files = dated

        # 最多读 3 份简报，避免拉太多
        all_items: List[HorizonItem] = []
        for md_file in md_files[:3]:
            all_items.extend(self._parse_markdown_briefing(md_file))

        # 按 heat 降序
        all_items.sort(key=lambda x: x.heat, reverse=True)

        # topic 关键词过滤
        if topic:
            kw = topic.lower()
            all_items = [
                item for item in all_items
                if kw in item.title.lower()
                or kw in item.summary.lower()
                or kw in item.source_platform.lower()
            ]

        return all_items[:max_results]

    def discover_urls(
        self,
        topic: str = "",
        max_results: int = 20,
        date: Optional[str] = None,
    ) -> "DiscoveryResult":
        """
        发现热点并返回 DiscoveryResult 格式（兼容 url_discovery 接口）
        """
        from tools.url_discovery import DiscoveryResult

        items = self.discover(topic=topic, max_results=max_results, date=date)
        urls = [item.url for item in items if item.url]
        return DiscoveryResult(
            urls=urls,
            source=f"horizon:{len(items)}_items",
            total_found=len(urls),
        )


# ─── 工厂函数 ──────────────────────────────────────────────────────────

def create_horizon(
    horizon_path: Optional[str] = None,
    proxy_url: str = "http://127.0.0.1:7890",
) -> HorizonAdapter:
    """
    创建 Horizon 适配器实例

    用法:
        horizon = create_horizon()
        items = horizon.discover(topic='AI Agent', max_results=10)
        for item in items:
            print(f'[{item.heat}] {item.title}')
    """
    return HorizonAdapter(horizon_path=horizon_path, proxy_url=proxy_url)
