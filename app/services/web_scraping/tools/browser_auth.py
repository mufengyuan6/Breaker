#!/usr/bin/env python3
"""
BrowserAuth — 浏览器登录态持久化

为 BrowserUse 层提供持久化登录态支持：
1. setup_login() — 打开可见浏览器，用户手动登录一次 → 保存 cookie/storage 状态
2. load_state() — 加载已保存的登录态，注入到 headless 浏览器
3. 使用 user_data_dir 持久化 Chrome profile（跨会话保留 cookie/扩展/登录态）

用法：
    python browser_auth.py setup x          # 打开浏览器登录 X.com
    python browser_auth.py setup reddit     # 打开浏览器登录 Reddit
    python browser_auth.py setup github     # 打开浏览器登录 GitHub

之后：
    from tools.browser_auth import load_state, open_authenticated_browser
    context, page = open_authenticated_browser('x', headless=True)
    page.goto('https://x.com/home')
    # 已保持登录态！

存储位置：~/.workbuddy/browser-profiles/{platform}/
"""

from typing import Dict, Any, Optional, Tuple
import logging
import os
import json
import time

logger = logging.getLogger(__name__)

# 登录态存储目录
PROFILES_DIR = os.path.expanduser('~/.workbuddy/browser-profiles')

# 平台预设
PLATFORM_PRESETS = {
    'x': {
        'name': 'X / Twitter',
        'login_url': 'https://x.com/login',
        'home_url': 'https://x.com/home',
    },
    'reddit': {
        'name': 'Reddit',
        'login_url': 'https://www.reddit.com/login',
        'home_url': 'https://www.reddit.com',
    },
    'github': {
        'name': 'GitHub',
        'login_url': 'https://github.com/login',
        'home_url': 'https://github.com',
    },
    'huggingface': {
        'name': 'Hugging Face',
        'login_url': 'https://huggingface.co/login',
        'home_url': 'https://huggingface.co',
    },
    'zhihu': {
        'name': '知乎',
        'login_url': 'https://www.zhihu.com/signin',
        'home_url': 'https://www.zhihu.com',
    },
    'weibo': {
        'name': '微博',
        'login_url': 'https://weibo.com/login.php',
        'home_url': 'https://weibo.com',
    },
}


def get_profile_dir(platform: str) -> str:
    """获取平台对应的 profile 目录"""
    profile_dir = os.path.join(PROFILES_DIR, platform)
    os.makedirs(profile_dir, exist_ok=True)
    return profile_dir


def setup_login(platform: str, proxy: Optional[str] = 'http://127.0.0.1:7890') -> bool:
    """
    打开可见浏览器，让用户手动登录。

    Args:
        platform: 平台标识（x/reddit/github/huggingface 等）
        proxy: 代理 URL（默认走平行网 7890）

    Returns:
        是否成功保存登录态
    """
    preset = PLATFORM_PRESETS.get(platform, {
        'name': platform,
        'login_url': f'https://{platform}.com/login' if '.' not in platform else f'https://{platform}/login',
        'home_url': f'https://{platform}.com',
    })

    profile_dir = get_profile_dir(platform)

    print(f"\n{'='*50}")
    print(f"  🔐 设置登录态: {preset['name']}")
    print(f"{'='*50}")
    print(f"\n  1. 即将打开浏览器 → {preset['login_url']}")
    print(f"  2. 请在浏览器中登录你的账号")
    print(f"  3. 登录成功后回到终端按 Enter 保存登录态")
    print(f"  4. 之后 headless 模式将复用此登录态")
    print(f"  5. 登录态保存在: {profile_dir}")
    print(f"\n  ⚠️ 确保梯子已开（系统代理关闭、VPN 连接保持）")
    input("\n  按 Enter 打开浏览器...")

    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            launch_options = {
                'headless': False,  # 必须可见，让用户登录
                'viewport': {'width': 1280, 'height': 900},
            }

            if proxy:
                launch_options['proxy'] = {'server': proxy}

            # 持久化 Chrome profile
            context = p.chromium.launch_persistent_context(
                user_data_dir=profile_dir,
                **launch_options
            )

            page = context.new_page()
            page.goto(preset['login_url'], wait_until='domcontentloaded')

            print(f"\n  ✅ 浏览器已打开: {preset['login_url']}")
            print(f"  🔑 请在浏览器中完成登录...")
            print(f"  💡 小技巧: 登录后浏览几个页面确保 cookie 生效")
            input("\n  登录完成后按 Enter 保存并关闭浏览器...")

            # 额外保存 storage state（cookie/localStorage/sessionStorage）
            storage_path = os.path.join(profile_dir, 'storage_state.json')
            context.storage_state(path=storage_path)

            # 验证：尝试访问主页，看是否保持登录
            page.goto(preset['home_url'])
            time.sleep(2)
            title = page.title()

            context.close()

            print(f"\n  ✅ 登录态已保存!")
            print(f"     Profile: {profile_dir}")
            print(f"     Storage: {storage_path}")
            print(f"     主页标题: {title}")

            return True

    except Exception as e:
        print(f"\n  ❌ 设置失败: {e}")
        logger.error(f"登录态设置失败: {e}", exc_info=True)
        return False


def load_state(platform: str) -> Optional[Dict[str, Any]]:
    """加载已保存的 storage state"""
    storage_path = os.path.join(get_profile_dir(platform), 'storage_state.json')
    if os.path.exists(storage_path):
        with open(storage_path, 'r', encoding='utf-8') as f:
            return json.load(f)
    return None


def open_authenticated_browser(
    platform: str,
    headless: bool = True,
    proxy: Optional[str] = 'http://127.0.0.1:7890',
    viewport: dict = {'width': 1280, 'height': 900}
) -> Tuple[Any, Any]:
    """
    打开已认证的浏览器（保持登录态）。

    Args:
        platform: 平台标识
        headless: 是否无头模式
        proxy: 代理 URL
        viewport: 视口尺寸

    Returns:
        (browser_context, page) 或 (None, None) 如果 profile 不存在
    """
    profile_dir = get_profile_dir(platform)

    if not os.path.exists(profile_dir):
        logger.warning(f"⚠️ 平台 {platform} 没有登录态。请先运行 browser_auth.py setup {platform}")
        return None, None

    try:
        from playwright.sync_api import sync_playwright

        pw = sync_playwright().start()

        launch_options = {
            'headless': headless,
            'viewport': viewport,
        }

        if proxy:
            launch_options['proxy'] = {'server': proxy}

        # 加载 storage state（如果存在）
        storage_path = os.path.join(profile_dir, 'storage_state.json')
        if os.path.exists(storage_path):
            launch_options['storage_state'] = storage_path

        context = pw.chromium.launch_persistent_context(
            user_data_dir=profile_dir,
            **launch_options
        )

        page = context.new_page()
        logger.info(f"🔐 已打开认证浏览器: {platform} (headless={headless})")

        return context, page

    except Exception as e:
        logger.error(f"无法打开认证浏览器: {e}", exc_info=True)
        return None, None


if __name__ == '__main__':
    import sys

    if len(sys.argv) < 2:
        print("用法:")
        print("  python browser_auth.py setup <platform>  # 设置登录态")
        print("  python browser_auth.py list              # 列出已保存的平台")
        print(f"\n支持平台: {', '.join(PLATFORM_PRESETS.keys())}")
        sys.exit(0)

    cmd = sys.argv[1]

    if cmd == 'list':
        print("\n已保存的登录态:")
        if not os.path.exists(PROFILES_DIR):
            print(f"  (无 — {PROFILES_DIR} 不存在)")
        else:
            for d in os.listdir(PROFILES_DIR):
                storage_path = os.path.join(PROFILES_DIR, d, 'storage_state.json')
                status = '✅ 有 storage' if os.path.exists(storage_path) else '⚠️ 仅有 profile'
                print(f"  {d}: {status} ({os.path.join(PROFILES_DIR, d)})")

    elif cmd == 'setup':
        if len(sys.argv) < 3:
            print("❌ 需要指定平台，如: python browser_auth.py setup x")
            sys.exit(1)
        platform = sys.argv[2].lower()
        setup_login(platform)

    else:
        print(f"❌ 未知命令: {cmd}")