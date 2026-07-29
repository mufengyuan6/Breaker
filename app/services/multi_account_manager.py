"""MultiAccountManager — 矩阵号管理服务

v6 新增：
- 多平台多账号管理（抖音/小红书/TikTok/YouTube）
- 账号切换、凭证管理、平台隔离
- 与 PublishingClient 协作实现多账号发布

核心能力：
- 增删查改账号
- 切换活跃账号
- 凭证安全存储/获取
- 按平台统计
"""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

logger = logging.getLogger(__name__)


@dataclass
class PlatformAccount:
    """平台账号数据结构"""
    id: str
    platform: str            # douyin / xiaohongshu / tiktok / youtube
    account_name: str
    credentials: dict
    is_active: bool = False
    created_at: str = ""
    last_used: Optional[str] = None
    metadata: dict = field(default_factory=dict)


class MultiAccountManager:
    """矩阵号管理器"""

    SUPPORTED_PLATFORMS = {"douyin", "xiaohongshu", "tiktok", "youtube"}

    def __init__(self):
        self._accounts: dict[str, PlatformAccount] = {}  # id → account

    def add_account(self, platform: str, account_name: str,
                    credentials: dict, activate: bool = False) -> PlatformAccount:
        """添加平台账号

        Args:
            platform: 平台名称
            account_name: 账号昵称
            credentials: 认证凭证 dict
            activate: 是否立即激活为当前账号

        Returns:
            新建的 PlatformAccount
        """
        account_id = str(uuid.uuid4())
        now = datetime.now().isoformat()

        account = PlatformAccount(
            id=account_id,
            platform=platform,
            account_name=account_name,
            credentials=credentials,
            is_active=activate,
            created_at=now,
            metadata={},
        )

        self._accounts[account_id] = account

        # 如果激活，先取消同平台其他账号的活跃状态
        if activate:
            self._deactivate_platform(platform)
            account.is_active = True

        logger.info("Account added: %s/%s (id=%s)", platform, account_name, account_id)
        return account

    def remove_account(self, account_id: str) -> bool:
        """删除账号"""
        if account_id not in self._accounts:
            return False

        acc = self._accounts[account_id]
        logger.info("Account removed: %s/%s (id=%s)", acc.platform, acc.account_name, account_id)
        del self._accounts[account_id]
        return True

    def get_account(self, account_id: str) -> Optional[PlatformAccount]:
        """获取指定账号"""
        return self._accounts.get(account_id)

    def get_active_account(self, platform: str) -> Optional[PlatformAccount]:
        """获取指定平台的当前活跃账号"""
        for acc in self._accounts.values():
            if acc.platform == platform and acc.is_active:
                return acc
        return None

    def switch_active(self, platform: str, account_id: str) -> bool:
        """切换指定平台的活跃账号"""
        if account_id not in self._accounts:
            return False

        target = self._accounts[account_id]
        if target.platform != platform:
            return False

        # 取消同平台所有账号的活跃状态
        self._deactivate_platform(platform)

        # 激活目标账号
        target.is_active = True
        target.last_used = datetime.now().isoformat()
        logger.info("Switched active account: %s → %s", platform, target.account_name)
        return True

    def list_accounts(self, platform: str) -> list[PlatformAccount]:
        """列出指定平台的所有账号"""
        return [acc for acc in self._accounts.values() if acc.platform == platform]

    def get_credentials(self, platform: str) -> Optional[dict]:
        """获取指定平台活跃账号的凭证"""
        active = self.get_active_account(platform)
        if active is None:
            return None
        return dict(active.credentials)  # 返回副本，防止外部修改

    def update_credentials(self, account_id: str, credentials: dict) -> bool:
        """更新账号凭证"""
        if account_id not in self._accounts:
            return False
        self._accounts[account_id].credentials = dict(credentials)
        logger.info("Credentials updated for account %s", account_id)
        return True

    def get_stats(self) -> dict:
        """获取账号统计信息"""
        platforms = set()
        active_count = 0
        for acc in self._accounts.values():
            platforms.add(acc.platform)
            if acc.is_active:
                active_count += 1

        return {
            "total_accounts": len(self._accounts),
            "platforms": len(platforms),
            "active_accounts": active_count,
            "platform_details": {
                p: {
                    "total": len(self.list_accounts(p)),
                    "active": self.get_active_account(p) is not None,
                }
                for p in self.SUPPORTED_PLATFORMS
            },
        }

    def _deactivate_platform(self, platform: str) -> None:
        """取消指定平台所有账号的活跃状态"""
        for acc in self._accounts.values():
            if acc.platform == platform:
                acc.is_active = False
