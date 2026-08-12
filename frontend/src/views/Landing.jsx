import { useState, useEffect, useMemo, useCallback } from 'react'
import { Link } from 'react-router-dom'
import HamburgerToggle from '@/components/HamburgerToggle'

const videos = [
  { url: 'https://d8j0ntlcm91z4.cloudfront.net/user_38xzZboKViGWJOttwIXH07lWA1P/hf_20260702_081127_0992a171-d3c6-4978-8213-0ec5df8b6d63.mp4', label: '金色时刻' },
  { url: 'https://d8j0ntlcm91z4.cloudfront.net/user_38xzZboKViGWJOttwIXH07lWA1P/hf_20260702_092026_dd05b805-ea0f-40b2-8c52-332b88502592.mp4', label: '静水流深' },
  { url: 'https://d8j0ntlcm91z4.cloudfront.net/user_38xzZboKViGWJOttwIXH07lWA1P/hf_20260702_081042_df7202bf-bd80-4b2b-bbc6-1f09ba2870e9.mp4', label: '深林' },
  { url: 'https://d8j0ntlcm91z4.cloudfront.net/user_38xzZboKViGWJOttwIXH07lWA1P/hf_20260702_080959_4cac5234-3573-464e-a5b7-76b94b8a7d61.mp4', label: '黎明' },
]

const overlayPng = 'https://soft-zoom-63098134.figma.site/_assets/v11/0b4a435b2df2747593c43d7a1c9b4578f7d8d90c.png'
const navLinks = ['如何运作', '功能', '定价', '社区']
const stats = ['每日自动选题', '全流程 AI 创作', '数据驱动复盘', '你独有的叙事引擎']
const videoColors = ['#D4A574', '#7BA7C9', '#4A7C59', '#C9A87B']

export default function Landing() {
  const [activeVideo, setActiveVideo] = useState(0)
  const [isTransitioning, setIsTransitioning] = useState(false)
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false)

  const isDarkMode = useMemo(() => activeVideo === 2, [activeVideo])

  const switchVideo = useCallback((index) => {
    if (index === activeVideo || isTransitioning) return
    setActiveVideo(index)
    setIsTransitioning(true)
    setTimeout(() => { setIsTransitioning(false) }, 1000)
  }, [activeVideo, isTransitioning])

  // Lock body scroll when mobile menu is open
  useEffect(() => {
    document.body.style.overflow = mobileMenuOpen ? 'hidden' : ''
    return () => { document.body.style.overflow = '' }
  }, [mobileMenuOpen])

  return (
    <section className="relative w-full h-screen overflow-hidden bg-black">
      {/* ── Video Background Layer ── */}
      {videos.map((video, i) => (
        <video
          key={i}
          src={video.url}
          autoPlay
          muted
          loop
          playsInline
          className="video-layer absolute inset-0 w-full h-full object-cover"
          style={{ opacity: i === activeVideo ? 1 : 0, transition: 'opacity 1000ms ease-in-out' }}
        />
      ))}

      {/* ── PNG Overlay ── */}
      <img
        src={overlayPng}
        alt=""
        className="overlay-bob absolute inset-0 w-full h-full object-cover pointer-events-none"
        style={{ zIndex: 1 }}
      />

      {/* ── Content Layer ── */}
      <div className="relative flex flex-col h-full" style={{ zIndex: 2 }}>
        {/* ── Navigation ── */}
        <nav className="flex items-center justify-between px-6 sm:px-10 py-5">
          <a href="#" className="text-white text-xl sm:text-2xl italic select-none" style={{ fontFamily: "'Instrument Serif', serif" }}>
            破浪·Breaker
          </a>

          {/* Desktop Nav (md+) */}
          <div className="hidden md:flex items-center gap-1">
            <div className="liquid-glass rounded-full flex items-center gap-1 px-2 py-1.5">
              {navLinks.map(link => (
                <a key={link} href="#" className="nav-link text-white/90 text-sm px-3 py-1.5 rounded-full hover:text-white" style={{ fontFamily: 'system-ui, sans-serif' }}>
                  {link}
                </a>
              ))}
            </div>
            <Link to="/onboarding" className="ml-3 bg-white text-black text-sm font-medium px-5 py-2 rounded-full hover:bg-white/90 transition-colors" style={{ fontFamily: 'system-ui, sans-serif' }}>
              开始使用
            </Link>
          </div>

          {/* Mobile Hamburger */}
          <HamburgerToggle
            className="md:hidden liquid-glass"
            containerClass="w-10 h-10"
            open={mobileMenuOpen}
            color="#fff"
            onClick={() => setMobileMenuOpen(v => !v)}
          />
        </nav>

        {/* ── Hero Content ── */}
        <div className="hero-content flex-1 flex flex-col items-center justify-center px-6 text-center" style={{ color: isDarkMode ? '#182C41' : '#fff', transition: 'color 700ms ease-in-out' }}>
          {/* Badge */}
          <div className="liquid-glass rounded-full px-5 py-2 mb-8">
            <span className="text-xs sm:text-sm" style={{ fontFamily: 'system-ui, sans-serif' }}>
              AI 驱动的短视频创作 — 从选题到发布，全流程自主运转
            </span>
          </div>

          {/* Heading */}
          <h1 className="text-4xl sm:text-5xl md:text-7xl lg:text-[5.5rem] leading-[1.1] max-w-4xl mb-6" style={{ fontFamily: "'Instrument Serif', serif" }}>
            让内容自己
            <br />
            长出来
          </h1>

          {/* Subtext */}
          <p className="max-w-xl leading-relaxed mb-10 text-sm sm:text-base opacity-80" style={{ fontFamily: 'system-ui, sans-serif' }}>
            不再纠结选题、不再熬夜剪辑。AI 从流量数据中定位稀缺叙事，
            <br />
            把你独特的经验变成持续增长的短视频资产。
          </p>

          {/* CTA */}
          <div className="flex items-center gap-3 mb-10">
            <Link to="/onboarding" className="bg-white text-black text-sm font-medium px-6 py-3 rounded-full hover:bg-white/90 transition-colors" style={{ fontFamily: 'system-ui, sans-serif' }}>
              免费开始
            </Link>
            <a href="#how-it-works" className="text-white/70 text-sm hover:text-white transition-colors" style={{ fontFamily: 'system-ui, sans-serif' }}>
              了解更多 →
            </a>
          </div>

          {/* Video Switcher */}
          <div className="flex items-center gap-2 sm:gap-3">
            {videos.map((video, i) => (
              <button
                key={i}
                className="video-btn text-xs sm:text-sm px-3 sm:px-4 py-1.5 rounded-full border-b-2 transition-all duration-200"
                style={{
                  fontFamily: 'system-ui, sans-serif',
                  backgroundColor: i === activeVideo ? videoColors[i] : 'transparent',
                  color: isDarkMode && i !== activeVideo ? '#182C41' : '#fff',
                  opacity: i === activeVideo ? 1 : 0.5,
                  borderColor: i === activeVideo ? 'currentColor' : 'transparent',
                }}
                onMouseEnter={e => { if (i !== activeVideo) e.currentTarget.style.opacity = '0.8' }}
                onMouseLeave={e => { if (i !== activeVideo) e.currentTarget.style.opacity = '0.5' }}
                onClick={() => switchVideo(i)}
              >
                {video.label}
              </button>
            ))}
          </div>
        </div>

        {/* ── Bottom Stats ── */}
        <div className="flex items-center justify-center gap-2 sm:gap-4 px-6 pb-6 sm:pb-8 flex-wrap">
          {stats.map((stat, i) => (
            <span key={i} className="flex items-center gap-2 sm:gap-4">
              {i > 0 && <span className="hidden sm:inline mx-2 sm:mx-3 opacity-40 text-white/70">|</span>}
              <span className="text-white/70 text-xs sm:text-sm" style={{ fontFamily: 'system-ui, sans-serif' }}>{stat}</span>
            </span>
          ))}
        </div>
      </div>

      {/* ── Mobile Menu Overlay ── */}
      {mobileMenuOpen && (
        <div className="fixed inset-0 z-50 bg-black/60" style={{ backdropFilter: 'blur(4px)', WebkitBackdropFilter: 'blur(4px)' }}>
          <div className="flex flex-col items-center justify-center h-full">
            {navLinks.map((link, i) => (
              <a key={link} href="#" className="menu-link text-white text-3xl py-3 visible-state"
                style={{ fontFamily: 'system-ui, sans-serif', transitionDelay: `${100 + i * 50}ms` }}
                onClick={() => setMobileMenuOpen(false)}
              >
                {link}
              </a>
            ))}
            <Link to="/onboarding" className="menu-cta mt-8 bg-white text-black text-lg font-medium px-8 py-3 rounded-full visible-state"
              style={{ fontFamily: 'system-ui, sans-serif', transitionDelay: '300ms' }}
              onClick={() => setMobileMenuOpen(false)}
            >
              开始使用
            </Link>
          </div>
        </div>
      )}
    </section>
  )
}
