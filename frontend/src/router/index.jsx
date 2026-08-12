import { createBrowserRouter, Navigate, useLocation, Outlet } from 'react-router-dom'
import { lazy, Suspense, useEffect } from 'react'
import { useUserProfileStore } from '@/stores/userProfile'

const Landing = lazy(() => import('@/views/Landing.jsx'))
const Onboarding = lazy(() => import('@/views/Onboarding.jsx'))
const Screen1 = lazy(() => import('@/views/Screen1.jsx'))
const Favorites = lazy(() => import('@/views/Favorites.jsx'))
const Screen2 = lazy(() => import('@/views/Screen2.jsx'))
const Screen3 = lazy(() => import('@/views/Screen3.jsx'))
const Screen4 = lazy(() => import('@/views/Screen4.jsx'))
const Screen5 = lazy(() => import('@/views/Screen5.jsx'))
const BackgroundRotator = lazy(() => import('@/components/BackgroundRotator.jsx'))
const ToastContainer = lazy(() => import('@/components/ToastContainer.jsx'))
const TopNav = lazy(() => import('@/components/TopNav.jsx'))

const ROUTE_TITLES = {
  '/': '破浪·Breaker — AI 短视频创作',
  '/onboarding': '认识你',
  '/topics': '今天发什么',
  '/favorites': '收藏夹',
  '/production': '生产中',
  '/reviews': '复盘看结果',
  '/works': '我的作品',
  '/me': '我的',
}

/** 未完成 onboarding → 跳 /onboarding（包裹需登录页面） */
function RequireOnboarding({ children }) {
  const onboardingDone = useUserProfileStore((s) => s.onboardingDone)
  if (!onboardingDone) return <Navigate to="/onboarding" replace />
  return children
}

/** 已完成 onboarding → 跳 /topics（包裹 onboarding 页） */
function RedirectIfDone({ children }) {
  const onboardingDone = useUserProfileStore((s) => s.onboardingDone)
  if (onboardingDone) return <Navigate to="/topics" replace />
  return children
}

/** 页面懒加载包装 */
function Page({ element }) {
  return <Suspense fallback={null}>{element}</Suspense>
}

function AppLayout() {
  const location = useLocation()
  const onboardingDone = useUserProfileStore((s) => s.onboardingDone)

  // 全局 document.title
  useEffect(() => {
    document.title = `${ROUTE_TITLES[location.pathname] || '破浪·Breaker'} — 破浪·Breaker`
  }, [location.pathname])

  // 首次加载时恢复本地 profile
  useEffect(() => {
    if (!onboardingDone) {
      useUserProfileStore.getState().loadFromLocal()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const showTopNav = onboardingDone && location.pathname !== '/'

  return (
    <div id="app-root" className="app-root min-h-screen">
      {/* 背景轮换 — 只在主体流程页面显示 */}
      <Page element={<BackgroundRotator />} />

      {/* 主内容区 */}
      <div className="flex-1 flex flex-col min-h-screen">
        {/* Toast 通知容器 */}
        <Page element={<ToastContainer />} />
        {/* 顶部导航栏 */}
        {showTopNav && <Page element={<TopNav />} />}
        {/* 页面内容（留出顶部导航空间） */}
        <div className={showTopNav ? 'pt-14' : ''}>
          <Outlet />
        </div>
      </div>
    </div>
  )
}

export const router = createBrowserRouter([
  {
    path: '/',
    element: <AppLayout />,
    children: [
      { index: true, element: <Page element={<Landing />} /> },
      {
        path: 'onboarding',
        element: (
          <RedirectIfDone>
            <Page element={<Onboarding />} />
          </RedirectIfDone>
        ),
      },
      {
        path: 'topics',
        element: (
          <RequireOnboarding>
            <Page element={<Screen1 />} />
          </RequireOnboarding>
        ),
      },
      {
        path: 'favorites',
        element: (
          <RequireOnboarding>
            <Page element={<Favorites />} />
          </RequireOnboarding>
        ),
      },
      {
        path: 'production',
        element: (
          <RequireOnboarding>
            <Page element={<Screen2 />} />
          </RequireOnboarding>
        ),
      },
      {
        path: 'reviews',
        element: (
          <RequireOnboarding>
            <Page element={<Screen3 />} />
          </RequireOnboarding>
        ),
      },
      {
        path: 'works',
        element: (
          <RequireOnboarding>
            <Page element={<Screen4 />} />
          </RequireOnboarding>
        ),
      },
      {
        path: 'me',
        element: (
          <RequireOnboarding>
            <Page element={<Screen5 />} />
          </RequireOnboarding>
        ),
      },
    ],
  },
  { path: '*', element: <Navigate to="/" replace /> },
])

export default router
