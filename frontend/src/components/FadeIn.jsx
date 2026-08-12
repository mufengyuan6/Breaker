import { useEffect, useRef, useState } from 'react'

// FadeIn — 滚动触发淡入动画组件（React 版 framer-motion FadeIn）
export default function FadeIn({
  as = 'div',
  delay = 0,
  duration = 0.7,
  x = 0,
  y = 30,
  className = '',
  once = true,
  margin = '50px',
  threshold = 0,
  children,
  ...rest
}) {
  const elementRef = useRef(null)
  const [isVisible, setIsVisible] = useState(false)
  const hasTriggeredRef = useRef(false)

  useEffect(() => {
    const el = elementRef.current
    if (!el) return

    // 解析 margin 值
    const marginPx = parseInt(margin) || 50
    const rootMargin = `${marginPx}px 0px ${marginPx}px 0px`

    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            setIsVisible(true)
            hasTriggeredRef.current = true
            if (once && observer) {
              observer.disconnect()
            }
          } else if (!once && hasTriggeredRef.current) {
            setIsVisible(false)
          }
        })
      },
      {
        threshold,
        rootMargin,
      }
    )

    observer.observe(el)
    return () => observer.disconnect()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [once, margin, threshold])

  // 计算动画样式
  const computedStyle = {
    transform: isVisible ? 'translate3d(0, 0, 0)' : `translate3d(${x}px, ${y}px, 0)`,
    opacity: isVisible ? 1 : 0,
    transition: `opacity ${duration}s cubic-bezier(0.25, 0.1, 0.25, 1) ${delay}s,
                 transform ${duration}s cubic-bezier(0.25, 0.1, 0.25, 1) ${delay}s`,
    willChange: 'opacity, transform',
  }

  const Tag = as
  return (
    <Tag ref={elementRef} className={`fade-in-element ${className}`} style={computedStyle} {...rest}>
      {children}
    </Tag>
  )
}
