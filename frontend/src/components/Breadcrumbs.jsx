export default function Breadcrumbs({ path, onNavigate }) {
  const parts = path ? path.split('/').filter(Boolean) : []

  return (
    <nav className="flex items-center gap-1 text-sm text-slate-600 dark:text-slate-400 flex-wrap">
      <button
        onClick={() => onNavigate('')}
        className="hover:text-blue-600 dark:hover:text-blue-400 font-medium"
      >
        Home
      </button>
      {parts.map((part, i) => {
        const partPath = parts.slice(0, i + 1).join('/')
        const isLast = i === parts.length - 1
        return (
          <span key={partPath} className="flex items-center gap-1">
            <span className="text-slate-400 dark:text-slate-600">/</span>
            {isLast ? (
              <span className="text-slate-800 dark:text-slate-200 font-medium">{part}</span>
            ) : (
              <button
                onClick={() => onNavigate(partPath)}
                className="hover:text-blue-600 dark:hover:text-blue-400"
              >
                {part}
              </button>
            )}
          </span>
        )
      })}
    </nav>
  )
}
