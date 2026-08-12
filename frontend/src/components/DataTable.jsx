import { useState, useMemo } from 'react'

// DataTable — 数据表格：排名列表 + 可排序列 + 数据驱动
// 原 Vue 具名 slot `cell-${col.key}` 用 cellRender(col, row) 函数代替
export default function DataTable({
  columns = [], // [{ key, label, sortable?, width?, format? }]
  rows = [],
  loading = false,
  emptyText = '暂无数据',
  clickable = false,
  pageSize = 999,
  cellRender,
  onRowClick,
  onSortChange,
  onPageChange,
}) {
  const [sortKey, setSortKey] = useState('')
  const [sortDir, setSortDir] = useState('desc')
  const [page, setPage] = useState(1)

  const sortedRows = useMemo(() => {
    const list = [...rows]
    if (sortKey) {
      list.sort((a, b) => {
        const va = a[sortKey]
        const vb = b[sortKey]
        const cmp = typeof va === 'number' ? va - vb : String(va).localeCompare(String(vb))
        return sortDir === 'asc' ? cmp : -cmp
      })
    }
    return list
  }, [rows, sortKey, sortDir])

  const totalCount = rows.length
  const totalPages = Math.ceil(totalCount / pageSize) || 1

  function toggleSort(key) {
    let dir = sortDir
    if (sortKey === key) {
      dir = sortDir === 'asc' ? 'desc' : 'asc'
    } else {
      setSortKey(key)
      dir = 'desc'
    }
    setSortDir(dir)
    setPage(1)
    onSortChange?.({ key, dir })
  }

  function changePage(p) {
    const clamped = Math.max(1, Math.min(p, totalPages))
    setPage(clamped)
    onPageChange?.(clamped)
  }

  function rankBadge(i) {
    return i === 0 ? 'bg-amber-400' : i === 1 ? 'bg-gray-400' : 'bg-orange-600'
  }

  function formatNum(n) {
    if (n == null) return '-'
    return n > 9999 ? `${(n / 10000).toFixed(1)}万` : Number(n).toLocaleString()
  }

  function defaultCell(col, row, i) {
    if (col.key === 'rank') {
      return i < 3 ? (
        <span className="inline-flex items-center gap-1">
          <span
            className={`w-5 h-5 rounded-full flex items-center justify-center text-[10px] font-bold text-white ${rankBadge(i)}`}
          >
            {i + 1}
          </span>
        </span>
      ) : (
        <span className="text-text-tertiary font-mono">{i + 1}</span>
      )
    }
    if (col.format === 'number') {
      return <span>{formatNum(row[col.key])}</span>
    }
    return <span className="text-text-primary">{row[col.key]}</span>
  }

  return (
    <div className="data-table">
      {/* 加载态 */}
      {loading && (
        <div className="space-y-2">
          {[1, 2, 3].map((i) => (
            <div key={i} className="h-8 bg-gray-100 dark:bg-gray-700 rounded-lg animate-pulse" />
          ))}
        </div>
      )}

      {/* 空状态 */}
      {!loading && rows.length === 0 && (
        <div className="text-center py-8">
          <p className="text-sm text-text-tertiary">{emptyText}</p>
        </div>
      )}

      {/* 表格 */}
      {!loading && rows.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-gray-100 dark:border-gray-800">
                {columns.map((col) => (
                  <th
                    key={col.key}
                    className={`px-3 py-2 text-left font-semibold text-text-secondary whitespace-nowrap ${
                      col.sortable ? 'cursor-pointer select-none hover:text-brand' : ''
                    }`}
                    style={{ width: col.width }}
                    onClick={() => col.sortable && toggleSort(col.key)}
                  >
                    <span className="inline-flex items-center gap-1">
                      {col.label}
                      {sortKey === col.key && (
                        <span className="text-brand text-[10px]">{sortDir === 'asc' ? '↑' : '↓'}</span>
                      )}
                    </span>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {sortedRows.map((row, i) => (
                <tr
                  key={row.id || i}
                  className={`border-b border-gray-50 dark:border-gray-800 last:border-0 hover:bg-gray-50 dark:hover:bg-gray-800 transition-colors ${
                    clickable ? 'cursor-pointer' : ''
                  }`}
                  onClick={() => clickable && onRowClick?.(row)}
                >
                  {columns.map((col) => (
                    <td key={col.key} className="px-3 py-2.5 whitespace-nowrap">
                      {cellRender ? cellRender(col, row, i) : defaultCell(col, row, i)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* 页码（超过一页时） */}
      {totalPages > 1 && (
        <div className="flex items-center justify-between mt-3 pt-2 border-t border-gray-100 dark:border-gray-800">
          <span className="text-[10px] text-text-tertiary">
            {rows.length} / {totalCount} 条
          </span>
          <div className="flex gap-1">
            <button
              className="w-7 h-7 rounded-lg text-[10px] border border-gray-200 dark:border-gray-600 text-text-secondary disabled:opacity-30 flex items-center justify-center"
              disabled={page === 1}
              onClick={() => changePage(page - 1)}
            >
              ‹
            </button>
            <span className="w-7 h-7 flex items-center justify-center text-[10px] font-medium text-text-primary">
              {page}
            </span>
            <button
              className="w-7 h-7 rounded-lg text-[10px] border border-gray-200 dark:border-gray-600 text-text-secondary disabled:opacity-30 flex items-center justify-center"
              disabled={page >= totalPages}
              onClick={() => changePage(page + 1)}
            >
              ›
            </button>
          </div>
        </div>
      )}
    </div>
  )
}
