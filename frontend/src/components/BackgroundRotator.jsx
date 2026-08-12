import { useEffect, useRef, useState } from 'react'
import { useLocation } from 'react-router-dom'

// 主体流程页面路径
const MAIN_FLOW_PATHS = ['/topics', '/production', '/reviews', '/works', '/me']

// 图片分组 — 按色调相近分组 (使用 public 目录路径)
const IMAGE_GROUPS = [
  // 蓝色/水色组 (冷色调)
  [
    { src: '/backgrounds/blue-atlantis.jpg', tone: 'blue' },
    { src: '/backgrounds/cyan-dreamcore-1.jpg', tone: 'cyan' },
  ],
  // 绿色/自然组
  [
    { src: '/backgrounds/green-shade-1.jpg', tone: 'green' },
    { src: '/backgrounds/green-shade-2.jpg', tone: 'green' },
    { src: '/backgrounds/green-shade-3.jpg', tone: 'green' },
  ],
  // 梦幻/时钟组 (超现实)
  [
    { src: '/backgrounds/dream-soul.jpg', tone: 'dream' },
    { src: '/backgrounds/dreamcore-11.jpg', tone: 'dream' },
    { src: '/backgrounds/dreamcore-14.jpg', tone: 'dream' },
    { src: '/backgrounds/dreamcore-6.jpg', tone: 'dream' },
  ],
  // 青绿/梦幻组
  [
    { src: '/backgrounds/teal-surreal.jpg', tone: 'teal' },
  ],
]

// BackgroundRotator — 梦核风格背景图慢速轮换组件
// 只在主体流程页面（topics/production/reviews/works/me）显示
export default function BackgroundRotator({
  interval = 15000,      // 轮换间隔(ms)，默认15秒
  fadeDuration = 2000,   // 淡入淡出时长(ms)
  shuffle = true,        // 是否随机顺序
}) {
  const location = useLocation()
  const isMainFlow = MAIN_FLOW_PATHS.includes(location.pathname)

  // 打乱顺序
  const flatImages = IMAGE_GROUPS.flat()
  const [images] = useState(() =>
    shuffle ? [...flatImages].sort(() => Math.random() - 0.5) : flatImages
  )
  const [currentIndex, setCurrentIndex] = useState(0)
  const timerRef = useRef(null)

  const switchBackground = () => {
    setCurrentIndex((i) => (i + 1) % images.length)
  }

  useEffect(() => {
    if (isMainFlow) {
      timerRef.current = setInterval(switchBackground, interval)
      document.body.classList.add('bg-rotator-active')
    }
    return () => {
      if (timerRef.current) {
        clearInterval(timerRef.current)
        timerRef.current = null
      }
      document.body.classList.remove('bg-rotator-active')
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isMainFlow, interval, images.length])

  if (!isMainFlow) return null

  return (
    <div className="bg-rotator-wrapper" aria-hidden="true">
      <div className="bg-images-container">
        {images.map((img, index) => (
          <img
            key={index}
            src={img.src}
            alt=""
            className={`bg-image ${currentIndex === index ? 'active' : ''}`}
            loading="eager"
          />
        ))}
      </div>
      {/* 顶部淡化层：背景图延伸到 tab 区域，但 tab 处背景图明显压浅 */}
      <div className="bg-top-fade" aria-hidden="true"></div>
    </div>
  )
}
