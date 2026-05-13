import { useState } from 'react'
import { Link as LinkIcon, Copy, Check, X } from 'lucide-react'
import api from '../api/client'

const TTL_OPTIONS = [
  { label: '1 hour', s: 3600 },
  { label: '1 day', s: 86400 },
  { label: '7 days', s: 604800 },
  { label: '30 days', s: 2592000 },
  { label: 'No expiry', s: null },
]

export default function CreateLinkModal({ file, shareId, onClose }) {
  const [permission, setPermission] = useState(file.is_dir ? 'read' : 'read')
  const [password, setPassword] = useState('')
  const [maxUses, setMaxUses] = useState('')
  const [ttl, setTtl] = useState(TTL_OPTIONS[2].s)
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const [copied, setCopied] = useState(false)
  const [loading, setLoading] = useState(false)

  const submit = async (e) => {
    e.preventDefault()
    setLoading(true); setError('')
    try {
      const body = {
        target_path: file.path,
        permission,
        password: password || null,
        expires_in_seconds: ttl,
        max_uses: maxUses ? Number(maxUses) : null,
        share_id: shareId ?? null,
      }
      const { data } = await api.post('/links', body)
      const full = `${window.location.origin}${data.url_path}`
      setResult({ ...data, full })
    } catch (err) {
      setError(err.response?.data?.detail || 'Failed to create link')
    } finally {
      setLoading(false)
    }
  }

  const copyUrl = () => {
    if (!result) return
    navigator.clipboard.writeText(result.full)
    setCopied(true); setTimeout(() => setCopied(false), 2000)
  }

  const inputCls = 'w-full px-2 py-1 text-sm rounded border border-slate-300 dark:border-slate-600 bg-white dark:bg-slate-800 text-slate-700 dark:text-slate-200 placeholder-slate-400 focus:outline-none focus:ring-1 focus:ring-blue-500'

  return (
    <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50 p-4" onClick={onClose}>
      <div className="bg-white dark:bg-slate-900 rounded-xl shadow-xl w-full max-w-md overflow-hidden" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between px-4 py-3 border-b border-slate-100 dark:border-slate-800">
          <span className="font-medium text-slate-800 dark:text-slate-100 text-sm flex items-center gap-2">
            <LinkIcon size={15} /> Public link — {file.name}
          </span>
          <button onClick={onClose} className="text-slate-400 hover:text-slate-600 dark:hover:text-slate-200"><X size={16} /></button>
        </div>

        {result ? (
          <div className="p-4 space-y-3">
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Anyone with this link {result.permission === 'upload' ? 'can upload files to' : 'can download'} <strong>{file.name}</strong>.
              {result.password_set && ' Password is required.'}
            </p>
            <div className="flex items-center gap-2">
              <code className="flex-1 bg-slate-100 dark:bg-slate-800 text-slate-800 dark:text-slate-200 font-mono text-xs px-2 py-2 rounded break-all">
                {result.full}
              </code>
              <button onClick={copyUrl} className="p-2 rounded bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 text-slate-600 dark:text-slate-300 shrink-0">
                {copied ? <Check size={14} /> : <Copy size={14} />}
              </button>
            </div>
            <button onClick={onClose} className="w-full py-2 text-sm rounded bg-blue-600 hover:bg-blue-700 text-white font-medium">Done</button>
          </div>
        ) : (
          <form onSubmit={submit} className="p-4 space-y-3">
            <div>
              <label className="block text-xs font-medium text-slate-500 dark:text-slate-400 mb-1">Permission</label>
              <select value={permission} onChange={(e) => setPermission(e.target.value)} className={inputCls}>
                <option value="read">Read — anyone can download</option>
                {file.is_dir && <option value="upload">Upload — anyone can drop files here</option>}
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-500 dark:text-slate-400 mb-1">Expires</label>
              <select value={ttl ?? ''} onChange={(e) => setTtl(e.target.value === '' ? null : Number(e.target.value))} className={inputCls}>
                {TTL_OPTIONS.map((o) => <option key={o.label} value={o.s ?? ''}>{o.label}</option>)}
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-500 dark:text-slate-400 mb-1">Max uses (optional)</label>
              <input type="number" min="1" value={maxUses} onChange={(e) => setMaxUses(e.target.value)} placeholder="unlimited" className={inputCls} />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-500 dark:text-slate-400 mb-1">Password (optional)</label>
              <input type="text" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="leave empty for no password" className={inputCls} />
            </div>
            {error && <p className="text-xs text-red-500">{error}</p>}
            <div className="flex gap-2 pt-1">
              <button type="button" onClick={onClose} className="flex-1 py-2 text-sm rounded border border-slate-300 dark:border-slate-600 text-slate-600 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-slate-800">Cancel</button>
              <button type="submit" disabled={loading} className="flex-1 py-2 text-sm rounded bg-blue-600 hover:bg-blue-700 disabled:opacity-60 text-white font-medium">
                {loading ? 'Creating…' : 'Create link'}
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  )
}
