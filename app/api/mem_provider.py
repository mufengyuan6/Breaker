"""MemDataProvider — 内存数据提供者（默认实现）

为 FastAPI 10 个端点提供有意义的数据，替代空桩 DataProvider。
前端 API 调用将返回与 mock 数据一致的结构化 JSON。

与前端 stores（strategyReport / queue / userProfile）的数据结构保持一致。
"""
from __future__ import annotations

import time
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from app.api.data_provider import DataProvider


# ============== Mock 数据模板 ==============

# 与前端 strategyReport / TopicCard 对齐：
# topic_id（兼容 id）、format/content_type、trend=rising|stable|falling
_MOCK_TOPICS = [
    {
        "id": "t_001",
        "topic_id": "t_001",
        "keyword": "比熊的打工日记",
        "category": "宠物剧情",
        "format": "video",
        "content_type": "video",
        "score": 92,
        "confidence": 0.91,
        "description": "一只叫球球的比熊每天上班挤地铁、被老板骂、午休偷吃零食的治愈日常",
        "summary": "球球今天又迟到了——但它教会了 87 万打工人如何跟生活和解",
        "tags": ["萌宠", "治愈", "打工", "职场", "比熊"],
        "source": "小红书",
        "metrics": {"likes": 78500, "comments": 12400, "shares": 23000, "total": 113900},
        "trend": "rising",
        "trend_pct": 42.3,
    },
    {
        "id": "t_002",
        "topic_id": "t_002",
        "keyword": "柯基的治愈日常",
        "category": "宠物图文",
        "format": "image_text",
        "content_type": "image_text",
        "score": 88,
        "confidence": 0.87,
        "description": "一只叫小短的柯基陪你度过每一天——早安、午安、晚安，每个瞬间都值得收藏",
        "summary": "小短教会你的 10 件小事：关于爱、陪伴和摇尾巴的正确姿势",
        "tags": ["AI 养宠", "图文合集", "治愈", "柯基", "陪伴"],
        "source": "小红书",
        "metrics": {"likes": 63000, "comments": 8900, "shares": 41000, "total": 112900},
        "trend": "rising",
        "trend_pct": 35.1,
    },
    {
        "id": "t_003",
        "topic_id": "t_003",
        "keyword": "流浪猫的逆袭之路",
        "category": "宠物剧情",
        "format": "video",
        "content_type": "video",
        "score": 85,
        "confidence": 0.84,
        "description": "一只被遗弃的橘猫如何从垃圾桶旁一步步走进温暖的家",
        "summary": "从垃圾桶到真皮沙发：一只流浪猫花了一千天才走进我家",
        "tags": ["AI 养宠", "流浪猫", "逆袭", "领养代替购买", "感动"],
        "source": "抖音热搜",
        "metrics": {"likes": 152000, "comments": 28700, "shares": 45000, "total": 225700},
        "trend": "stable",
        "trend_pct": 5.7,
    },
    {
        "id": "t_004",
        "topic_id": "t_004",
        "keyword": "狗狗的暗恋日记",
        "category": "宠物情感",
        "format": "video",
        "content_type": "video",
        "score": 90,
        "confidence": 0.90,
        "description": "一只金毛暗恋楼下柴犬的故事——每天守在电梯门等「她」出现",
        "summary": "一只金毛暗恋一只柴犬的 365 天——结局你猜不到",
        "tags": ["AI 宠物", "暗恋", "金毛", "柴犬", "甜到炸"],
        "source": "抖音热搜",
        "metrics": {"likes": 189000, "comments": 35200, "shares": 56000, "total": 280200},
        "trend": "rising",
        "trend_pct": 58.2,
    },
    {
        "id": "t_005",
        "topic_id": "t_005",
        "keyword": "和宠物告别的24小时",
        "category": "宠物情感",
        "format": "text",
        "content_type": "text",
        "score": 78,
        "confidence": 0.76,
        "description": "用一支笔写下你和它最后的时光——那些没说出口的感谢",
        "summary": "它陪你十年，你送它最后一天",
        "tags": ["宠物", "告别", "情感文案", "纪念", "珍惜"],
        "source": "小红书",
        "metrics": {"likes": 96000, "comments": 31200, "shares": 48000, "total": 175200},
        "trend": "rising",
        "trend_pct": 22.1,
    },
    {
        "id": "t_006",
        "topic_id": "t_006",
        "keyword": "养猫前后的变化",
        "category": "宠物日常",
        "format": "image_text",
        "content_type": "image_text",
        "score": 82,
        "confidence": 0.80,
        "description": "10张图带你见证：一个冷酷人类是怎么被猫驯化成铲屎官的",
        "summary": "养猫前：我有自己的生活。养猫后：猫有我了它自己的生活而我负责当猫的仆人",
        "tags": ["猫奴", "前后对比", "搞笑", "猫主子", "铲屎官"],
        "source": "小红书",
        "metrics": {"likes": 125000, "comments": 8400, "shares": 29000, "total": 162400},
        "trend": "rising",
        "trend_pct": 31.4,
    },
    {
        "id": "t_007",
        "topic_id": "t_007",
        "keyword": "猫猫的古风奇遇",
        "category": "宠物剧情",
        "format": "text",
        "content_type": "text",
        "score": 75,
        "confidence": 0.72,
        "description": "一只现代蓝猫穿越到古代，用猫语谈了一场十六国风的恋爱",
        "summary": "如果猫咪穿越到古风世界——蓝猫大人请自重",
        "tags": ["AI 养宠", "穿越", "古风", "蓝猫", "奇幻"],
        "source": "B 站热门",
        "metrics": {"likes": 48000, "comments": 6500, "shares": 12000, "total": 66500},
        "trend": "falling",
        "trend_pct": -3.8,
    },
]

_MOCK_ENGINES = [
    {"id": "vimax", "name": "ViMax", "type": "video", "status": "active", "supported_styles": ["cinematic", "anime", "realistic"]},
    {"id": "comfyui", "name": "ComfyUI", "type": "image", "status": "active", "supported_styles": ["anime", "realistic", "sketch"]},
    {"id": "remotion", "name": "Remotion", "type": "video", "status": "beta", "supported_styles": ["motion_graphics", "infographic"]},
]

_MOCK_STYLES = [
    {"id": "cinematic", "name": "电影感", "category": "视频", "engines": ["vimax"], "preview_url": ""},
    {"id": "healing_pet", "name": "治愈萌宠", "category": "视频", "engines": ["vimax"], "preview_url": ""},
    {"id": "anime", "name": "二次元", "category": "图像", "engines": ["vimax", "comfyui"], "preview_url": ""},
    {"id": "realistic", "name": "写实", "category": "图像", "engines": ["vimax", "comfyui"], "preview_url": ""},
    {"id": "motion_graphics", "name": "动态图形", "category": "视频", "engines": ["remotion"], "preview_url": ""},
    {"id": "sketch", "name": "手绘", "category": "图像", "engines": ["comfyui"], "preview_url": ""},
    {"id": "infographic", "name": "信息图", "category": "视频", "engines": ["remotion"], "preview_url": ""},
]


class MemDataProvider(DataProvider):
    """内存数据提供者——对接前端 mock 数据结构"""

    def __init__(self):
        super().__init__()
        self._users: Dict[str, dict] = {}
        self._productions: Dict[str, dict] = {}
        self._topics: List[dict] = list(_MOCK_TOPICS)
        # 预置三类生产任务，保证 Screen2 打开即有数据可切换
        now = time.time()
        self._collections: List[dict] = [
            {
                "id": "col_seed_001",
                "collection_id": "col_seed_001",
                "type": "reference_video",
                "title": "干嘛猫 vlog 参考视频",
                "category": "宠物剧情",
                "url": "https://www.douyin.com/video/mock_pet001",
                "source": "import",
                "params": {"style": "healing_pet", "tone": "温暖治愈"},
                "note": "拟人化宠物日常，上班族的情绪投射",
            },
            {
                "id": "col_seed_002",
                "collection_id": "col_seed_002",
                "type": "reference_image",
                "title": "宠物图文排版风格参考",
                "category": "排版参考",
                "url": "https://www.xiaohongshu.com/explore/mock002",
                "source": "manual",
                "params": {"composition": "日系留白"},
                "note": "宠物特写+简短文案+柔和滤镜",
            },
            {
                "id": "col_seed_003",
                "collection_id": "col_seed_003",
                "type": "copywriting_style",
                "title": "走心治愈文案合集",
                "category": "宠物情感",
                "url": "",
                "source": "manual",
                "params": {"copy": "故事体"},
                "note": "先叙事后共鸣，收起最后一句戳中泪点",
            },
        ]
        self._productions = {
            "prod_seed_v1": {
                "production_id": "prod_seed_v1",
                "topic_id": "t_001",
                "topic_keyword": "比熊的打工日记",
                "status": "producing",
                "phase": "phase2",
                "progress": 42,
                "format": "video",
                "content_type": "video",
                "handover": "draft_pending",
                "created_at": now - 120,
                "timeline_clips": [
                    {"duration": 6, "audioDur": 5.0, "buffer": 1.0, "text": "开场：球球今天又迟到了……又是全勤奖没戏的一天", "type": "hook", "widthPercent": 16},
                    {"duration": 14, "audioDur": 11.0, "buffer": 3.0, "text": "剧情：挤地铁被踩尾巴 ｜ 开会时偷吃零食被老板瞪", "type": "story", "widthPercent": 36},
                    {"duration": 12, "audioDur": 9.0, "buffer": 3.0, "text": "转折：同事偷偷帮它完成了报表 ｜ 才发现大家一直在暗暗护着这只笨狗", "type": "twist", "widthPercent": 30},
                    {"duration": 8, "audioDur": 5.0, "buffer": 3.0, "text": "结尾：球球在工位上睡着了，身上盖着同事的小毯子", "type": "ending", "widthPercent": 18},
                ],
            },
            "prod_seed_i1": {
                "production_id": "prod_seed_i1",
                "topic_id": "t_002",
                "topic_keyword": "柯基的治愈日常",
                "status": "producing",
                "phase": "IT-3",
                "progress": 55,
                "format": "image_text",
                "content_type": "image_text",
                "handover": "draft_pending",
                "created_at": now - 90,
                "project_id": "it_seed_i1",
                "style_anchor_url": "mock://prod_seed_i1/p0.png",
                "outline": [
                    {"page_id": "p0", "role": "cover", "title": "柯基的治愈日常｜收藏级",
                     "body": "小短的 10 件小事", "visual_prompt": "cover", "text_on_image": "柯基的治愈日常", "order": 0},
                    {"page_id": "p1", "role": "content", "title": "早安", "body": "每天早上六点半，小短会准时趴在你枕头边上，用湿漉漉的鼻子碰你——这是一种叫「爱」的闹钟",
                     "visual_prompt": "morning", "order": 1},
                    {"page_id": "p2", "role": "content", "title": "散步", "body": "小短最开心的事：叼着比你手掌还短的牵引绳，跑在你前面。它回头看你的时候，眼睛里有光",
                     "visual_prompt": "walk", "order": 2},
                    {"page_id": "p3", "role": "content", "title": "陪伴", "body": "你加班到凌晨，回头发现小短趴在脚边还没睡。它睡眼惺忪的意思就是——「你还没躺下，我怎么能睡」",
                     "visual_prompt": "company", "order": 3},
                    {"page_id": "p4", "role": "cta", "title": "收藏提醒", "body": "转发给也在养宠的那个人——让它知道，你也在等它回家",
                     "visual_prompt": "cta", "order": 4},
                ],
                "assets": {
                    "p0": {"page_id": "p0", "image_url": "mock://prod_seed_i1/p0.png", "status": "ready"},
                    "p1": {"page_id": "p1", "image_url": "mock://prod_seed_i1/p1.png", "status": "ready"},
                    "p2": {"page_id": "p2", "image_url": None, "status": "generating"},
                    "p3": {"page_id": "p3", "image_url": None, "status": "pending"},
                    "p4": {"page_id": "p4", "image_url": None, "status": "pending"},
                },
                "copy_pack": {
                    "title": "柯基的治愈日常｜收藏级",
                    "title_variants": ["柯基的治愈日常｜收藏级", "小短的 10 件小事", "关于柯基你可能不知道的温柔"],
                    "caption": "柯基的治愈日常\n\n早安：每天六点半准时碰醒你\n\n散步：回头看你的眼里都是光\n\n陪伴：你不到床它不睡",
                    "tags": ["#AI养宠", "#柯基", "#治愈日常", "#带毒的温暖"],
                    "cta": "收藏吧，明天翻出来再暖一次",
                    "cover_text": "柯基的治愈日常",
                    "tone": "温暖治愈风",
                    "compliance": {"pass": True, "hits": []},
                },
            },
            "prod_seed_t1": {
                "production_id": "prod_seed_t1",
                "topic_id": "t_005",
                "topic_keyword": "和宠物告别的24小时",
                "status": "producing",
                "phase": "C-2",
                "progress": 30,
                "format": "text",
                "content_type": "text",
                "handover": "draft_pending",
                "created_at": now - 60,
                "project_id": "cp_seed_t1",
                "copy_pack": {
                    "title": "和宠物告别的24小时｜用力爱",
                    "title_variants": [
                        "和宠物告别的24小时｜用力爱",
                        "养宠前请先收藏这篇",
                        "它陪你的时间，只有几十年",
                    ],
                    "content": (
                        "## 和宠物告别的 24 小时\n\n"
                        "昨天下午3点，体检报告出来了。\n\n"
                        "医生说时间已经不多了。\n\n"
                        "回家的路上，它还在对着车窗外摇尾巴，不知道正在发生什么。\n\n"
                        "这24小时里，我做了三件事：\n"
                        "1. 给它做了西兰花煮鸡胸肉——它这辈子最爱吃的\n"
                        "2. 翻出了它小时候刚到我家的照片——那时候毛还没长齐\n"
                        "3. 带它去了每天散步的小公园，它硬是绕了八圈\n\n"
                        "今天我明白了：爱，不是等它走了再怀念，\n"
                        "是它在的时候，每天多摸几下它的头。\n\n"
                        "评论区：你最想对宠物说的一句话"
                    ),
                    "caption": (
                        "## 和宠物告别的24小时\n\n"
                        "医生说时间不多。回家路上它还在摇尾巴。\n\n"
                        "24小时里做了三件事：\n"
                        "1. 做了鸡胸肉\n"
                        "2. 翻旧照片\n"
                        "3. 多逛一圈公园\n\n"
                        "爱不是等它走了再怀念。\n"
                        "评论区：你最想对宠物说什么？"
                    ),
                    "tags": ["#宠物告别", "#珍惜", "#宠主日常"],
                    "cta": "现在就去摸摸你家宠物的头。",
                    "cover_text": "和宠物告别的24小时",
                    "cover_text_variants": ["和宠物告别的24小时", "谁陪你十年"],
                    "tone": "走心催泪风",
                    "compliance": {"pass": True, "hits": []},
                },
                "structure_outline": [
                    {"slot": "hook", "hint": "体检报告"},
                    {"slot": "twist", "hint": "它还不知在笑在摇尾巴"},
                    {"slot": "methods", "hint": "三件事"},
                    {"slot": "golden", "hint": "爱不是等——"},
                    {"slot": "cta", "hint": "现在就去摸摸它"},
                ],
            },
            "prod_seed_done": {
                "production_id": "prod_seed_done",
                "topic_id": "t_004",
                "topic_keyword": "狗狗的暗恋日记",
                "status": "completed",
                "phase": "质量校验",
                "progress": 100,
                "format": "video",
                "content_type": "video",
                "handover": "production_mode",
                "created_at": now - 3600,
                "result": {
                    "video_url": "/mock/video_prod_seed_done.mp4",
                    "duration_sec": 43,
                    "harness_passed": True,
                },
            },
        }

    # ============== 用户相关 ==============

    def get_user_identity(self, user_id: str) -> Optional[dict]:
        return self._users.get(user_id)

    def save_user_interest(self, user_id: str, interests: List[str],
                           likes: List[str], dislikes: List[str]) -> str:
        identity_id = f"identity_{user_id}"
        niche = self._infer_niche(likes)
        self._users[user_id] = {
            "user_id": user_id,
            "niche": niche,
            "style": "cinematic",
            "trust_level": "L1",
            "interests": interests,
            "swipe_likes": likes,
            "swipe_dislikes": dislikes,
        }
        return identity_id

    def _infer_niche(self, likes: List[str]) -> str:
        """根据感兴趣的卡片推断赛道"""
        category_counts: Dict[str, int] = {}
        for topic in self._topics:
            if topic["id"] in likes:
                cat = topic.get("category", "")
                category_counts[cat] = category_counts.get(cat, 0) + 1
        if not category_counts:
            return "AI 宠物剧情"
        return max(category_counts, key=category_counts.get)

    # ============== 选题相关 ==============

    def get_topic_strategy(self, date: str) -> List[dict]:
        return self._topics

    def select_topic(self, topic_id: str, user_id: str) -> str:
        # 找到选题（兼容 id / topic_id）
        topic = None
        for t in self._topics:
            if t.get("id") == topic_id or t.get("topic_id") == topic_id:
                topic = t
                break

        prod_id = f"prod_{uuid.uuid4().hex[:8]}"
        content_type = (topic or {}).get("content_type") or (topic or {}).get("format") or "video"
        self._productions[prod_id] = {
            "production_id": prod_id,
            "topic_id": topic_id,
            "topic_keyword": topic["keyword"] if topic else topic_id,
            "status": "queued",
            "phase": "选题解构",
            "progress": 0,
            "format": content_type,
            "content_type": content_type,
            "created_at": time.time(),
        }
        return prod_id

    # ============== 生产相关 ==============

    def get_production_queue(self) -> dict:
        active, completed, queued = [], [], []
        for pid, p in self._productions.items():
            content_type = p.get("content_type") or p.get("format") or "video"
            # 前端统一认 active；后端 producing/approved 映射为 active 便于 UI
            raw_status = p["status"]
            ui_status = "active" if raw_status in ("producing", "approved", "active") else raw_status
            item = {
                "id": pid,
                "production_id": pid,
                "topic_id": p.get("topic_id", ""),
                "topic_keyword": p["topic_keyword"],
                "status": ui_status,
                "raw_status": raw_status,
                "phase": p.get("phase", ""),
                "progress": p.get("progress", 0),
                "format": content_type,
                "content_type": content_type,
                "handover": p.get("handover", "draft_pending"),
                "timeline_clips": p.get("timeline_clips", []),
                "outline": p.get("outline", []),
                "assets": p.get("assets", {}),
                "style_anchor_url": p.get("style_anchor_url"),
                "copy_pack": p.get("copy_pack"),
                "project_id": p.get("project_id", ""),
                "created_at": p["created_at"],
            }
            if raw_status == "completed":
                item["result"] = p.get("result", {})
                completed.append(item)
            elif raw_status in ("producing", "approved", "active"):
                active.append(item)
            else:
                queued.append(item)
        return {"active": active, "completed": completed, "queue": queued, "total": len(self._productions)}

    def approve_production(self, prod_id: str, user_id: str, notes: str) -> bool:
        if prod_id in self._productions:
            self._productions[prod_id]["status"] = "approved"
            self._productions[prod_id]["reviewer"] = user_id
            self._productions[prod_id]["notes"] = notes
            return True
        return True  # 乐观通过

    def get_style_registry(self) -> dict:
        return {"engines": _MOCK_ENGINES, "styles": _MOCK_STYLES}

    # ============== v5.1 图文 / 文案 生产薄层 ==============

    def _normalize_ct(self, content_type: str) -> str:
        ct = (content_type or "image_text").lower()
        if ct == "image":
            return "image_text"
        if ct not in ("video", "image_text", "text"):
            return "image_text"
        return ct

    def _build_default_outline(self, keyword: str, page_count: int) -> List[dict]:
        page_count = max(3, min(15, int(page_count or 6)))
        pages = [{
            "page_id": "p0",
            "role": "cover",
            "title": f"{keyword}｜必看",
            "body": keyword,
            "visual_prompt": f"3:4 social cover about {keyword}",
            "text_on_image": keyword,
            "order": 0,
        }]
        mid = max(1, page_count - 2)
        for i in range(mid):
            pages.append({
                "page_id": f"p{i + 1}",
                "role": "content",
                "title": f"要点 {i + 1}",
                "body": f"关于{keyword}的第{i + 1}个要点",
                "visual_prompt": f"illustration tip {i + 1} of {keyword}",
                "order": i + 1,
            })
        pages.append({
            "page_id": f"p{page_count - 1}",
            "role": "cta",
            "title": "行动号召",
            "body": f"收藏这篇，从{keyword}开始行动",
            "visual_prompt": f"CTA page for {keyword}",
            "order": page_count - 1,
        })
        return pages[:page_count]

    def _build_image_assets(self, prod_id: str, outline: List[dict],
                            ready_all: bool = True) -> Dict[str, dict]:
        assets: Dict[str, dict] = {}
        for i, page in enumerate(outline):
            pid = page.get("page_id") or f"p{i}"
            if ready_all or i < 2:
                assets[pid] = {
                    "page_id": pid,
                    "image_url": f"mock://{prod_id}/{pid}.png",
                    "status": "ready",
                }
            else:
                assets[pid] = {"page_id": pid, "image_url": None, "status": "pending"}
        return assets

    def _build_image_copy_pack(self, keyword: str, outline: List[dict]) -> dict:
        title = outline[0]["title"] if outline else f"{keyword}｜必看"
        caption = "\n\n".join(p.get("body", "") for p in outline if p.get("body"))
        return {
            "title": title,
            "title_variants": [title, f"{keyword}干货合集", f"关于{keyword}你可能不知道"],
            "caption": caption,
            "tags": [f"#{keyword}", "#干货", "#笔记"],
            "cta": "有用就收藏，下次不迷路",
            "cover_text": (outline[0].get("text_on_image") if outline else keyword) or keyword,
            "cover_text_variants": [title, keyword],
            "tone": "温暖治愈风",
            "compliance": {"pass": True, "hits": [], "block_skip": False},
        }

    def _build_text_copy_pack(self, keyword: str, tone: str = "温暖治愈风") -> dict:
        body = (
            f"## {keyword}\n\n"
            f"很多人在{keyword}上踩过坑。\n\n"
            f"其实关键只有三点：\n"
            f"1. 先明确目标\n"
            f"2. 用可执行的小步骤推进\n"
            f"3. 定期复盘调整\n\n"
            f"记住：慢就是快。\n\n"
            f"你做过哪些尝试？评论区聊聊。"
        )
        return {
            "title": f"{keyword}｜实用笔记",
            "title_variants": [
                f"{keyword}｜实用笔记",
                f"关于{keyword}的3个提醒",
                f"{keyword}避坑指南",
            ],
            "content": body,
            "caption": body,
            "tags": [f"#{keyword}", "#笔记", "#分享"],
            "cta": "有帮助就点个赞",
            "cover_text": keyword,
            "cover_text_variants": [keyword, f"{keyword}干货"],
            "tone": tone or "温暖治愈风",
            "compliance": {"pass": True, "hits": [], "block_skip": False},
        }

    def run_production(self, content_type: str, topic: dict,
                       options: Optional[dict] = None) -> dict:
        options = options or {}
        ct = self._normalize_ct(content_type)
        keyword = (topic or {}).get("keyword") or (topic or {}).get("topic_id") or "未命名选题"
        topic_id = (topic or {}).get("topic_id") or f"t_{uuid.uuid4().hex[:6]}"
        platform = options.get("platform") or (topic or {}).get("platform") or "xiaohongshu"
        prod_id = f"prod_{uuid.uuid4().hex[:8]}"
        project_id = f"{'it' if ct == 'image_text' else 'cp' if ct == 'text' else 'vp'}_{topic_id}"

        record: Dict[str, Any] = {
            "production_id": prod_id,
            "topic_id": topic_id,
            "topic_keyword": keyword,
            "status": "producing",
            "format": ct,
            "content_type": ct,
            "platform": platform,
            "project_id": project_id,
            "handover": "draft_pending",
            "created_at": time.time(),
        }

        if ct == "image_text":
            page_count = int(options.get("page_count") or (topic or {}).get("page_count") or 6)
            auto_confirm = options.get("auto_confirm_outline", True)
            outline = self._build_default_outline(keyword, page_count)
            record["outline"] = outline
            record["page_count"] = len(outline)
            record["aspect_ratio"] = options.get("aspect_ratio") or "3:4"
            record["phase"] = "IT-2"
            record["progress"] = 30
            if auto_confirm:
                assets = self._build_image_assets(prod_id, outline, ready_all=True)
                pack = self._build_image_copy_pack(keyword, outline)
                record["assets"] = assets
                record["style_anchor_url"] = assets.get("p0", {}).get("image_url")
                record["copy_pack"] = pack
                record["phase"] = "IT-5"
                record["progress"] = 100
                record["status"] = "completed"
                record["handover"] = "production_mode"
                record["result"] = {
                    "content_type": "image_text",
                    "export": {
                        "content_type": "image_text",
                        "platform": platform,
                        "pages": [
                            {**p, **(assets.get(p["page_id"]) or {})}
                            for p in outline
                        ],
                        **{k: pack.get(k) for k in (
                            "title", "title_variants", "caption", "tags", "cta", "cover_text", "compliance"
                        )},
                    },
                }
            else:
                record["assets"] = {}
                record["copy_pack"] = None
                record["status"] = "producing"
                record["handover"] = "draft_pending"

            self._productions[prod_id] = record
            return {
                "production_id": prod_id,
                "content_type": ct,
                "status": record["status"],
                "handover": record["handover"],
                "project_id": project_id,
                "message": "image_text run ok" if auto_confirm else "outline ready, awaiting confirm",
                "outline_ready": True,
                "page_count": len(outline),
                "export": (record.get("result") or {}).get("export"),
            }

        if ct == "text":
            tone = options.get("tone") or "温暖治愈风"
            pack = self._build_text_copy_pack(keyword, tone)
            record["copy_pack"] = pack
            record["structure_outline"] = [
                {"slot": "hook", "hint": "痛点"},
                {"slot": "turn", "hint": "转折"},
                {"slot": "methods", "hint": "方法"},
                {"slot": "golden", "hint": "金句"},
                {"slot": "cta", "hint": "CTA"},
            ]
            record["phase"] = "C-3"
            record["progress"] = 100
            record["status"] = "completed"
            record["handover"] = "draft_confirmed"
            if options.get("render_cards"):
                chunks = [c.strip() for c in pack["content"].split("\n\n") if c.strip()]
                record["card_pages"] = [
                    {
                        "page_id": f"card_{i}",
                        "role": "cover" if i == 0 else "content",
                        "title": pack["title"] if i == 0 else f"第{i}页",
                        "body": chunk[:200],
                        "image_url": f"mock://card/{prod_id}/{i}.png",
                        "status": "ready",
                    }
                    for i, chunk in enumerate(chunks[:9])
                ]
            record["result"] = {"content_type": "text", "export": {
                "content_type": "text",
                "platform": platform,
                **pack,
                "card_pages": record.get("card_pages"),
            }}
            self._productions[prod_id] = record
            return {
                "production_id": prod_id,
                "content_type": ct,
                "status": "completed",
                "handover": record["handover"],
                "project_id": project_id,
                "message": "text run ok",
                "outline_ready": False,
                "page_count": 0,
                "export": record["result"]["export"],
            }

        # video：排队即可（真实 Audio-Driven 仍走 EventBus 路径）
        record["phase"] = "queued"
        record["progress"] = 0
        record["status"] = "queued"
        record["handover"] = "draft_pending"
        self._productions[prod_id] = record
        return {
            "production_id": prod_id,
            "content_type": "video",
            "status": "queued",
            "handover": "draft_pending",
            "project_id": project_id,
            "message": "video queued (use EventBus / audio_driven pipeline for full SOP)",
            "outline_ready": False,
            "page_count": 0,
            "export": None,
        }

    def get_production_meta(self, production_id: str) -> dict:
        """WS 用：content_type + outline + assets（未知 id 默认 video 兼容旧路径）"""
        p = self._productions.get(production_id)
        if not p:
            return {
                "production_id": production_id,
                "content_type": "video",
                "status": "producing",
                "phase": "phase1",
                "progress": 0,
                "outline": [],
                "assets": {},
                "page_count": 0,
            }
        ct = p.get("content_type") or p.get("format") or "video"
        if ct == "image":
            ct = "image_text"
        outline = p.get("outline") or []
        return {
            "production_id": production_id,
            "content_type": ct,
            "status": p.get("status", "producing"),
            "phase": p.get("phase"),
            "progress": p.get("progress", 0),
            "outline": outline,
            "assets": dict(p.get("assets") or {}),
            "page_count": len(outline) or int(p.get("page_count") or 0),
            "handover": p.get("handover", "draft_pending"),
            "style_anchor_url": p.get("style_anchor_url"),
        }

    # ============== v6.1 互操作模块 ==============

    def _get_phases_for_ct(self, content_type: str) -> list:
        """返回 content_type 对应的 phases 列表"""
        if content_type == "video":
            return ["phase1", "phase2", "phase3", "phase4", "phase5", "phase6"]
        elif content_type == "image_text":
            return ["IT-1", "IT-2", "IT-3", "IT-4", "IT-5"]
        elif content_type == "text":
            return ["C-1", "C-2", "C-3", "C-4"]
        return []

    def export_timeline(self, production_id: str, format: str = "standard",
                        include_scenes: bool = True) -> Optional[dict]:
        """v6.1: SceneGraph 标准时间线导出（mock）"""
        p = self._productions.get(production_id)
        if not p:
            return None
        ct = p.get("content_type") or p.get("format") or "video"
        timeline = {
            "production_id": production_id,
            "format": format,
            "content_type": ct,
            "scenes": [],
            "scene_count": 0,
            "total_duration": 0.0,
            "assets": dict(p.get("assets") or {}),
        }
        # 如果有 outline 且是图文，构造 mock 场景列表
        outline = p.get("outline") or []
        if outline and ct == "image_text":
            scenes = []
            for idx, page in enumerate(outline):
                scenes.append({
                    "scene_id": page.get("page_id", f"scene_{idx}"),
                    "position": float(idx * 3),
                    "duration": 3.0,
                    "type": "image_text",
                    "content": {
                        "title": page.get("title", ""),
                        "text": page.get("text", ""),
                        "image_prompt": page.get("visual_prompt", ""),
                    },
                })
            timeline["scenes"] = scenes
            timeline["scene_count"] = len(scenes)
            timeline["total_duration"] = float(len(scenes) * 3)
        return {
            "production_id": production_id,
            "format": format,
            "timeline": timeline,
            "scene_count": timeline["scene_count"],
            "total_duration": timeline["total_duration"],
            "status": "exported",
            "message": "timeline exported (mock)",
        }

    def retake_from_phase(self, production_id: str, phase_id: str,
                          options: Optional[dict] = None) -> Optional[dict]:
        """v6.1: Phase 级 Retake（mock — 重置 phase + 级联下游）"""
        p = self._productions.get(production_id)
        if not p:
            return None
        ct = p.get("content_type") or p.get("format") or "video"
        valid_phases = self._get_phases_for_ct(ct)
        if phase_id not in valid_phases:
            return {"error": "phase_not_found"}
        try:
            phase_idx = valid_phases.index(phase_id)
        except ValueError:
            return {"error": "phase_not_found"}
        affected = valid_phases[phase_idx:]
        # 重置状态
        p["phase"] = phase_id
        p["status"] = "retaking"
        p["progress"] = max(0, int((phase_idx / len(valid_phases)) * 100) - 10)
        # 清除下游产出
        p.pop("outline", None)
        p.pop("copy_pack", None)
        p.pop("export_timeline", None)
        return {
            "production_id": production_id,
            "phase_id": phase_id,
            "status": "retake_started",
            "checkpoint_restored": True,
            "affected_phases": affected,
            "message": f"retake from phase {phase_id}, affected {len(affected)} phases",
        }

    def get_cost_breakdown(self, production_id: str) -> Optional[dict]:
        """v6.1: 费用追踪三级下钻（mock）"""
        p = self._productions.get(production_id)
        if not p:
            return None
        ct = p.get("content_type") or p.get("format") or "video"
        # 示例费用结构
        phase_costs = [
            {
                "phase_id": "phase_1_script",
                "phase_name": "脚本生成",
                "cost": 0.05,
                "api_count": 2,
                "tokens": 1500,
            },
            {
                "phase_id": "phase_2_tts",
                "phase_name": "语音合成",
                "cost": 0.01,
                "api_count": 1,
                "tokens": 300,
            },
        ]
        api_calls = [
            {
                "call_id": "call_001",
                "phase_id": "phase_1_script",
                "model": "doubao-pro",
                "tokens": 1000,
                "cost": 0.03,
                "duration_ms": 3200,
                "status": "success",
            },
            {
                "call_id": "call_002",
                "phase_id": "phase_1_script",
                "model": "doubao-pro",
                "tokens": 500,
                "cost": 0.02,
                "duration_ms": 1800,
                "status": "success",
            },
            {
                "call_id": "call_003",
                "phase_id": "phase_2_tts",
                "model": "doubao-tts",
                "tokens": 300,
                "cost": 0.01,
                "duration_ms": 4500,
                "status": "success",
            },
        ]
        total = sum(pc["cost"] for pc in phase_costs)
        return {
            "production_id": production_id,
            "total_cost": total,
            "currency": "CNY",
            "phase_costs": phase_costs,
            "api_calls": api_calls,
            "model": "doubao-pro",
        }

    def apply_page_asset(
        self,
        production_id: str,
        page_id: str,
        image_url: str,
        status: str = "ready",
    ) -> None:
        """WS IT-3 完成后写回 assets（内存）"""
        p = self._productions.get(production_id)
        if not p:
            return
        assets = p.setdefault("assets", {})
        assets[page_id] = {
            "page_id": page_id,
            "image_url": image_url,
            "status": status,
            "model": "mock-t2i-ws",
        }
        ready = sum(
            1 for a in assets.values()
            if isinstance(a, dict) and (a.get("status") == "ready" or a.get("image_url"))
        )
        total = max(len(p.get("outline") or []), len(assets), 1)
        p["progress"] = min(95, int(40 + (ready / total) * 50))
        p["phase"] = "IT-3"
        if ready >= total and p.get("status") == "producing":
            p["progress"] = max(int(p.get("progress") or 0), 90)

    def get_outline(self, production_id: str) -> Optional[dict]:
        p = self._productions.get(production_id)
        if not p:
            return None
        outline = p.get("outline") or []
        return {
            "production_id": production_id,
            "project_id": p.get("project_id", ""),
            "content_type": p.get("content_type") or p.get("format") or "image_text",
            "outline": outline,
            "page_count": len(outline),
            "style_anchor_url": p.get("style_anchor_url"),
            "handover": p.get("handover", "draft_pending"),
            "confirmed": p.get("handover") in ("production_mode", "draft_confirmed")
            or bool(p.get("outline_confirmed")),
        }

    def update_outline(self, production_id: str, outline: List[dict],
                       confirm: bool = False) -> Optional[dict]:
        p = self._productions.get(production_id)
        if not p:
            return None
        if outline:
            p["outline"] = outline
        p["page_count"] = len(p.get("outline") or [])
        if confirm:
            p["outline_confirmed"] = True
            p["handover"] = "production_mode"
            p["phase"] = "IT-3"
            p["progress"] = max(int(p.get("progress") or 0), 50)
            outline_list = p.get("outline") or []
            if not p.get("assets"):
                p["assets"] = self._build_image_assets(
                    production_id, outline_list, ready_all=True,
                )
                p["style_anchor_url"] = (p["assets"].get("p0") or {}).get("image_url")
            if not p.get("copy_pack"):
                p["copy_pack"] = self._build_image_copy_pack(
                    p.get("topic_keyword") or "选题", outline_list,
                )
            p["phase"] = "IT-5"
            p["progress"] = 100
            p["status"] = "completed"
        return self.get_outline(production_id)

    def retake_page(self, production_id: str, page_id: str,
                    new_prompt: Optional[str] = None,
                    keep_style: bool = True) -> Optional[dict]:
        p = self._productions.get(production_id)
        if not p:
            return None
        outline = p.get("outline") or []
        page = next((x for x in outline if x.get("page_id") == page_id), None)
        if page is None and outline:
            # 允许未知 page 时仍 404；空 outline 也可 404
            return None
        if page is None:
            return None
        if keep_style and not p.get("style_anchor_url"):
            return {"error": "style_anchor_required"}
        if new_prompt:
            page["visual_prompt"] = new_prompt
        url = f"mock://{production_id}/{page_id}_retake.png"
        if keep_style and p.get("style_anchor_url"):
            url = f"{url}?anchor=1"
        assets = p.setdefault("assets", {})
        assets[page_id] = {
            "page_id": page_id,
            "image_url": url,
            "status": "ready",
            "model": "mock-t2i-retake",
        }
        return {
            "production_id": production_id,
            "page_id": page_id,
            "image_url": url,
            "status": "ready",
            "keep_style": keep_style,
            "message": "retake ok",
        }

    def get_copy_pack(self, production_id: str) -> Optional[dict]:
        p = self._productions.get(production_id)
        if not p:
            return None
        pack = dict(p.get("copy_pack") or {})
        ct = p.get("content_type") or p.get("format") or "text"
        if ct == "image":
            ct = "image_text"
        if not pack and ct == "image_text":
            pack = self._build_image_copy_pack(
                p.get("topic_keyword") or "选题", p.get("outline") or [],
            )
            p["copy_pack"] = pack
        if not pack and ct == "text":
            pack = self._build_text_copy_pack(p.get("topic_keyword") or "选题")
            p["copy_pack"] = pack
        pages = None
        if ct == "image_text":
            assets = p.get("assets") or {}
            pages = []
            for page in p.get("outline") or []:
                a = assets.get(page.get("page_id"), {})
                pages.append({
                    **page,
                    "image_url": a.get("image_url"),
                    "status": a.get("status", "pending"),
                })
        return {
            "production_id": production_id,
            "content_type": ct,
            "title": pack.get("title", ""),
            "title_variants": pack.get("title_variants") or [],
            "caption": pack.get("caption", ""),
            "content": pack.get("content") or pack.get("caption", ""),
            "tags": pack.get("tags") or [],
            "cta": pack.get("cta", ""),
            "cover_text": pack.get("cover_text", ""),
            "cover_text_variants": pack.get("cover_text_variants") or [],
            "tone": pack.get("tone", ""),
            "compliance": pack.get("compliance") or {"pass": True, "hits": []},
            "notes": pack.get("notes", ""),
            "image_suggestions": pack.get("image_suggestions") or [],
            "card_pages": p.get("card_pages"),
            "pages": pages,
        }

    # ============== 复盘相关 ==============

    def get_weekly_review(self, start: str, end: str) -> dict:
        return {
            "metrics": {
                "total_published": 5,
                "total_plays": 542800,
                "avg_play_rate": 0.41,
                "avg_engagement": 0.062,
                "top_play_rate": 0.68,
                "growth_pct": 28.6,
            },
            "top_topics": [
                {
                    "keyword": "狗狗的暗恋日记",
                    "score": 90,
                    "play_rate": 0.68,
                    "engagement": 0.073,
                    "plays": 168500,
                    "insight": "评论区出现大量'每天等更新'的催更留言，连载 IP 效应初步形成。建议本周继续更新第 3 集以巩固粉丝期待。",
                },
                {
                    "keyword": "比熊的打工日记",
                    "score": 92,
                    "play_rate": 0.52,
                    "engagement": 0.065,
                    "plays": 89800,
                    "insight": "职场治愈型萌宠内容在周三周四播放率最高（打工人最需要治愈的时间点）。建议固定周三更新。",
                },
                {
                    "keyword": "柯基的治愈日常",
                    "score": 82,
                    "play_rate": 0.47,
                    "engagement": 0.058,
                    "plays": 72000,
                    "insight": "早起 / 晚睡两个时间段互动率最高，用户习惯睡前翻宠物图文当「电子布洛芬」。建议早晚双发。",
                },
            ],
            "suggestions": [
                {
                    "id": "s_001",
                    "action": "increase",
                    "target": "狗狗暗恋系列",
                    "reason": "播放率 0.68 远超均值 0.41，日增粉丝 800+，建议每周增加 1 集更新。",
                    "priority": "high",
                },
                {
                    "id": "s_002",
                    "action": "optimize",
                    "target": "ball_the_dog IP 眼馋率",
                    "reason": "比熊 IP '球球'已连续 4 集出现在 trending 标签里，建议固定放出比熊角色为头像昵称，强化记忆点。",
                    "priority": "high",
                },
                {
                    "id": "s_003",
                    "action": "experiment",
                    "target": "发布时机",
                    "reason": "周三晚 21-23 点发布的宠物内容评论互动率高出均值 26%，周四中午 12 点的草稿发布率为 0。",
                    "priority": "medium",
                },
                {
                    "id": "s_004",
                    "action": "reduce",
                    "target": "古风猫猫剧集",
                    "reason": "古风穿越类剧情播放率持续走低（-3.8%），建议暂停 2 周，重新评估视觉风格。",
                    "priority": "low",
                },
            ],
        }

    def apply_suggestions(self, suggestion_ids: List[str], user_id: str) -> int:
        return len(suggestion_ids)

    # ============== 数据源状态（V2 新增） ==============

    def get_data_sources(self) -> List[dict]:
        """返回数据源熔断器状态（Screen 1 顶部指示器）"""
        return [
            {
                "name": "蝉妈妈",
                "type": "hot_search",
                "status": "ok",
                "circuit": "CLOSED",
                "failure_count": 0,
                "last_call_latency_ms": 312,
                "since": int(time.time() - 86400),
            },
            {
                "name": "百度热搜",
                "type": "hot_search",
                "status": "degraded",
                "circuit": "HALF_OPEN",
                "failure_count": 2,
                "last_call_latency_ms": 1520,
                "since": int(time.time() - 3600),
            },
            {
                "name": "小红书趋势",
                "type": "social_trend",
                "status": "ok",
                "circuit": "CLOSED",
                "failure_count": 0,
                "last_call_latency_ms": 198,
                "since": int(time.time() - 43200),
            },
            {
                "name": "抖音热搜",
                "type": "social_trend",
                "status": "ok",
                "circuit": "CLOSED",
                "failure_count": 0,
                "last_call_latency_ms": 245,
                "since": int(time.time() - 21600),
            },
            {
                "name": "Google Trends",
                "type": "search_index",
                "status": "ok",
                "circuit": "CLOSED",
                "failure_count": 0,
                "last_call_latency_ms": 480,
                "since": int(time.time() - 7200),
            },
        ]

    # ============== 生产溯源（V2 新增） ==============

    def get_lineage(self, task_id: str) -> dict:
        """返回指定 task_id 的完整血缘链（四阶段 mock）"""
        if not task_id.startswith("prod_"):
            return {"task_id": task_id, "records": [], "total_steps": 0}

        now = datetime.now().isoformat()
        return {
            "task_id": task_id,
            "records": [
                {
                    "phase": 1,
                    "step": "topic_deconstruction",
                    "inputs": {"topic_id": "t_001", "keyword": "比熊的打工日记", "market": "cn"},
                    "output": f"script:{task_id}",
                    "metadata": {"script_len": 312, "prompt_ver": "v2.1"},
                    "timestamp": now,
                },
                {
                    "phase": 2,
                    "step": "storyboard",
                    "inputs": {"script": "球球今天又迟到了...但同事偷偷帮它做了报表"},
                    "output": f"scene_graph:{task_id}",
                    "metadata": {"scene_count": 6, "template_name": "情感宠物短剧"},
                    "timestamp": now,
                },
                {
                    "phase": 3,
                    "step": "render",
                    "inputs": {"scene_graph": f"scene_graph:{task_id}", "render_engine": "vimax", "template_name": "情感宠物短剧"},
                    "output": f"video:{task_id}",
                    "metadata": {"render_engine": "vimax", "duration_sec": 43},
                    "timestamp": now,
                },
                {
                    "phase": 4,
                    "step": "harness",
                    "inputs": {"video": f"video:{task_id}"},
                    "output": f"final:{task_id}",
                    "metadata": {"harness_passed": True, "L0_asset": "OK", "L4_platform": "OK"},
                    "timestamp": now,
                },
            ],
            "total_steps": 4,
        }

    # ============== 功能权限（V2 新增） ==============

    def get_feature_flags(self, user_id: str) -> dict:
        """返回当前用户的功能开关状态（L1/L2/L3 mock）"""
        return {
            "trust_level": "L1",
            "flags": {
                # v2 已有
                "auto_publish": False,
                "auto_next_topic": False,
                "skip_checkpoint_a": False,
                "skip_checkpoint_b": False,
                "ab_test_auto_apply": False,
                "shadow_test_enabled": False,
                "batch_production": True,
                "auto_maintain_style": False,
                # v3 新增
                "cost_aware_routing": False,
                "llm_cache_enabled": True,
                "pre_llm_guard": True,
                "in_llm_guard": True,
                "trace_enabled": False,
            },
        }

    # ============== v3 新增：安全过滤 ==============

    def get_guard_status(self) -> dict:
        """返回 Pre-LLM Guard 拦截统计"""
        return {
            "total_checked": 128,
            "blocked_count": 3,
            "blocked_by_reason": {
                "copyright": 1,
                "sensitive": 1,
                "injection": 1,
            },
            "guard_active": True,
        }

    # ============== v3 新增：LLM 路由 ==============

    def get_llm_route_status(self) -> dict:
        """返回 Cost-Aware Router 当前配置"""
        return {
            "enabled": False,  # L1 默认关闭
            "available_tiers": ["high", "medium", "low", "fallback"],
            "task_types": ["script_generation", "topic_scoring",
                          "attribution_analysis", "translation"],
        }

    # ============== v3 新增：全链路追踪 ==============

    def get_trace(self, trace_id: str) -> dict:
        """返回某 trace_id 的完整调用链"""
        if not trace_id.startswith("trace_"):
            return {}
        now = datetime.now().isoformat()
        return {
            "trace_id": trace_id,
            "overview": {
                "start": now,
                "user_id": "demo_user",
                "event_chain": ["DATA_COLLECTED", "TOPIC_SELECTED",
                               "PRODUCTION_STARTED"],
                "status": "in_progress",
                "last_step": "phase1_script",
            },
            "steps": [
                {
                    "step_name": "data_collected",
                    "status": "completed",
                    "metadata": {"sources": ["蝉妈妈", "百度热搜"], "total_items": 15},
                    "timestamp": now,
                },
                {
                    "step_name": "topic_scoring",
                    "status": "completed",
                    "metadata": {"topics_evaluated": 5, "recommended": 3},
                    "timestamp": now,
                },
                {
                    "step_name": "phase1_script",
                    "status": "completed",
                    "metadata": {"model": "gpt-4o-mini", "l0_passed": True},
                    "timestamp": now,
                },
            ],
        }

    # ============== v3 新增：分层记忆 ==============

    def get_short_memory(self, user_id: str, memory_type: str,
                         limit: int = 20) -> dict:
        """返回 Redis 短期记忆 mock 数据"""
        now = datetime.now().isoformat()
        items = [
            {
                "timestamp": now,
                "action": "swipe_like",
                "card_id": "card_002",
                "niche": "宠物情感",
            },
            {
                "timestamp": now,
                "action": "topic_selected",
                "topic_id": "t_004",
                "keyword": "狗狗的暗恋日记",
            },
            {
                "timestamp": now,
                "action": "production_approved",
                "production_id": "prod_abc123",
            },
        ]
        return {"items": items[:limit], "total": len(items)}

    def get_long_memory(self, user_id: str, memory_type: str,
                        limit: int = 20) -> dict:
        """返回 MySQL 长期记忆 mock 数据"""
        now = datetime.now().isoformat()
        items = [
            {
                "content": {
                    "topic_id": "t_004",
                    "keyword": "狗狗的暗恋日记",
                    "attribution_result": {
                        "summary": "暗恋剧情类内容播放率 0.68 为所有类型最高，强情感钩+悬念结构是主要驱动力",
                        "factors": ["情感共鸣（暗恋/等待主题）", "IP 连续性（金毛角色固定）"],
                    },
                    "user_action": "reviewed",
                },
                "created_at": now,
            },
            {
                "content": {
                    "niche": "AI 宠物剧情",
                    "weight": 0.85,
                    "sample_count": 18,
                    "trend": "rising",
                },
                "created_at": now,
            },
        ]
        return {"items": items[:limit], "total": len(items)}

    # ============== v4 新增：个人专属推荐 ==============

    def get_personal_recommend(self, user_id: str) -> dict:
        """基于 ProfileEngine 偏好向量返回个性化选题推荐"""
        now = datetime.now().isoformat()
        seed = sum(ord(c) for c in user_id) % 3
        recs = [
            {
                "topic_id": "t_rec_001",
                "keyword": "狗狗的暗恋日记_第3集",
                "score": 89,
                "reason": "前两集累计播放 168K，催更评论超 3K，本周续集需求最高",
                "tags": ["暗恋", "金毛", "催更", "续集"],
                "confidence": 0.87,
            },
            {
                "topic_id": "t_rec_002",
                "keyword": "一只德牧保护小主人的瞬间",
                "score": 85,
                "reason": "与你的高互动历史内容同属「守护/陪伴」主题",
                "tags": ["德牧", "守护", "儿童", "治愈"],
                "confidence": 0.82,
            },
            {
                "topic_id": "t_rec_003",
                "keyword": "留守宠物和回老家过年的主人重逢",
                "score": 78,
                "reason": "春节档情感内容搜索量周增 300%，建议提前预热抢流量",
                "tags": ["留守宠物", "重逢", "春节", "泪目"],
                "confidence": 0.71,
            },
        ]
        reasons = {
            0: "你的比熊打工系列持续上升，本周推荐推出暗恋续集固粉。",
            1: "你的内容最核心的共鸣点是'陪伴'，德牧守护主题最大化这一点。",
            2: "你的受众在经历春节档的情绪热度，留守宠重逢是高转化长尾选题。",
        }
        return {
            "recommendations": [recs[seed]] + recs[(seed + 1) % 3:],
            "reason": reasons.get(seed, reasons[0]),
            "timestamp": now,
        }

    def confirm_draft(self, production_id: str, user_id: str,
                      confirmed: bool, edits: List[dict]) -> dict:
        # Director 对话式修改（edits 含 director_cmd）
        director_cmds = [
            e.get("command", "") for e in (edits or [])
            if isinstance(e, dict) and (e.get("type") == "director_cmd" or e.get("command"))
        ]
        if not confirmed and director_cmds:
            cmd = director_cmds[0]
            if production_id in self._productions:
                self._productions[production_id]["last_director_cmd"] = cmd
            return {
                "status": "editing",
                "mode": "draft_pending",
                "message": f"已收到修改指令「{cmd[:40]}」，正在局部调整预览…",
            }
        if confirmed:
            if production_id in self._productions:
                self._productions[production_id]["status"] = "producing"
                self._productions[production_id]["handover"] = "production_mode"
            return {
                "status": "confirmed",
                "mode": "production_mode",
                "message": f"初稿 {production_id} 已确认，进入生产模式。"
                    + (f" 收到 {len(edits)} 条修改意见。" if edits else ""),
            }
        return {"status": "rejected", "mode": "draft_pending",
                "message": "初稿已退回，可重新生成。"}

    def get_works_list(self, user_id: str, status: str = "all",
                       page: int = 1, limit: int = 20) -> dict:
        now = datetime.now().isoformat()
        works = [
            {
                "id": "w_001", "title": "球球今天又迟到了｜打工日记第2集",
                "topic_keyword": "比熊的打工日记", "status": "published",
                "platform": "douyin", "published_at": "2026-07-15T20:00:00",
                "metrics": {"plays": 185000, "likes": 32000, "comments": 4500, "shares": 8200},
                "thumbnail_url": "/mock/thumb_w001.png",
            },
            {
                "id": "w_002", "title": "一只金毛暗恋一只柴犬的365天",
                "topic_keyword": "狗狗的暗恋日记", "status": "published",
                "platform": "xiaohongshu", "published_at": "2026-07-14T19:30:00",
                "metrics": {"plays": 168500, "likes": 28900, "comments": 6100, "shares": 14300},
                "thumbnail_url": "/mock/thumb_w002.png",
            },
            {
                "id": "w_003", "title": "柯基的治愈日常｜早安小短",
                "topic_keyword": "柯基的治愈日常", "status": "draft",
                "platform": "", "published_at": None, "metrics": {},
                "thumbnail_url": "/mock/thumb_w003.png",
            },
            {
                "id": "w_004", "title": "流浪猫翻身记——垃圾桶边的故事",
                "topic_keyword": "流浪猫的逆袭之路", "status": "scheduled",
                "platform": "douyin", "published_at": "2026-07-18T20:00:00",
                "metrics": {}, "thumbnail_url": "/mock/thumb_w004.png",
            },
            {
                "id": "w_005", "title": "我家的猫把自己和我的狗绑在一起",
                "topic_keyword": "猫猫的双胞胎友谊", "status": "failed",
                "platform": "", "published_at": None, "metrics": {},
                "thumbnail_url": "/mock/thumb_w005.png",
            },
        ]
        if status != "all":
            works = [w for w in works if w["status"] == status]
        return {"works": works, "total": len(works)}

    def schedule_content(self, work_id: str, req) -> dict:
        return {"status": "scheduled"}

    def get_profile(self, user_id: str, account_id: str = "default") -> dict:
        return {
            "stage": 2, "stage_label": "transition",
            "preference_vector": {
                "color_weights": {"暖色": 0.89, "冷色": 0.32},
                "copy_weights": {"故事体": 0.84, "清单体": 0.41, "情感风": 0.76},
                "theme_scores": {"宠物剧情": 91, "宠物情感": 82, "萌宠治愈": 78},
                "editable_permeability": 0.30, "trust_decay_rate": 0.05,
            },
            "theme_context": {
                "primary": "AI 宠物剧情",
                "secondary": "宠物情感文案",
                "exploring": "萌宠MV",
                "last_updated": datetime.now().isoformat(), "source_count": 15,
            },
            "alpha_preset": "balanced",
        }

    def get_collections(self, user_id: str, account_id: str = "default") -> dict:
        """收藏偏好库列表（Screen5）"""
        items = list(getattr(self, "_collections", []) or [])
        return {
            "collections": items,
            "total": len(items),
            "user_id": user_id,
            "account_id": account_id,
        }

    def add_collection(self, user_id: str, account_id: str,
                       collection_type: str, content: dict) -> dict:
        collection_id = f"col_{uuid.uuid4().hex[:8]}"
        is_external = content.get("url", "").startswith("http")
        item = {
            "id": collection_id,
            "collection_id": collection_id,
            "type": collection_type,
            "title": (content.get("note") or content.get("url") or collection_id)[:40],
            "category": content.get("theme") or content.get("category") or "其他",
            "url": content.get("url", ""),
            "source": "import" if is_external else "manual",
            "params": content.get("params"),
            "note": content.get("note", ""),
        }
        if not hasattr(self, "_collections") or self._collections is None:
            self._collections = []
        if not is_external:
            self._collections.append(item)
        return {
            "collection_id": collection_id,
            "imported": False,
            "requires_confirmation": is_external,
            "auto_config": {
                "style": content.get("style", "cinematic"),
                "theme": content.get("theme", "AI绘画"),
                "tone": content.get("tone", "专业"),
            } if not is_external else {},
            "categories": ["AI绘画", "风格参考"] if not is_external else [],
        }

    def confirm_import(self, user_id: str, import_id: str,
                       selected_dimensions: List[str], confirmed: bool) -> dict:
        if confirmed:
            return {
                "status": "confirmed",
                "preference_updated": {
                    "theme_scores": {"AI绘画": 88},
                    "source": "external_import",
                },
            }
        return {"status": "cancelled", "preference_updated": {}}

    def get_penetration(self, user_id: str, penetration_type: str,
                        account_id: str = "default") -> dict:
        prompts = {
            "theme": {
                "content": "你最近收藏了 3 条「柯基的治愈日常」内容，要试试这个主题吗？",
                "options": [
                    {"label": "试试看", "action": "adopt", "value": "柯基治愈日常"},
                    {"label": "不感兴趣", "action": "dismiss", "value": ""},
                    {"label": "稍后再说", "action": "snooze", "value": ""},
                ],
                "confidence": 0.82,
            },
            "style": {
                "content": "你收藏的参考内容偏向「治愈萌宠手绘风」，要不要切换？",
                "options": [
                    {"label": "切换风格", "action": "adopt", "value": "healing_pet"},
                    {"label": "保持现状", "action": "dismiss", "value": ""},
                ],
                "confidence": 0.76,
            },
            "platform": {
                "content": "宠物情感内容在小红书日记发布率更高（评论情感质量最高），建议优先发布小红书。",
                "options": [
                    {"label": "优先小红书", "action": "adopt", "value": "xiaohongshu"},
                    {"label": "同时发布", "action": "expand", "value": "multi"},
                    {"label": "保持现状", "action": "dismiss", "value": ""},
                ],
                "confidence": 0.71,
            },
        }
        data = prompts.get(penetration_type, prompts["theme"])
        data["trigger_state"] = "recommend"
        return data

    def set_alpha_preset(self, user_id: str, preset: str) -> dict:
        weight_maps = {
            "cautious": {"explicit": 1.5, "inferred": 0.8, "initial": 0.5},
            "balanced": {"explicit": 1.5, "inferred": 1.0, "initial": 0.7},
            "aggressive": {"explicit": 1.5, "inferred": 1.2, "initial": 0.9},
        }
        return {"weights": weight_maps.get(preset, weight_maps["balanced"])}