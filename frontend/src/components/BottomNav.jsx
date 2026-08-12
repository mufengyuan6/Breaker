import { useLocation, useNavigate } from 'react-router-dom'
import { useFavoritesStore } from '@/stores/favorites'
import { useQueueStore } from '@/stores/queue'
import { buildNavItems } from './navItems.jsx'

// BottomNav — 底部 Tab 导航
export default function BottomNav() {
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
    <nav
      className="fixed bottom-0 left-0 right-0 z-30 glass-subtle safe-area-bottom"
      style={{ borderRadius: 'var(--radius-3xl) var(--radius-3xl) 0 0' }}
    >
      <div className="max-w-lg mx-auto flex items-center justify-around h-16 px-1">
        {navItems.map((item) => (
          <button
            key={item.path}
            className={`relative flex flex-col items-center justify-center gap-1 px-3 py-1.5 transition-all duration-300 min-w-0 ${
              isActive(item.path)
                ? 'font-bold scale-105'
                : 'text-text-tertiary hover:text-text-secondary opacity-80 hover:opacity-100'
            }`}
            style={{
              borderRadius: 'var(--radius-xl)',
              ...(isActive(item.path) ? { color: item.accent, background: item.accent + '18' } : {}),
            }}
            onClick={() => navigate(item.path)}
          >
            {isActive(item.path) && (
              <span
                className="absolute -top-1 left-1/2 -translate-x-1/2 w-6 h-1 rounded-full"
                style={{ background: item.accent, boxShadow: `0 0 10px ${item.accent}` }}
              />
            )}
            {item.icon}
            <span className="text-[10px] font-semibold whitespace-nowrap tracking-wide">{item.label}</span>
            {item.badge > 0 && (
              <span
                className="absolute top-0.5 right-0.5 min-w-[16px] h-4 px-1 rounded-full text-[9px] text-white font-bold flex items-center justify-center leading-none shadow-sm"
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
