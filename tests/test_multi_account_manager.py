"""Tests for MultiAccountManager — 矩阵号管理

测试策略：
- 零外部依赖
- 覆盖：账号增删查、切换、凭证管理、平台隔离
"""
from __future__ import annotations

import pytest

from app.services.multi_account_manager import MultiAccountManager, PlatformAccount


@pytest.fixture
def manager():
    return MultiAccountManager()


def test_empty_manager(manager):
    """空管理器 → 账号列表为空"""
    assert manager.list_accounts("douyin") == []
    assert manager.get_active_account("douyin") is None


def test_add_account(manager):
    """添加账号"""
    acc = manager.add_account(
        platform="douyin",
        account_name="测试号1",
        credentials={"access_token": "token1"},
    )
    assert acc.id is not None
    assert acc.platform == "douyin"
    assert acc.account_name == "测试号1"
    assert acc.is_active is False  # 默认非活跃


def test_add_and_activate(manager):
    """添加并激活账号"""
    acc = manager.add_account(
        platform="xiaohongshu",
        account_name="种草号",
        credentials={"cookie": "abc123"},
        activate=True,
    )
    assert acc.is_active is True
    active = manager.get_active_account("xiaohongshu")
    assert active is not None
    assert active.id == acc.id


def test_switch_account(manager):
    """切换活跃账号"""
    acc1 = manager.add_account("douyin", "号1", {"t": "1"})
    acc2 = manager.add_account("douyin", "号2", {"t": "2"})

    # 激活 acc2
    result = manager.switch_active("douyin", acc2.id)
    assert result is True
    active = manager.get_active_account("douyin")
    assert active.id == acc2.id

    # acc1 应非活跃
    acc1_info = manager.get_account(acc1.id)
    assert acc1_info.is_active is False


def test_remove_account(manager):
    """删除账号"""
    acc = manager.add_account("douyin", "测试号", {"t": "1"})
    result = manager.remove_account(acc.id)
    assert result is True
    assert manager.get_account(acc.id) is None


def test_platform_isolation(manager):
    """不同平台账号隔离"""
    manager.add_account("douyin", "抖音号", {"t": "1"}, activate=True)
    manager.add_account("xiaohongshu", "小红书号", {"t": "2"}, activate=True)

    douyin_active = manager.get_active_account("douyin")
    xhs_active = manager.get_active_account("xiaohongshu")

    assert douyin_active.account_name == "抖音号"
    assert xhs_active.account_name == "小红书号"


def test_multi_account_same_platform(manager):
    """同平台多账号管理"""
    for i in range(3):
        manager.add_account("douyin", f"号{i}", {"t": str(i)})

    accounts = manager.list_accounts("douyin")
    assert len(accounts) == 3


def test_get_credentials(manager):
    """获取账号凭证"""
    acc = manager.add_account(
        "douyin", "测试号",
        {"access_token": "secret", "refresh_token": "refresh"},
        activate=True,
    )
    creds = manager.get_credentials("douyin")
    assert creds is not None
    assert creds["access_token"] == "secret"

    # 未激活 → None
    manager.add_account("douyin", "未激活号", {"t": "none"})
    assert manager.get_credentials("nonexistent") is None


def test_update_credentials(manager):
    """更新凭证"""
    acc = manager.add_account("douyin", "号", {"t": "old"}, activate=True)
    result = manager.update_credentials(acc.id, {"t": "new", "r": "refresh"})
    assert result is True

    creds = manager.get_credentials("douyin")
    assert creds["t"] == "new"
    assert creds["r"] == "refresh"


def test_account_stats(manager):
    """账号统计"""
    manager.add_account("douyin", "号1", {"t": "1"}, activate=True)
    manager.add_account("douyin", "号2", {"t": "2"})
    manager.add_account("xiaohongshu", "号3", {"t": "3"}, activate=True)

    stats = manager.get_stats()
    assert stats["total_accounts"] == 3
    assert stats["platforms"] == 2
    assert stats["active_accounts"] == 2


def test_remove_nonexistent(manager):
    """删除不存在的账号 → False"""
    result = manager.remove_account("nonexistent_id")
    assert result is False


def test_switch_to_nonexistent(manager):
    """切换到不存在的账号 → False"""
    result = manager.switch_active("douyin", "bad_id")
    assert result is False
