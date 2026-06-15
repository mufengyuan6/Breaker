"""CollectionManager — 收藏偏好库（Design v4 §2.7）

收藏 = 结构化的创作偏好，不是书签。
收藏→渗透链路：收藏参数直接注入生产流程。

核心职责:
- 收藏管理：添加/查询/分类收藏项
- 导入确认：半输入半引导的偏好维度选择
- 渗透数据：按渗透类型返回相关收藏参数
"""

from typing import List, Dict, Optional
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
import logging

logger = logging.getLogger(__name__)


class CollectionType(Enum):
    TOPIC = "topic"                # 选题收藏
    TEMPLATE_PARAMS = "template_params"  # 滤镜/调色/风格/文案结构参数
    EXTERNAL_REF = "external_ref"   # 别人的作品/截图/链接
    OWN_BEST = "own_best"           # 自己表现好的作品


@dataclass
class CollectionItem:
    id: str
    user_id: str
    account_id: str = ""
    collection_type: CollectionType = CollectionType.EXTERNAL_REF
    content: Optional[Dict] = None
    preference_tags: List[str] = field(default_factory=list)
    auto_categories: List[str] = field(default_factory=list)
    source: str = "explicit"  # explicit / inferred
    created_at: datetime = field(default_factory=datetime.now)

    def __post_init__(self):
        if self.content is None:
            self.content = {}


class CollectionManager:
    """收藏偏好池

    收藏 = 结构化的创作偏好，不是书签。
    每个收藏项带 preference_tags（用户选择）+ auto_categories（系统自动分类），
    通过 ProfileEngine 渗透到选题推荐 / 风格建议 / 排期优化等环节。
    """

    # 导入确认的偏好维度
    PREFERENCE_DIMENSIONS = [
        "色调", "构图", "文案节奏", "封面排版",
        "整体氛围", "内容结构", "视觉风格", "音乐节奏",
    ]

    def __init__(self, memory_manager=None, profile_engine=None):
        self._memory = memory_manager
        self._profile_engine = profile_engine
        # 内存后备存储（MemoryManager 不可用时）
        self._collections: Dict[str, List[CollectionItem]] = {}
        self._import_confirmations: Dict[str, List[Dict]] = {}

    # ------------------------------------------------------------------
    # 收藏基本操作
    # ------------------------------------------------------------------

    def add_collection(self, item: CollectionItem) -> None:
        """添加收藏 → 同步更新偏好向量"""
        # 写入长期记忆
        if self._memory:
            try:
                self._memory.save_long_term(
                    user_id=item.user_id,
                    memory_type="collection_preferences",
                    data={
                        "item_id": item.id,
                        "collection_type": item.collection_type.value,
                        "content": item.content,
                        "preference_tags": item.preference_tags,
                        "auto_categories": item.auto_categories,
                        "source": item.source,
                        "created_at": item.created_at.isoformat(),
                    },
                )
            except Exception as e:
                logger.warning("MemoryManager save failed, using local cache: %s", e)

        # 本地缓存后备
        self._collections.setdefault(item.user_id, []).append(item)

        # 更新 ProfileEngine 偏好
        if self._profile_engine:
            try:
                weights = self._extract_preference_weights(item)
                self._profile_engine.update_with_new_data(
                    user_id=item.user_id,
                    data_type="collection_preferences",
                    new_data=weights,
                    source="explicit",
                )
            except Exception as e:
                logger.warning("ProfileEngine update failed: %s", e)

    def get_collections(
        self,
        user_id: str,
        collection_type: Optional[str] = None,
        limit: int = 20,
    ) -> List[CollectionItem]:
        """获取用户收藏列表"""
        items = self._collections.get(user_id, [])

        # 如果 MemoryManager 可用，尝试从持久化层加载
        if self._memory and not items:
            try:
                raw = self._memory.get_long_term(
                    user_id, "collection_preferences", limit=limit
                )
                items = [self._dict_to_item(d) for d in raw]
            except Exception as e:
                logger.warning("Failed to load collection preferences for %s: %s", user_id, e)
                pass

        if collection_type:
            items = [i for i in items if i.collection_type.value == collection_type]
        return items[:limit]

    # ------------------------------------------------------------------
    # 导入确认（半输入半引导）
    # ------------------------------------------------------------------

    def confirm_import(
        self, user_id: str, import_data: Dict, selected_dimensions: List[str]
    ) -> CollectionItem:
        """导入交互确认

        系统自动分析导入内容 → 用户选择关注的维度 → 创建结构化收藏项
        """
        detected_features = self._analyze_import(import_data)

        item = CollectionItem(
            id=f"col_{import_data.get('id', datetime.now().strftime('%Y%m%d%H%M%S'))}",
            user_id=user_id,
            account_id=import_data.get("account_id", ""),
            collection_type=CollectionType.EXTERNAL_REF,
            content=import_data,
            preference_tags=selected_dimensions,
            auto_categories=self._categorize(selected_dimensions, detected_features),
            source="explicit",
        )

        self.add_collection(item)

        # 记录导入确认
        confirmation = {
            "user_id": user_id,
            "import_source": import_data.get("source", "manual"),
            "import_content": import_data,
            "detected_features": detected_features,
            "selected_dimensions": selected_dimensions,
            "auto_categories": item.auto_categories,
            "confirmed_at": datetime.now().isoformat(),
        }
        self._import_confirmations.setdefault(user_id, []).append(confirmation)

        return item

    def get_import_confirmations(
        self, user_id: str, limit: int = 10
    ) -> List[Dict]:
        """获取导入确认历史"""
        return self._import_confirmations.get(user_id, [])[-limit:]

    # ------------------------------------------------------------------
    # 渗透联动
    # ------------------------------------------------------------------

    def get_penetration_data(
        self, user_id: str, penetration_type: str
    ) -> Dict:
        """获取收藏 → 渗透数据

        按渗透类型过滤收藏偏好，返回最相关的参考项。
        """
        items = self.get_collections(user_id)

        # 按渗透类型匹配 auto_categories / preference_tags
        relevant = [
            i for i in items
            if (
                penetration_type in i.auto_categories
                or any(penetration_type in tag for tag in i.preference_tags)
            )
        ]

        if not relevant:
            return {}

        return {
            "source": "collection",
            "items": [
                {
                    "id": r.id,
                    "type": r.collection_type.value,
                    "tags": r.preference_tags,
                    "categories": r.auto_categories,
                }
                for r in relevant[:3]
            ],
            "confidence": min(0.5 + len(relevant) * 0.1, 0.95),
        }

    # ------------------------------------------------------------------
    # 内部方法
    # ------------------------------------------------------------------

    def _analyze_import(self, import_data: Dict) -> Dict:
        """分析导入内容特征（色调 / 构图 / 排版等）

        MVP: 简单关键词匹配
        V1.0: CV 模型检测
        """
        text = str(import_data.get("description", "")) + " " + str(
            import_data.get("tags", "")
        )
        text_lower = text.lower()
        features = {}

        # 色调检测
        color_keywords = {
            "暖色调": ["warm", "暖", "橙色", "黄色"],
            "冷色调": ["cold", "cool", "蓝色", "冷"],
            "暗调": ["dark", "暗", "黑色", "夜景"],
            "亮调": ["bright", "亮", "白色", "高调"],
            "高饱和": ["saturated", "饱和", "鲜艳"],
            "低饱和": ["desaturated", "灰", "素雅", "莫兰迪"],
        }
        for color, kws in color_keywords.items():
            if any(kw in text_lower for kw in kws):
                features["detected_color"] = color
                break

        # 构图检测
        comp_keywords = {
            "center": ["居中", "中心", "center"],
            "rule_of_thirds": ["三分法", "黄金分割"],
            "symmetry": ["对称", "对称构图"],
            "leading_lines": ["引导线", "纵深"],
        }
        for comp, kws in comp_keywords.items():
            if any(kw in text_lower for kw in kws):
                features["detected_composition"] = comp
                break

        # 排版检测
        typo_keywords = {
            "large_title": ["大字", "标题", "醒目"],
            "body_text": ["正文", "段落", "阅读"],
            "minimal_text": ["极简", "少字", "简洁"],
        }
        for typo, kws in typo_keywords.items():
            if any(kw in text_lower for kw in kws):
                features["detected_typography"] = typo
                break

        return features

    def _categorize(self, dimensions: List[str], features: Dict) -> List[str]:
        """根据偏好维度 + 检测特征自动分类"""
        dimension_to_category = {
            "色调": "color_reference",
            "构图": "composition_reference",
            "文案节奏": "copy_structure",
            "封面排版": "cover_layout",
            "整体氛围": "atmosphere",
            "内容结构": "content_structure",
            "视觉风格": "visual_style",
            "音乐节奏": "music_rhythm",
        }
        categories = []
        for dim in dimensions:
            if dim in dimension_to_category:
                categories.append(dimension_to_category[dim])

        # 检测特征也附带分类
        if features.get("detected_color"):
            categories.append("color_reference")
        if features.get("detected_composition"):
            categories.append("composition_reference")
        if features.get("detected_typography"):
            categories.append("cover_layout")

        return list(set(categories))  # 去重

    def _extract_preference_weights(self, item: CollectionItem) -> Dict:
        """从收藏项提取偏好权重"""
        weights = {}
        for tag in item.preference_tags:
            weights[tag] = weights.get(tag, 0) + 1.0
        for cat in item.auto_categories:
            weights[cat] = weights.get(cat, 0) + 0.5  # 自动分类权重较低
        return weights

    def _dict_to_item(self, d: Dict) -> CollectionItem:
        """内存字典 → CollectionItem 对象"""
        return CollectionItem(
            id=d.get("item_id", d.get("id", "")),
            user_id=d.get("user_id", ""),
            account_id=d.get("account_id", ""),
            collection_type=CollectionType(d.get("collection_type", "external_ref")),
            content=d.get("content", {}),
            preference_tags=d.get("preference_tags", []),
            auto_categories=d.get("auto_categories", []),
            source=d.get("source", "explicit"),
        )