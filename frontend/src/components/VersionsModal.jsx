import { useQuery, useQueryClient, useMutation } from '@tanstack/react-query'
import { History, RotateCcw, X } from 'lucide-react'
import api from '../api/client'

function fmtSize(b) {
  if (b == null) return '—'
  if (b < 1024) return `${b} B`
  if (b < 1024 ** 2) return `${(b / 1024).toFixed(1)} KB`
  return `${(b / 1024 ** 2).toFixed(1)} MB`
}
function fmtTs(ts) { return ts ? new Date(ts * 1000).toLocaleString() : '—' }

export default function VersionsModal({ file, shareId, onClose, onReverted }) {
  const qc = useQueryClient()
  const params = `path=${encodeURIComponent(file.path)}${shareId ? `&share_id=${shareId}` : ''}`

  const { data: versions = [], isLoading } = useQuery({
    queryKey: ['versions', file.path, shareId],
    queryFn: () => api.get(`/files/versions?${params}`).then((r) => r.data),
  })

  const revert = useMutation({
    mutationFn: (id) => api.post(`/files/revert?${params}&version_id=${id}`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['versions', file.path, shareId] })
      qc.invalidateQueries({ queryKey: ['files'] })
      onReverted?.()
    },
  })

  return (
    <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50 p-4" onClick={onClose}>
      <div className="bg-white dark:bg-slate-900 rounded-xl shadow-xl w-full max-w-lg overflow-hidden" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between px-4 py-3 border-b border-slate-100 dark:border-slate-800">
          <span className="font-medium text-slate-800 dark:text-slate-100 text-sm flex items-center gap-2">
            <History size={15} /> Version history — {file.name}
          </span>
          <button onClick={onClose} className="text-slate-400 hover:text-slate-600 dark:hover:text-slate-200">
            <X size={16} />
          </button>
        </div>
        <div className="max-h-[60vh] overflow-y-auto">
          {isLoading && <div className="p-6 text-center text-sm text-slate-400">Loading…</div>}
          {!isLoading && versions.length === 0 && (
            <div className="p-6 text-center text-sm text-slate-400 italic">
              No previous versions. Versions are saved automatically when a file is overwritten.
            </div>
          )}
          {versions.map((v) => (
            <div key={v.id} className="flex items-center gap-3 px-4 py-2.5 border-b border-slate-100 dark:border-slate-800 last:border-0">
              <div className="flex-1 min-w-0">
                <p className="text-sm text-slate-700 dark:text-slate-200">{fmtTs(v.created_at)}</p>
                <p className="text-xs text-slate-400 dark:text-slate-500">{fmtSize(v.size)} · {v.mime_type || 'unknown type'}</p>
              </div>
              <button
                onClick={() => revert.mutate(v.id)}
                disabled={revert.isPending}
                className="flex items-center gap-1 px-3 py-1 text-xs rounded bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white"
                title="Replace current file with this version"
              >
                <RotateCcw size={12} /> Restore
              </button>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
