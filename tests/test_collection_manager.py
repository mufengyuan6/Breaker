"""CollectionManager 测试"""

import pytest
from app.services.collection_manager import (
    CollectionManager,
    CollectionItem,
    CollectionType,
)


class MockMemoryManager:
    def __init__(self):
        self.data = {}

    def save_long_term(self, user_id, memory_type, data):
        key = f"{user_id}:{memory_type}"
        self.data.setdefault(key, []).append(data)

    def get_long_term(self, user_id, memory_type, limit=20):
        key = f"{user_id}:{memory_type}"
        return self.data.get(key, [])[-limit:]


class MockProfileEngine:
    def __init__(self):
        self.updates = []

    def update_with_new_data(self, user_id, data_type, new_data, source):
        self.updates.append({
            "user_id": user_id,
            "data_type": data_type,
            "new_data": new_data,
            "source": source,
        })


class TestCollectionItem:
    def test_default_values(self):
        item = CollectionItem(id="c1", user_id="u1")
        assert item.id == "c1"
        assert item.collection_type == CollectionType.EXTERNAL_REF
        assert item.preference_tags == []
        assert item.auto_categories == []

    def test_explicit_fields(self):
        item = CollectionItem(
            id="c2", user_id="u1", account_id="a1",
            collection_type=CollectionType.TOPIC,
            preference_tags=["科技", "AI"],
            auto_categories=["topic_reference"],
            source="explicit",
        )
        assert item.account_id == "a1"
        assert item.collection_type == CollectionType.TOPIC
        assert "科技" in item.preference_tags


class TestCollectionManagerBasics:
    def test_add_collection(self):
        cm = CollectionManager()
        item = CollectionItem(id="c1", user_id="u1",
                            preference_tags=["暖色调", "居中构图"])
        cm.add_collection(item)
        items = cm.get_collections("u1")
        assert len(items) == 1
        assert items[0].id == "c1"

    def test_get_collections_by_type(self):
        cm = CollectionManager()
        cm.add_collection(CollectionItem(
            id="c1", user_id="u1", collection_type=CollectionType.TOPIC))
        cm.add_collection(CollectionItem(
            id="c2", user_id="u1", collection_type=CollectionType.TEMPLATE_PARAMS))
        items = cm.get_collections("u1", collection_type="topic")
        assert len(items) == 1
        assert items[0].id == "c1"

    def test_get_collections_limit(self):
        cm = CollectionManager()
        for i in range(25):
            cm.add_collection(CollectionItem(id=f"c{i}", user_id="u1"))
        assert len(cm.get_collections("u1", limit=5)) == 5

    def test_get_collections_empty_user(self):
        cm = CollectionManager()
        assert cm.get_collections("nonexistent") == []


class TestCollectionManagerWithMemory:
    def test_add_collection_saves_to_memory(self):
        mm = MockMemoryManager()
        cm = CollectionManager(memory_manager=mm)
        item = CollectionItem(id="c1", user_id="u1",
            preference_tags=["科技"], auto_categories=["topic_reference"])
        cm.add_collection(item)
        key = "u1:collection_preferences"
        assert key in mm.data
        assert len(mm.data[key]) == 1

    def test_get_collections_from_memory(self):
        mm = MockMemoryManager()
        mm.save_long_term("u1", "collection_preferences", {
            "item_id": "c1", "user_id": "u1",
            "collection_type": "topic",
            "preference_tags": ["AI"],
            "auto_categories": [],
            "content": {},
            "source": "explicit",
        })
        cm = CollectionManager(memory_manager=mm)
        items = cm.get_collections("u1")
        assert len(items) == 1
        assert items[0].id == "c1"

    def test_add_collection_updates_profile(self):
        pe = MockProfileEngine()
        cm = CollectionManager(profile_engine=pe)
        item = CollectionItem(id="c1", user_id="u1",
            preference_tags=["科技", "冷色调"],
            auto_categories=["topic_reference"],
        )
        cm.add_collection(item)
        assert len(pe.updates) == 1
        assert pe.updates[0]["user_id"] == "u1"
        assert pe.updates[0]["source"] == "explicit"


class TestImportConfirmation:
    def test_confirm_import_basic(self):
        cm = CollectionManager()
        item = cm.confirm_import(
            user_id="u1",
            import_data={
                "id": "ext_ref_001",
                "source": "小红书",
                "description": "暖色调居中构图大字标题",
                "url": "https://example.com/ref1",
            },
            selected_dimensions=["色调", "构图", "封面排版"],
        )
        assert item.id.startswith("col_ext_ref_001")
        assert item.collection_type == CollectionType.EXTERNAL_REF
        assert "色调" in item.preference_tags
        assert "color_reference" in item.auto_categories
        assert "composition_reference" in item.auto_categories

    def test_confirm_import_without_id(self):
        cm = CollectionManager()
        item = cm.confirm_import(
            user_id="u1",
            import_data={"source": "浏览器导入"},
            selected_dimensions=["视觉风格"],
        )
        assert item.id.startswith("col_")
        assert item.collection_type == CollectionType.EXTERNAL_REF

    def test_import_confirmation_stored(self):
        cm = CollectionManager()
        cm.confirm_import(
            user_id="u1",
            import_data={"source": "TikTok", "description": "冷色调暗调"},
            selected_dimensions=["色调"],
        )
        confirmations = cm.get_import_confirmations("u1")
        assert len(confirmations) == 1
        assert confirmations[0]["selected_dimensions"] == ["色调"]

    def test_analyze_import_detects_color(self):
        cm = CollectionManager()
        item = cm.confirm_import(
            user_id="u1",
            import_data={"description": "漂亮的暖色调作品"},
            selected_dimensions=["色调"],
        )
        assert "color_reference" in item.auto_categories

    def test_analyze_import_detects_composition(self):
        cm = CollectionManager()
        item = cm.confirm_import(
            user_id="u1",
            import_data={"tags": ["三分法构图", "极简排版"]},
            selected_dimensions=["构图"],
        )
        assert "composition_reference" in item.auto_categories
        assert "cover_layout" in item.auto_categories


class TestPenetrationData:
    def test_get_penetration_no_match(self):
        cm = CollectionManager()
        cm.add_collection(CollectionItem(
            id="c1", user_id="u1",
            auto_categories=["color_reference"],
        ))
        result = cm.get_penetration_data("u1", "unknown_type")
        assert result == {}

    def test_get_penetration_matched(self):
        cm = CollectionManager()
        cm.add_collection(CollectionItem(
            id="c1", user_id="u1",
            preference_tags=["暖色调", "AI教程"],
            auto_categories=["color_reference"],
        ))
        result = cm.get_penetration_data("u1", "color_reference")
        assert result["source"] == "collection"
        assert len(result["items"]) == 1
        assert result["confidence"] > 0.5

    def test_get_penetration_by_tag(self):
        cm = CollectionManager()
        cm.add_collection(CollectionItem(
            id="c1", user_id="u1",
            preference_tags=["production_style", "冷色调"],
            auto_categories=["style_reference"],
        ))
        # penetration_type "production_style" matches preference_tag "production_style"
        result = cm.get_penetration_data("u1", "production_style")
        assert len(result["items"]) == 1
        assert result["source"] == "collection"

    def test_get_penetration_confidence_scale(self):
        cm = CollectionManager()
        for i in range(5):
            cm.add_collection(CollectionItem(
                id=f"c{i}", user_id="u1",
                auto_categories=["color_reference"],
            ))
        result = cm.get_penetration_data("u1", "color_reference")
        assert result["confidence"] <= 0.95
        assert result["confidence"] > 0.8


class TestPreferenceDimensions:
    def test_all_dimensions_present(self):
        cm = CollectionManager()
        dims = cm.PREFERENCE_DIMENSIONS
        assert "色调" in dims
        assert "构图" in dims
        assert "文案节奏" in dims
        assert "封面排版" in dims
        assert len(dims) == 8

    def test_categorize_all_dimensions(self):
        cm = CollectionManager()
        cats = cm._categorize(["色调", "构图", "视觉风格"], {})
        assert "color_reference" in cats
        assert "composition_reference" in cats
        assert "visual_style" in cats

    def test_extract_weights(self):
        cm = CollectionManager()
        item = CollectionItem(
            id="c1", user_id="u1",
            preference_tags=["科技", "科技", "AI"],
            auto_categories=["topic_reference", "color_reference"],
        )
        weights = cm._extract_preference_weights(item)
        assert weights["科技"] == 2.0
        assert weights["AI"] == 1.0
        assert weights["topic_reference"] == 0.5
        assert weights["color_reference"] == 0.5