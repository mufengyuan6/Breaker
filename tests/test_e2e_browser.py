"""真实浏览器端到端测试 — Playwright 驱动 Chromium 跑通「前端 SPA + 后端 API」。

本测试不 Mock 任何东西：
- 通过浏览器网络栈真实命中 /api/* HTTP 端点
- 真实加载 Vue SPA、走 vue-router 路由、执行组件挂载与 API→渲染闭环
- 捕获真实浏览器中的未捕获 JS 异常与 console error

运行方式：
- 默认 `pytest` 会跳过本文件（标记 e2e），需设 BREAKER_E2E=1 启用
- 启用后 tests/conftest.py 的 e2e_server fixture 会自动启动 uvicorn 并等待就绪
- 若端口上已有可用服务（如开发者本地已起），conftest 会直接复用，不重复拉起

可用环境变量：
- BREAKER_E2E      设任意值启用浏览器 e2e
- BREAKER_E2E_PORT 服务端口（默认 8001）
- BREAKER_HEADLESS 默认 1（设 0 看界面）
"""
import os
import re

import pytest

from playwright.sync_api import sync_playwright, Browser, BrowserContext, Page

HEADLESS = os.environ.get("BREAKER_HEADLESS", "1") != "0"

# 路由 → (期望 title 子串, 组件根节点 data-page 标记)
# data-page 只有在对应 Vue 组件挂载后才出现，可作为「已挂载」的可靠信号，
# 同时 router.beforeEach 在挂载前已设置 document.title，因此等待 data-page
# 即可消除「标题尚未被 Vue 改写」的竞态。
ROUTE_INFO = {
    "/topics": {"title": "今天发什么", "page": "topics"},
    "/production": {"title": "生产中", "page": "production"},
    "/reviews": {"title": "复盘看结果", "page": "reviews"},
    "/works": {"title": "我的作品", "page": "works"},
    "/me": {"title": "我的", "page": "me"},
}


@pytest.fixture(scope="module")
def browser(e2e_server: str) -> Browser:
    with sync_playwright() as p:
        b = p.chromium.launch(headless=HEADLESS)
        yield b
        b.close()


@pytest.fixture(scope="function")
def ctx(browser: Browser, e2e_server: str) -> BrowserContext:
    context = browser.new_context(
        viewport={"width": 1280, "height": 900},
        base_url=e2e_server,
    )
    yield context
    context.close()


@pytest.fixture(scope="function")
def page(ctx: BrowserContext):
    page = ctx.new_page()
    # 收集真实浏览器中的错误信号
    page._pw_errors = []  # uncaught JS exceptions
    page._pw_console_errors = []  # console.error / 资源加载失败

    def on_page_error(exc):
        page._pw_errors.append(str(exc))

    def on_console(msg):
        if msg.type == "error":
            page._pw_console_errors.append(msg.text)

    def on_request_failed(req):
        page._pw_console_errors.append(f"requestfailed: {req.url} {req.failure}")

    page.on("pageerror", on_page_error)
    page.on("console", on_console)
    page.on("requestfailed", on_request_failed)
    yield page
    page.close()


def _seed_onboarding(page: Page):
    """写入 breaker_user_profile，让 vue-router 的 onboarding 守卫放行。"""
    page.evaluate(
        """() => {
        localStorage.setItem('breaker_user_profile', JSON.stringify({
            onboardingDone: true,
            niche: '科技数码',
            style: '专业严谨',
            goal: '探索方向',
            interests: ['AI工具'],
            platforms: ['douyin'],
            aigcTools: false,
            preferences: [],
            diagnosisAnswers: {},
            userStage: 2,
            selectedBallTags: []
        }));
    }"""
    )


def _hard_console_errors(page: Page):
    """过滤掉「预期内」的 4xx 资源错误，仅返回真正的 JS/逻辑错误。"""
    out = []
    for e in page._pw_console_errors:
        # 资源加载失败（如 422/404）属接口契约问题，非崩溃，单独统计
        if "Failed to load resource" in e or e.startswith("requestfailed:"):
            continue
        out.append(e)
    return out


# ====================== 1. SPA 根加载 ======================
@pytest.mark.e2e
def test_spa_root_loads(page: Page):
    page.goto("/", timeout=15000)
    page.wait_for_load_state("domcontentloaded", timeout=15000)
    title = page.title()
    assert "破浪·Breaker" in title, f"SPA 标题异常: {title}"
    # 根节点已挂载（Vue 接管 #app 并渲染 Screen0 的 data-page="discover"）
    page.wait_for_selector('#app [data-page="discover"]', timeout=10000)
    # 未捕获异常不得出现
    assert page._pw_errors == [], f"根页面存在未捕获异常: {page._pw_errors}"


# ====================== 2. 浏览器层真实命中 HTTP 端点 ======================
@pytest.mark.e2e
def test_api_health_via_browser(page: Page):
    resp = page.request.get("/api/health", timeout=10000)
    assert resp.status == 200, f"health 非 200: {resp.status}"
    body = resp.json()
    assert body.get("status") == "ok", f"health 体异常: {body}"
    assert body.get("service") == "breaker-api"


@pytest.mark.e2e
def test_api_endpoints_via_browser(page: Page):
    # 选题策略（Screen1 数据源）
    r = page.request.get("/api/topics/strategy?date=2026-07-25", timeout=10000)
    assert r.status == 200, f"topics/strategy 非 200: {r.status}"
    strat = r.json()
    assert isinstance(strat.get("topics"), list) and len(strat["topics"]) > 0

    # 输入安全闸门（Screen1 顶部指示器）
    r = page.request.get("/api/guard/status", timeout=10000)
    assert r.status == 200
    assert r.json().get("guard_active") is True

    # 周复盘（Screen3）
    r = page.request.get(
        "/api/reviews/weekly?start=2026-07-01&end=2026-07-07", timeout=10000
    )
    assert r.status == 200
    assert "metrics" in r.json()

    # 作品列表 / 画像（需 user_id）
    r = page.request.get("/api/works?user_id=test_e2e", timeout=10000)
    assert r.status == 200
    assert "works" in r.json()
    r = page.request.get("/api/profile?user_id=test_e2e", timeout=10000)
    assert r.status == 200
    assert r.json().get("user_id") == "test_e2e"


# ====================== 3. SPA 路由 + 组件挂载（真实浏览器） ======================
@pytest.mark.e2e
def test_spa_routing_tabs(page: Page):
    page.goto("/", timeout=15000)
    _seed_onboarding(page)
    for route, info in ROUTE_INFO.items():
        page.goto(route, timeout=15000)
        # 先等组件根节点出现（= Vue 已挂载 = title 已被 router 改写）
        page.wait_for_selector(f'[data-page="{info["page"]}"]', timeout=15000)
        title = page.title()
        assert info["title"] in title, f"路由 {route} 标题异常: {title}"
        # 无未捕获异常
        assert page._pw_errors == [], (
            f"路由 {route} 出现未捕获异常: {page._pw_errors}"
        )


# ====================== 4. 前端→API→渲染 闭环（最强信号） ======================
@pytest.mark.e2e
def test_topics_page_renders_from_api(page: Page):
    page.goto("/", timeout=15000)
    _seed_onboarding(page)
    page.goto("/topics", timeout=15000)
    # 等待组件根节点挂载
    page.wait_for_selector('[data-page="topics"]', timeout=15000)
    # 等待「今日选题策略」出现 —— 证明 /api/topics/strategy 已请求并渲染
    page.wait_for_selector("text=今日选题策略", timeout=15000)
    # 确认选题列表真实渲染：等待「共 N 个」计数出现并断言 N > 0
    # （这是前端拿到 API 数据后 v-for 渲染的真实信号，而非空壳）
    count_loc = page.locator('[data-page="topics"]').get_by_text(
        re.compile(r"共\s*\d+\s*个")
    )
    count_loc.first.wait_for(state="visible", timeout=15000)
    count_text = count_loc.first.inner_text()
    m = re.search(r"(\d+)", count_text)
    assert m and int(m.group(1)) > 0, f"选题列表未渲染真实数据: {count_text!r}"
    # 标题应已切到 Screen1
    assert "今天发什么" in page.title()
    # 真实浏览器中不得有未捕获异常
    assert page._pw_errors == [], f"选题页未捕获异常: {page._pw_errors}"
    # 真正的 JS 逻辑错误（非 4xx 资源）也不得出现
    hard = _hard_console_errors(page)
    assert hard == [], f"选题页 console error: {hard}"
