export default function StrategyReport({ report = null }) {
  return (
    <div className="strategy-report bg-surface-light dark:bg-surface-dark rounded-lg shadow-md p-6">
      <h3 className="font-display text-xl text-text-primary mb-4">📊 策略报告</h3>

      {report ? (
        <div className="space-y-4">
          {/* 赛道分析 */}
          {report.niche_analysis && (
            <div className="p-3 rounded-md bg-gray-50 dark:bg-gray-800">
              <h4 className="text-sm font-medium text-text-primary mb-1">赛道分析</h4>
              <p className="text-sm text-text-secondary">{report.niche_analysis}</p>
            </div>
          )}

          {/* 热点趋势 */}
          {report.hot_trends && (
            <div className="p-3 rounded-md bg-gray-50 dark:bg-gray-800">
              <h4 className="text-sm font-medium text-text-primary mb-1">热点趋势</h4>
              <div className="flex flex-wrap gap-2">
                {report.hot_trends.map((trend) => (
                  <span key={trend} className="text-xs px-2 py-1 rounded-full bg-accent/10 text-accent">
                    {trend}
                  </span>
                ))}
              </div>
            </div>
          )}

          {/* 竞品洞察 */}
          {report.competitor_insights && (
            <div className="p-3 rounded-md bg-gray-50 dark:bg-gray-800">
              <h4 className="text-sm font-medium text-text-primary mb-1">竞品洞察</h4>
              <p className="text-sm text-text-secondary">{report.competitor_insights}</p>
            </div>
          )}

          {/* 建议 */}
          {report.recommendations && (
            <div className="p-3 rounded-md bg-brand/5">
              <h4 className="text-sm font-medium text-brand mb-1">💡 建议</h4>
              <ul className="space-y-1">
                {report.recommendations.map((rec, i) => (
                  <li key={i} className="text-sm text-text-secondary">• {rec}</li>
                ))}
              </ul>
            </div>
          )}
        </div>
      ) : (
        /* 空状态 */
        <div className="text-center py-8">
          <p className="text-text-tertiary text-sm">策略报告生成中...</p>
        </div>
      )}
    </div>
  )
}
