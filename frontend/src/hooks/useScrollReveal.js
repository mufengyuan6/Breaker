/**
 * useScrollReveal — 滚动驱动的逐字符揭示动画
 * React hook（替代 framer-motion useScroll + useTransform）
 * 用法：const ref = useRef(null); const { charOpacities } = useScrollReveal(ref, text)
 */
import { useMemo, useRef, useState, useEffect } from 'react'

export function useScrollReveal(containerRef, text) {
  const [scrollProgress, setScrollProgress] = useState(0)
  const [isInView, setIsInView] = useState(false)

  const rafIdRef = useRef(null)
  const observerRef = useRef(null)

  const totalChars = text.length

  // 计算每个字符的目标透明度区间
  const charStates = useMemo(() => {
    return text.split('').map((char, index) => {
      const charProgress = index / (totalChars - 1 || 1)
      const start = Math.max(0, charProgress - 0.1)
      const end = Math.min(1, charProgress + 0.05)
      return { char, start, end, index }
    })
  }, [text, totalChars])

  // 根据 scrollProgress 计算每个字符的当前透明度
  const charOpacities = useMemo(() => {
    if (!isInView) {
      return charStates.map(() => 0.2)
    }
    return charStates.map(({ start, end }) => {
      const progress = scrollProgress
      if (progress <= start) return 0.2
      if (progress >= end) return 1
      // 在 start 和 end 之间线性插值
      const ratio = (progress - start) / (end - start)
      return 0.2 + ratio * 0.8
    })
  }, [charStates, isInView, scrollProgress])

  useEffect(() => {
    const el = containerRef.current
    if (!el) return

    const handleScroll = () => {
      const rect = el.getBoundingClientRect()
      const windowHeight = window.innerHeight

      const elementTop = rect.top
      const elementBottom = rect.bottom
      const elementHeight = rect.height

      // offset: ['start 0.8', 'end 0.2'] 对应元素顶部到达视口80%位置 到 元素底部到达视口20%位置
      const startThreshold = windowHeight * 0.8
      const endThreshold = windowHeight * 0.2

      const scrollStart = startThreshold - elementTop
      const scrollRange = elementBottom - endThreshold - (startThreshold - elementTop)

      if (scrollRange > 0) {
        setScrollProgress(Math.max(0, Math.min(1, scrollStart / scrollRange)))
      } else {
        setScrollProgress(elementTop < startThreshold ? 1 : 0)
      }
    }

    const throttledScroll = () => {
      if (rafIdRef.current) return
      rafIdRef.current = requestAnimationFrame(() => {
        handleScroll()
        rafIdRef.current = null
      })
    }

    observerRef.current = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          setIsInView(entry.isIntersecting)
          if (entry.isIntersecting) {
            window.addEventListener('scroll', throttledScroll, { passive: true })
            handleScroll() // 初始计算
          } else {
            window.removeEventListener('scroll', throttledScroll)
          }
        })
      },
      {
        threshold: 0,
        rootMargin: '-10% 0px -10% 0px',
      }
    )

    observerRef.current.observe(el)

    return () => {
      if (observerRef.current) {
        observerRef.current.disconnect()
        observerRef.current = null
      }
      window.removeEventListener('scroll', throttledScroll)
      if (rafIdRef.current) {
        cancelAnimationFrame(rafIdRef.current)
        rafIdRef.current = null
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [containerRef])

  return {
    scrollProgress,
    isInView,
    charStates,
    charOpacities,
  }
}

export default useScrollReveal
