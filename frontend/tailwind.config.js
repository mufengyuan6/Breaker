/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{vue,js,ts,jsx,tsx}'],
  darkMode: 'class',
  theme: {
    extend: {
      /* ===== Primitives — 紫+黄配色体系 ===== */
      colors: {
        'brand': {
          DEFAULT: '#7C3AED',   // 深紫 violet-600
          light: '#A78BFA',      // 浅紫 violet-400
          dark: '#5B21B6',       // 暗紫 violet-800
        },
        'accent': {
          DEFAULT: '#F59E0B',    // 琥珀金 amber-500
          hover: '#FBBF24',      // 亮金 amber-400
        },
        'success': '#059669',    // 翠绿 emerald-600
        'warning': '#D97706',    // 深琥珀 amber-600
        'error': '#DC2626',      // 红 red-600
        'surface': {
          light: '#FFFFFF',
          dark: '#2D1B69',       // 暗紫表面
        },
        'bg': {
          light: '#FAF5FF',      // 淡薰衣草
          dark: '#0F0720',       // 近黑紫
        },
        'text': {
          primary: { light: '#1E1B2E', dark: '#EDE9FE' },
          secondary: '#6B7280',
          tertiary: '#9CA3AF',
        },
        'border': '#E5E0F0',     // 薰衣草边框
        /* 🆕 六页面差异化强调色 */
        'page-accent': {
          indigo: '#4F46E5',           // 靛紫 indigo-600
          'indigo-light': '#6366F1',   // 亮靛 indigo-500
          'indigo-bg': 'rgba(79,70,229,0.08)',
          emerald: '#059669',          // 翡翠绿 emerald-600
          'emerald-light': '#10B981',  // 亮翡翠 emerald-500
          'emerald-bg': 'rgba(5,150,105,0.08)',
          amber: '#F59E0B',            // 亮琥珀 amber-500
          'amber-light': '#FBBF24',    // 浅琥珀 amber-400
          'amber-bg': 'rgba(245,158,11,0.08)',
        },
      },
      fontFamily: {
        display: ['Space Grotesk', 'system-ui', 'sans-serif'],
        body: ['DM Sans', 'system-ui', 'sans-serif'],
        mono: ['JetBrains Mono', 'monospace'],
        // 🆕 v5.1b: 吸收 Lumora 的 Instrument Serif 用作品牌展示体（备选）
        serif: ['Instrument Serif', 'Georgia', 'serif'],
      },
      fontSize: {
        /* 🎨 iPhone mockup-inspired type scale — tighter line-height for headings */
        'xs': ['12px', { lineHeight: '1.5' }],
        'sm': ['13px', { lineHeight: '1.5' }],
        'base': ['14px', { lineHeight: '1.5' }],
        'lg': ['15px', { lineHeight: '1.4' }],
        'xl': ['18px', { lineHeight: '1.3' }],
        '2xl': ['24px', { lineHeight: '1.2' }],
        '3xl': ['32px', { lineHeight: '1.1' }],
        '4xl': ['38px', { lineHeight: '1.05' }],
        '5xl': ['48px', { lineHeight: '0.95' }],
        'hero': ['75px', { lineHeight: '0.95' }],
      },
      spacing: {
        /* 🎨 iPhone mockup-inspired spacing — 4px base, generous gaps */
        '1': '4px',
        '2': '8px',
        '3': '12px',
        '4': '16px',
        '5': '20px',
        '6': '24px',
        '7': '28px',
        '8': '32px',
        '10': '40px',
        '12': '48px',
        '14': '56px',
        '16': '64px',
        '18': '72px',
        '20': '80px',
      },
      borderRadius: {
        /* 🎨 iPhone mockup-inspired radius scale — softer, more organic */
        'sm': '8px',
        'md': '10px',
        'lg': '14px',
        'xl': '18px',
        '2xl': '22px',
        '3xl': '26px',
        '4xl': '32px',
        'sheet': '60px',   /* top-sheet corners like mockup */
        'pill': '999px',   /* pill buttons like mockup */
        'full': '9999px',
      },
      boxShadow: {
        /* 🎨 iPhone mockup-inspired shadows — layered, warm, floating */
        'xs': '0 1px 2px rgba(0,0,0,0.04)',
        'sm': '0 1px 3px rgba(0,0,0,0.06), 0 1px 2px rgba(0,0,0,0.03)',
        'md': '0 4px 12px rgba(0,0,0,0.06), 0 2px 4px rgba(0,0,0,0.03)',
        'lg': '0 8px 24px rgba(0,0,0,0.08), 0 4px 8px rgba(0,0,0,0.03)',
        'xl': '0 16px 40px rgba(0,0,0,0.10), 0 8px 16px rgba(0,0,0,0.04)',
        '2xl': '0 24px 60px rgba(0,0,0,0.12), 0 12px 24px rgba(0,0,0,0.05)',
        /* Warm tinted shadows (per-page accent tinted) */
        'warm-sm': '0 4px 12px rgba(190, 120, 110, 0.12)',
        'warm-md': '0 8px 24px rgba(190, 120, 110, 0.16)',
        'warm-lg': '0 16px 40px rgba(190, 120, 110, 0.18)',
        'warm-xl': '0 30px 60px rgba(190, 120, 110, 0.28)',
        /* Glows */
        'glow': '0 0 24px rgba(124, 58, 237, 0.25)',
        'glow-accent': '0 0 18px rgba(245, 158, 11, 0.3)',
        'glow-indigo': '0 0 20px rgba(79, 70, 229, 0.25)',
        'glow-emerald': '0 0 20px rgba(5, 150, 105, 0.2)',
        'glow-amber': '0 0 18px rgba(245, 158, 11, 0.3)',
      },
      /* ===== Animation — Spring Physics ===== */
      transitionDuration: {
        '150': '150ms',
        '200': '200ms',
        '250': '250ms',
        '400': '400ms',
        '600': '600ms',
        '800': '800ms',
      },
      keyframes: {
        'card-flip': {
          '0%': { transform: 'rotateY(0deg)', opacity: '1' },
          '100%': { transform: 'rotateY(-180deg)', opacity: '0' },
        },
        'fade-up': {
          '0%': { opacity: '0', transform: 'translateY(20px)' },
          '100%': { opacity: '1', transform: 'translateY(0)' },
        },
        'slide-in-right': {
          '0%': { opacity: '0', transform: 'translateX(30px)' },
          '100%': { opacity: '1', transform: 'translateX(0)' },
        },
        'toast-in': {
          '0%': { transform: 'translateY(-100%) scale(0.9)', opacity: '0' },
          '100%': { transform: 'translateY(0) scale(1)', opacity: '1' },
        },
        'toast-out': {
          '0%': { opacity: '1' },
          '100%': { opacity: '0' },
        },
        'skeleton-pulse': {
          '0%, 100%': { opacity: '0.4' },
          '50%': { opacity: '0.8' },
        },
        'btn-press': {
          '0%': { transform: 'scale(1)' },
          '50%': { transform: 'scale(0.97)' },
          '100%': { transform: 'scale(1)' },
        },
        'count-up': {
          '0%': { opacity: '0', transform: 'translateY(8px)' },
          '100%': { opacity: '1', transform: 'translateY(0)' },
        },
        /* 🆕 Spring-based keyframes */
        'spring-up': {
          '0%': { opacity: '0', transform: 'translateY(16px) scale(0.96)' },
          '60%': { opacity: '1', transform: 'translateY(-2px) scale(1.01)' },
          '100%': { opacity: '1', transform: 'translateY(0) scale(1)' },
        },
        'spring-in': {
          '0%': { opacity: '0', transform: 'scale(0.92)' },
          '50%': { opacity: '1', transform: 'scale(1.03)' },
          '100%': { opacity: '1', transform: 'scale(1)' },
        },
        'stagger-fade': {
          '0%': { opacity: '0', transform: 'translateY(12px)' },
          '100%': { opacity: '1', transform: 'translateY(0)' },
        },
        'glow-pulse': {
          '0%, 100%': { boxShadow: '0 0 12px rgba(124,58,237,0.15)' },
          '50%': { boxShadow: '0 0 28px rgba(124,58,237,0.35)' },
        },
        'penetration-slide': {
          '0%': { opacity: '0', transform: 'translateY(20px)' },
          '60%': { opacity: '1', transform: 'translateY(-3px)' },
          '100%': { opacity: '1', transform: 'translateY(0)' },
        },
        'shimmer': {
          '0%': { backgroundPosition: '-200% 0' },
          '100%': { backgroundPosition: '200% 0' },
        },
        /* 🎨 iPhone mockup-inspired keyframes — dcRise family */
        'dc-rise': {
          '0%': { opacity: '0', transform: 'translateY(28px)' },
          '100%': { opacity: '1', transform: 'translateY(0)' },
        },
        'dc-rise-sm': {
          '0%': { opacity: '0', transform: 'translateY(16px)' },
          '100%': { opacity: '1', transform: 'translateY(0)' },
        },
        'dc-in-left': {
          '0%': { opacity: '0', transform: 'translateX(-18px)' },
          '100%': { opacity: '1', transform: 'translateX(0)' },
        },
        'dc-pop': {
          '0%': { opacity: '0', transform: 'scale(0.8)' },
          '100%': { opacity: '1', transform: 'scale(1)' },
        },
        'dc-scale': {
          '0%': { opacity: '0', transform: 'scale(0.9)' },
          '100%': { opacity: '1', transform: 'scale(1)' },
        },
        'dc-ken': {
          '0%': { transform: 'scale(1.16)' },
          '100%': { transform: 'scale(1)' },
        },
        /* 🆕 v5.1b: Lumora train-bob 提取为通用 float-bob */
        'float-bob': {
          '0%, 100%': { transform: 'scale(1.03) translateY(0)' },
          '50%':      { transform: 'scale(1.03) translateY(-6px)' },
        },
      },
      animation: {
        'card-flip': 'card-flip 400ms cubic-bezier(0.34, 1.56, 0.64, 1)',
        'fade-up': 'fade-up 400ms ease-out',
        'slide-in': 'slide-in-right 250ms ease-out',
        'toast-in': 'toast-in 350ms cubic-bezier(0.34, 1.56, 0.64, 1)',
        'toast-out': 'toast-out 200ms ease-in forwards',
        'skeleton': 'skeleton-pulse 1.5s ease-in-out infinite',
        'btn-press': 'btn-press 150ms cubic-bezier(0.34, 1.56, 0.64, 1)',
        'count-up': 'count-up 600ms ease-out',
        /* 🆕 Spring animations */
        'spring-up': 'spring-up 600ms cubic-bezier(0.34, 1.56, 0.64, 1)',
        'spring-in': 'spring-in 400ms cubic-bezier(0.34, 1.56, 0.64, 1)',
        'stagger-fade': 'stagger-fade 500ms cubic-bezier(0.22, 1, 0.36, 1) both',
        'glow-pulse': 'glow-pulse 2.5s ease-in-out infinite',
        'penetration-slide': 'penetration-slide 500ms cubic-bezier(0.34, 1.56, 0.64, 1)',
        'shimmer': 'shimmer 2s linear infinite',
        /* 🎨 iPhone mockup-inspired animations — dc family */
        'dc-rise': 'dc-rise 0.85s cubic-bezier(0.22, 1, 0.36, 1) backwards',
        'dc-rise-sm': 'dc-rise-sm 0.85s cubic-bezier(0.22, 1, 0.36, 1) backwards',
        'dc-fade': 'dc-fade 0.85s cubic-bezier(0.22, 1, 0.36, 1) backwards',
        'dc-in-left': 'dc-in-left 0.85s cubic-bezier(0.22, 1, 0.36, 1) backwards',
        'dc-pop': 'dc-pop 0.6s cubic-bezier(0.34, 1.5, 0.5, 1) backwards',
        'dc-scale': 'dc-scale 1s cubic-bezier(0.22, 1, 0.36, 1) backwards',
        'dc-ken': 'dc-ken 16s ease-out backwards',
        /* 🆕 v5.1b: float-bob 通用缓慢漂浮 */
        'float-bob': 'float-bob 3s ease-in-out infinite',
      },
    },
  },
  plugins: [],
}