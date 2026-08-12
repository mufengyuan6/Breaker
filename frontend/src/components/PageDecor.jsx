import FadeIn from './FadeIn.jsx'

// 默认角图配置（响应式尺寸，比 PageHero 小）
const DEFAULT_IMAGES = [
  {
    src: 'https://shrug-person-78902957.figma.site/_components/v2/ebb2b8f25d8e24d5f0a5ca8af4c950de81aa2fd7/moon_icon.11395d36.png',
    position: 'top-2 left-2 sm:top-4 sm:left-4',
    sizeClass: 'w-16 sm:w-20 md:w-24',
    delay: 0.1,
    x: -40,
  },
  {
    src: 'https://shrug-person-78902957.figma.site/_components/v2/ebb2b8f25d8e24d5f0a5ca8af4c950de81aa2fd7/p59_1.4659672e.png',
    position: 'bottom-16 left-3 sm:bottom-20 sm:left-6',
    sizeClass: 'w-14 sm:w-16 md:w-20',
    delay: 0.25,
    x: -40,
  },
  {
    src: 'https://shrug-person-78902957.figma.site/_components/v2/ebb2b8f25d8e24d5f0a5ca8af4c950de81aa2fd7/lego_icon-1.703bb594.png',
    position: 'top-2 right-2 sm:top-4 sm:right-4',
    sizeClass: 'w-16 sm:w-20 md:w-24',
    delay: 0.15,
    x: 40,
  },
  {
    src: 'https://shrug-person-78902957.figma.site/_components/v2/ebb2b8f25d8e24d5f0a5ca8af4c950de81aa2fd7/Group_134-1.2e04f3ce.png',
    position: 'bottom-16 right-3 sm:bottom-20 sm:right-6',
    sizeClass: 'w-16 sm:w-20 md:w-24',
    delay: 0.3,
    x: 40,
  },
]

// PageDecor — 轻量页面容器（背景透明、默认无角落 icon，让背景图轮换透出）
export default function PageDecor({
  bgColor = 'transparent',
  showCorners = false,
  cornerOpacity = 0.6,
  customImages = null,
  children,
}) {
  const resolvedImages = customImages || DEFAULT_IMAGES

  return (
    <div className="page-decor relative" style={{ backgroundColor: bgColor }}>
      {/* 4个角装饰图（默认关闭，避免遮挡背景图轮换） */}
      {showCorners && (
        <>
          {resolvedImages.map((img, i) => (
            <FadeIn
              key={i}
              as="img"
              src={img.src}
              alt=""
              className={`absolute h-auto pointer-events-none ${img.position} ${img.sizeClass}`}
              delay={img.delay}
              duration={0.9}
              x={img.x}
              y={0}
              style={{ opacity: cornerOpacity }}
            />
          ))}
        </>
      )}

      {/* 内容 */}
      <div className="relative z-10">{children}</div>
    </div>
  )
}
