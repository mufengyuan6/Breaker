import { useState } from 'react'
import FadeIn from './FadeIn.jsx'

const DEFAULT_CONFIG = {
  title: 'About Me',
  description:
    "With more than five years of experience in design, i focus on branding, web design, and user experience, i truly enjoy working with businesses that aim to stand out and present their best image. Let's build something incredible together!",
  ctaText: 'Contact Me',
  ctaHref: '#contact',
  showCorners: true,
  theme: {
    // 破浪品牌色默认值
    bgColor: '#1E1B2E',        // 深紫背景（原 #0C0C0C）
    headingFrom: '#7C3AED',    // 标题渐变起始（主色）
    headingTo: '#A78BFA',      // 标题渐变结束（主色淡）
    descColor: '#EDE9FE',      // 描述文字（淡紫）
    ctaGradient: 'linear-gradient(123deg, #5B21B6 7%, #7C3AED 37%, #A78BFA 72%, #F59E0B 100%)',
    ctaShadow: '0px 4px 4px rgba(124, 58, 237, 0.25), 4px 4px 12px #7C3AED inset',
    ctaOutline: '#EDE9FE',
  },
}

const DEFAULT_CORNER_IMAGES = [
  { src: 'https://shrug-person-78902957.figma.site/_components/v2/ebb2b8f25d8e24d5f0a5ca8af4c950de81aa2fd7/moon_icon.11395d36.png', position: 'top-[4%] left-[1%] sm:left-[2%] md:left-[4%]', size: 'clamp(120px, 20vw, 210px)', delay: 0.1, x: -80 },
  { src: 'https://shrug-person-78902957.figma.site/_components/v2/ebb2b8f25d8e24d5f0a5ca8af4c950de81aa2fd7/p59_1.4659672e.png', position: 'bottom-[8%] left-[3%] sm:left-[6%] md:left-[10%]', size: 'clamp(100px, 16vw, 180px)', delay: 0.25, x: -80 },
  { src: 'https://shrug-person-78902957.figma.site/_components/v2/ebb2b8f25d8e24d5f0a5ca8af4c950de81aa2fd7/lego_icon-1.703bb594.png', position: 'top-[4%] right-[1%] sm:right-[2%] md:right-[4%]', size: 'clamp(120px, 20vw, 210px)', delay: 0.15, x: 80 },
  { src: 'https://shrug-person-78902957.figma.site/_components/v2/ebb2b8f25d8e24d5f0a5ca8af4c950de81aa2fd7/Group_134-1.2e04f3ce.png', position: 'bottom-[8%] right-[3%] sm:right-[6%] md:right-[10%]', size: 'clamp(130px, 22vw, 220px)', delay: 0.3, x: 80 },
]

// PageHero — 通用页面 Hero 区块（设计系统复刻 + 破浪品牌色适配）
export default function PageHero({
  config = DEFAULT_CONFIG,
  cornerImages = DEFAULT_CORNER_IMAGES,
}) {
  const [hovered, setHovered] = useState(false)
  const [active, setActive] = useState(false)

  const theme = config.theme || {}

  // 标题样式：渐变文字
  const headingStyle = {
    fontSize: 'clamp(3rem, 12vw, 160px)',
    fontFamily: "'Kanit', sans-serif",
    background: `linear-gradient(180deg, ${theme.headingFrom || '#7C3AED'} 0%, ${theme.headingTo || '#A78BFA'} 100%)`,
    WebkitBackgroundClip: 'text',
    WebkitTextFillColor: 'transparent',
    backgroundClip: 'text',
  }

  // 描述文字样式
  const descStyle = {
    fontSize: 'clamp(1rem, 2vw, 1.35rem)',
    fontFamily: "'Kanit', sans-serif",
    fontWeight: 500,
    color: theme.descColor || '#EDE9FE',
    lineHeight: 1.6,
  }

  // CTA 按钮样式
  const ctaStyle = {
    background: theme.ctaGradient || 'linear-gradient(123deg, #5B21B6 7%, #7C3AED 37%, #A78BFA 72%, #F59E0B 100%)',
    boxShadow: theme.ctaShadow || '0px 4px 4px rgba(124, 58, 237, 0.25), 4px 4px 12px #7C3AED inset',
    outline: `2px solid ${theme.ctaOutline || '#EDE9FE'}`,
    outlineOffset: '-3px',
    opacity: active ? 0.75 : hovered ? 0.9 : 1,
    color: '#ffffff',
  }

  return (
    <section
      className="page-hero relative min-h-screen flex flex-col items-center justify-center overflow-hidden"
      style={{ backgroundColor: config.bgColor }}
    >
      {/* 4个角装饰图片 (绝对定位, z-0) — 可配置显示/隐藏 */}
      {config.showCorners && (
        <>
          {cornerImages.map((img, i) => (
            <FadeIn
              key={i}
              as="img"
              src={img.src}
              alt=""
              className={`absolute z-0 h-auto ${img.position}`}
              style={{ width: img.size }}
              delay={img.delay}
              duration={0.9}
              x={img.x}
              y={0}
            />
          ))}
        </>
      )}

      {/* 中心内容区 (relative z-10) */}
      <div className="relative z-10 max-w-4xl mx-auto px-5 sm:px-8 md:px-10 py-20">
        <div className="flex flex-col items-center gap-16 sm:gap-20 md:gap-24">
          {/* Group 1: 标题 + 描述文本 */}
          <div className="flex flex-col items-center gap-10 sm:gap-14 md:gap-16">
            {/* 主标题 — 支持渐变或纯色 */}
            <FadeIn delay={0} y={40}>
              <h2 className="hero-heading font-black uppercase leading-none tracking-tight text-center" style={headingStyle}>
                {config.title}
              </h2>
            </FadeIn>

            {/* 副标题/描述文本 */}
            <FadeIn delay={0.15} y={20}>
              <p className="hero-description text-center leading-relaxed max-w-[560px]" style={descStyle}>
                {config.description}
              </p>
            </FadeIn>
          </div>

          {/* Group 2: CTA 按钮 */}
          <FadeIn delay={0.3} y={20}>
            {config.ctaText && (
              <a
                href={config.ctaHref || '#contact'}
                className="hero-cta inline-flex items-center justify-center rounded-full font-medium uppercase tracking-widest transition-opacity duration-200 px-8 py-3 sm:px-10 sm:py-3.5 md:px-12 md:py-4 text-xs sm:text-sm md:text-base"
                onMouseEnter={() => setHovered(true)}
                onMouseLeave={() => setHovered(false)}
                onMouseDown={() => setActive(true)}
                onMouseUp={() => setActive(false)}
                style={ctaStyle}
              >
                {config.ctaText}
              </a>
            )}
          </FadeIn>
        </div>
      </div>
    </section>
  )
}
