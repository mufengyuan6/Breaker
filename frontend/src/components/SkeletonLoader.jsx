export default function SkeletonLoader({ variant = 'text', width = '', height = '' }) {
  const base = 'bg-gray-200 dark:bg-gray-700 animate-skeleton'
  const variants = {
    text: `${base} h-4 rounded`,
    title: `${base} h-6 rounded w-3/4`,
    card: `${base} h-48 rounded-lg`,
    circle: `${base} h-10 w-10 rounded-full`,
    button: `${base} h-10 rounded-md`,
  }
  const cls = variants[variant] || variants.text
  return <div className={`skeleton rounded-lg ${cls} ${width} ${height}`} />
}
