"""真实采集测试 — 验证 GitHub/HN/Twitter 三源采集"""
import logging
logging.basicConfig(level=logging.INFO, format='%(levelname)s %(name)s: %(message)s')

from app.data.collector_ai_hotspots import AIHotspotCollector

proxy = 'http://127.0.0.1:7890'
collector = AIHotspotCollector(proxy_url=proxy)

# 1) GitHub Trending
print('=== GitHub Trending ===')
gh_items = collector._collect_github()
print(f'Got {len(gh_items)} AI-related repos')
for i in gh_items[:5]:
    print(f'  [{i.source}] {i.title} (score={i.heat_score})')

# 2) Hacker News
print('\n=== Hacker News ===')
hn_items = collector._collect_hn()
print(f'Got {len(hn_items)} AI-related stories')
for i in hn_items[:5]:
    print(f'  [{i.source}] {i.title} (score={i.heat_score})')

# 3) Twitter via Nitter (may be slow)
print('\n=== Twitter (Nitter) ===')
tw_items = collector._collect_twitter()
print(f'Got {len(tw_items)} AI-related posts')
for i in tw_items[:5]:
    print(f'  [{i.source}] @{i.author}: {i.title} (score={i.heat_score})')

print(f'\n=== TOTAL: {len(gh_items) + len(hn_items) + len(tw_items)} hotspots ===')