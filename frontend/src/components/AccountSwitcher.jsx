// AccountSwitcher — 多账号切换（Screen5）
export default function AccountSwitcher({ accounts = [], activeId = '', onSwitch, onAddAccount }) {
  return (
    <div className="account-switcher">
      <div className="flex items-center justify-between mb-2">
        <h3 className="text-xs font-semibold text-text-primary">我的账号</h3>
        <button className="text-[10px] text-brand font-medium hover:underline" onClick={onAddAccount}>+ 新建</button>
      </div>

      {/* Account list */}
      <div className="flex gap-2 overflow-x-auto pb-1">
        {accounts.length === 0 && (
          <div className="text-center py-4 w-full">
            <p className="text-xs text-text-tertiary">暂无账号</p>
            <button className="mt-2 text-xs text-brand font-medium hover:underline" onClick={onAddAccount}>新建第一个账号</button>
          </div>
        )}

        {accounts.map((acct) => (
          <button
            key={acct.id}
            className={`flex-shrink-0 px-4 py-3 rounded-xl text-left transition-all min-w-[140px] ${
              acct.id === activeId
                ? 'bg-brand text-white shadow-md shadow-brand/20'
                : 'bg-surface text-text-secondary hover:text-text-primary border border-gray-200 dark:border-gray-700'
            }`}
            onClick={() => onSwitch(acct.id)}
          >
            <div className="text-sm font-bold line-clamp-1">{acct.name}</div>
            <div className="text-[10px] opacity-70 mt-0.5">{acct.platform || '未绑定'}</div>
            <div className="text-[10px] opacity-50 mt-0.5">{acct.lastActive || ''}</div>
          </button>
        ))}
      </div>
    </div>
  )
}
