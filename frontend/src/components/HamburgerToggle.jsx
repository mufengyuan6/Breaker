/**
 * HamburgerToggle 通用汉堡/X 切换按钮
 * —— 从品牌 Landing 页抽出的同位旋转 + scale + 交叉淡入动画
 * 用法：<HamburgerToggle open={menuOpen} onClick={toggle} />
 * 样式依赖：main.css 中的 .hamburger-toggle / .h-icon / .is-active / .is-inactive 类
 * 不依赖 lucide：用纯 inline SVG，任意项目复制即用
 */
export default function HamburgerToggle({
  open = false,
  size = 20,
  color = 'currentColor',
  containerClass = 'w-10 h-10',
  ...rest
}) {
  return (
    <button
      type="button"
      className={`hamburger-toggle rounded-full ${containerClass}`}
      aria-label={open ? '关闭菜单' : '打开菜单'}
      aria-expanded={open}
      {...rest}
    >
      {/* Menu icon (active when closed) */}
      <svg
        className={`h-icon ${open ? 'is-inactive' : 'is-active'}`}
        width={size}
        height={size}
        viewBox="0 0 24 24"
        fill="none"
        stroke={color}
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        <line x1="3" y1="6" x2="21" y2="6" />
        <line x1="3" y1="12" x2="21" y2="12" />
        <line x1="3" y1="18" x2="21" y2="18" />
      </svg>

      {/* X icon (active when open) */}
      <svg
        className={`h-icon ${open ? 'is-active-reverse' : 'is-inactive-reverse'}`}
        width={size}
        height={size}
        viewBox="0 0 24 24"
        fill="none"
        stroke={color}
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        <line x1="18" y1="6" x2="6" y2="18" />
        <line x1="6" y1="6" x2="18" y2="18" />
      </svg>
    </button>
  )
}
