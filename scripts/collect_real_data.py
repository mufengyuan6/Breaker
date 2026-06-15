"""真实数据采集脚本 — AI知识传播赛道

依赖：平行网代理 127.0.0.1:7890 已开启
数据源：GitHub API + Hacker News API + Twitter/Nitter RSS
"""
import asyncio
import json
import logging
import sys
from pathlib import Path

# 确保项目根目录在 path 中
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

logging.basicConfig(
    level=logging.INFO,
    format='%(levelname)s %(name)s: %(message)s',
)

from app.agents.data_collection_agent import DataCollectionAgent
from app.data.collector_ai_hotspots import AIHotspotCollector
from app.event_bus import EventBus

logger = logging.getLogger(__name__)


async def main():
    logger.info("=== Breaker 真实数据采集测试 ===")

    bus = EventBus()

    agent = DataCollectionAgent(bus=bus)
    collector = AIHotspotCollector(proxy_url="http://127.0.0.1:7890")
    agent.add_collector(collector)

    logger.info("开始采集（GitHub + HN + Twitter/Nitter）...")
    data = await agent.collect_once()

    print("\n" + "=" * 60)
    print(f"  总采集热点: {len(data.hot_topics)}")
    print(f"  来源统计: {data.source_stats}")
    print(f"  搜索趋势: {data.search_trends}")
    print(f"  采集时间: {data.collected_at}")
    print("=" * 60)

    if data.hot_topics:
        print("\n📋 热点列表:")
        for i, topic in enumerate(data.hot_topics):
            print(f"\n  [{i+1}] {topic.title}")
            print(f"      来源: {topic.source} | 热度: {topic.heat_score:.0f}")
            print(f"      标签: {', '.join(topic.tags)}")
            print(f"      链接: {topic.url}")
    else:
        print("\n⚠️ 未采集到热点（网络问题或数据源无响应）")

    # 保存结果
    out_dir = Path("data_out")
    out_dir.mkdir(exist_ok=True)
    out_file = out_dir / f"hotspots_{data.collected_at.strftime('%Y%m%d_%H%M%S')}.json"
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump({
            "collected_at": data.collected_at.isoformat(),
            "total": len(data.hot_topics),
            "source_stats": data.source_stats,
            "topics": [
                {
                    "id": t.id,
                    "title": t.title,
                    "source": t.source,
                    "heat_score": t.heat_score,
                    "tags": t.tags,
                    "url": t.url,
                }
                for t in data.hot_topics
            ]
        }, f, ensure_ascii=False, indent=2)
    print(f"\n💾 结果已保存: {out_file}")


if __name__ == "__main__":
    asyncio.run(main())