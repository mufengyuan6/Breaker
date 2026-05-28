"""tests/conftest.py — 测试会话共享 fixture。

浏览器端到端（标记 e2e）的自动编排：
- 仅当环境变量 BREAKER_E2E 被设置时才运行 e2e（本地默认 `pytest` 会自动 skip，
  避免无服务 / 无浏览器时误报失败）。
- 启用时自动启动 uvicorn（app.api.main:app）于 8001，等待 /api/health 就绪后提供给
  用例；若端口上已有可用服务（如开发者本地已启动）则直接复用，不重复拉起。
- 依赖 frontend/dist 存在（SPA fallback）；缺失则 skip SPA 相关断言，不致误报。
"""
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

import pytest

E2E_ENABLED = bool(os.environ.get("BREAKER_E2E"))
E2E_PORT = int(os.environ.get("BREAKER_E2E_PORT", "8001"))
E2E_BASE = f"http://127.0.0.1:{E2E_PORT}"


def pytest_collection_modifyitems(config, items):
    """未启用 BREAKER_E2E 时，跳过所有带 e2e 标记的用例。"""
    if E2E_ENABLED:
        return
    skip = pytest.mark.skip(
        reason="浏览器 e2e 已跳过：设置 BREAKER_E2E=1 可启用（会自动启动 uvicorn）"
    )
    for item in items:
        if "e2e" in item.keywords:
            item.add_marker(skip)


@pytest.fixture(scope="session")
def e2e_server():
    """为浏览器 e2e 自动拉起（或复用）真实后端服务。"""
    if not E2E_ENABLED:
        pytest.skip("浏览器 e2e 未启用（BREAKER_E2E 未设置）")

    # 1) playwright 可用？
    try:
        import playwright  # noqa: F401
    except ImportError:
        pytest.skip("未安装 playwright，跳过浏览器 e2e（pip install playwright）")

    # 2) 前端 SPA 产物存在？（否则 SPA 路由断言会误报）
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    dist = os.path.join(root, "frontend", "dist")
    if not os.path.isdir(dist):
        pytest.skip(f"frontend/dist 不存在（{dist}），跳过 SPA e2e；先 npm run build")

    # 3) 端口上已有可用服务则直接复用
    try:
        with urllib.request.urlopen(f"{E2E_BASE}/api/health", timeout=2) as r:
            if r.status == 200:
                yield E2E_BASE
                return
    except (urllib.error.URLError, OSError, ConnectionError):
        pass

    # 4) 否则启动 uvicorn
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.api.main:app",
         "--host", "127.0.0.1", "--port", str(E2E_PORT)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    deadline = time.time() + 30
    ready = False
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"{E2E_BASE}/api/health", timeout=2) as r:
                if r.status == 200:
                    ready = True
                    break
        except (urllib.error.URLError, OSError, ConnectionError):
            time.sleep(0.5)
    if not ready:
        proc.terminate()
        pytest.fail("e2e 后端启动失败：/api/health 在 30s 内未就绪")

    try:
        yield E2E_BASE
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except Exception:
            proc.kill()
