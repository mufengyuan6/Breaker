import { useLocation, useNavigate } from 'react-router-dom'
import { useFavoritesStore } from '@/stores/favorites'
import { useQueueStore } from '@/stores/queue'
import { buildNavItems } from './navItems.jsx'

// TopNav — 顶部 Tab 导航
export default function TopNav() {
  const location = useLocation()
  const navigate = useNavigate()
  const favStore = useFavoritesStore()
  const queueStore = useQueueStore()

  const navItems = buildNavItems({
    queueActiveCount: queueStore.activeProductions.length,
    queueLength: queueStore.queueLength,
    favCount: favStore.favCount,
  })

  const isActive = (path) => location.pathname === path

  return (
    <nav className="fixed top-0 left-0 right-0 z-30 glass-subtle safe-area-top">
      <div className="max-w-lg mx-auto flex items-center justify-around h-14 px-1">
        {navItems.map((item) => (
          <button
            key={item.path}
            className={`relative flex flex-col items-center justify-center gap-0.5 px-3 py-1.5 transition-all duration-300 min-w-0 ${
              isActive(item.path)
                ? 'font-bold'
                : 'text-text-tertiary hover:text-text-secondary opacity-70 hover:opacity-100'
            }`}
            style={isActive(item.path) ? { color: item.accent } : undefined}
            onClick={() => navigate(item.path)}
          >
            {isActive(item.path) && (
              <span
                className="absolute -bottom-1 left-1/2 -translate-x-1/2 w-8 h-0.5 rounded-full"
                style={{ background: item.accent }}
              />
            )}
            {item.icon}
            <span className="text-[10px] font-semibold whitespace-nowrap tracking-wide">{item.label}</span>
            {item.badge > 0 && (
              <span
                className="absolute -top-0.5 right-0.5 min-w-[14px] h-3.5 px-1 rounded-full text-[8px] text-white font-bold flex items-center justify-center leading-none shadow-sm"
                style={{ background: item.accent }}
              >
                {item.badge > 99 ? '99+' : item.badge}
              </span>
            )}
          </button>
        ))}
      </div>
    </nav>
  )
}
