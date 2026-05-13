import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Folder, File, FileText, Film, Music, Image,
  RotateCcw, Trash2, AlertTriangle,
} from 'lucide-react'
import api from '../api/client'

const ICON_MAP = [
  [/^image\//, Image],
  [/^video\//, Film],
  [/^audio\//, Music],
  [/^text\//, FileText],
  [/application\/json/, FileText],
]

function fileIcon(mime, isDir) {
  if (isDir) return Folder
  if (!mime) return File
  const match = ICON_MAP.find(([re]) => re.test(mime))
  return match ? match[1] : File
}

function formatSize(bytes) {
  if (bytes == null) return '—'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 ** 2) return `${(bytes / 1024).toFixed(1)} KB`
  if (bytes < 1024 ** 3) return `${(bytes / 1024 ** 2).toFixed(1)} MB`
  return `${(bytes / 1024 ** 3).toFixed(2)} GB`
}

function formatDate(ts) {
  if (!ts) return '—'
  return new Date(ts * 1000).toLocaleDateString(undefined, {
    year: 'numeric', month: 'short', day: 'numeric',
  })
}

export default function TrashView({ userId }) {
  const qc = useQueryClient()
  const [error, setError] = useState('')
  const [emptying, setEmptying] = useState(false)
  const [acting, setActing] = useState(null) // trash_id being acted on

  const trashQuery = useQuery({
    queryKey: ['trash', userId],
    queryFn: () => api.get('/files/trash').then((r) => r.data),
  })

  const items = trashQuery.data ?? []

  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ['trash', userId] })
    qc.invalidateQueries({ queryKey: ['files'] })
  }

  const restore = async (item) => {
    setActing(item.id)
    setError('')
    try {
      await api.post(`/files/trash/${item.id}/restore`)
      invalidate()
    } catch (err) {
      setError(err.response?.data?.detail || 'Failed to restore item')
    } finally {
      setActing(null)
    }
  }

  const deletePermanent = async (item) => {
    if (!confirm(`Permanently delete "${item.name}"? This cannot be undone.`)) return
    setActing(item.id)
    setError('')
    try {
      await api.delete(`/files/trash/${item.id}`)
      invalidate()
    } catch (err) {
      setError(err.response?.data?.detail || 'Failed to delete item')
    } finally {
      setActing(null)
    }
  }

  const emptyTrash = async () => {
    if (!confirm(`Permanently delete all ${items.length} items? This cannot be undone.`)) return
    setEmptying(true)
    setError('')
    try {
      await api.delete('/files/trash')
      invalidate()
    } catch (err) {
      setError(err.response?.data?.detail || 'Failed to empty trash')
    } finally {
      setEmptying(false)
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between flex-wrap gap-2">
        <div className="flex items-center gap-2">
          <Trash2 size={15} className="text-slate-400" />
          <span className="text-sm font-medium text-slate-700 dark:text-slate-200">Trash</span>
          {items.length > 0 && (
            <span className="text-xs text-slate-400 dark:text-slate-500">
              {items.length} item{items.length !== 1 ? 's' : ''}
            </span>
          )}
        </div>
        {items.length > 0 && (
          <button
            onClick={emptyTrash}
            disabled={emptying}
            className="flex items-center gap-1.5 text-sm text-red-500 hover:text-red-700 dark:hover:text-red-400 disabled:opacity-60"
          >
            <Trash2 size={14} />
            {emptying ? 'Emptying…' : 'Empty trash'}
          </button>
        )}
      </div>

      {error && (
        <div className="flex items-center gap-2 text-sm text-red-500 bg-red-50 dark:bg-red-950/30 rounded-lg px-3 py-2">
          <AlertTriangle size={14} className="shrink-0" />
          {error}
        </div>
      )}

      <div className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-700 overflow-hidden">
        {trashQuery.isLoading && (
          <div className="py-12 text-center text-slate-400 dark:text-slate-500 text-sm">Loading…</div>
        )}
        {!trashQuery.isLoading && items.length === 0 && (
          <div className="py-16 text-center text-slate-400 dark:text-slate-500 text-sm">Trash is empty</div>
        )}

        {items.length > 0 && (
          <>
            <div className="flex items-center gap-3 px-4 py-2 border-b border-slate-100 dark:border-slate-800 bg-slate-50 dark:bg-slate-800/50 text-xs font-medium text-slate-500 dark:text-slate-400 uppercase tracking-wide">
              <span className="shrink-0 w-[18px]" />
              <span className="flex-1">Name</span>
              <span className="hidden md:block w-48 truncate">Original path</span>
              <span className="hidden sm:block w-20 text-right">Size</span>
              <span className="hidden md:block w-28 text-right">Deleted</span>
            </div>
            <div className="divide-y divide-slate-100 dark:divide-slate-800">
              {items.map((item) => {
                const Icon = fileIcon(item.mime_type, item.is_dir)
                const busy = acting === item.id

                return (
                  <div
                    key={item.id}
                    className="relative flex items-center gap-3 px-4 py-3 hover:bg-slate-50 dark:hover:bg-slate-800/50 group"
                  >
                    <Icon
                      size={18}
                      className={item.is_dir ? 'text-blue-400 shrink-0' : 'text-slate-400 dark:text-slate-500 shrink-0'}
                    />
                    <div className="flex-1 min-w-0">
                      <p className="text-sm font-medium text-slate-700 dark:text-slate-200 truncate">
                        {item.name}
                      </p>
                    </div>
                    <span className="hidden md:block text-xs text-slate-400 dark:text-slate-500 w-48 truncate" title={item.original_path}>
                      {item.original_path}
                    </span>
                    <span className="hidden sm:block text-xs text-slate-400 dark:text-slate-500 w-20 text-right">
                      {formatSize(item.size)}
                    </span>
                    <span className="hidden md:block text-xs text-slate-400 dark:text-slate-500 w-28 text-right">
                      {formatDate(item.trashed_at)}
                    </span>

                    <div className="absolute right-3 inset-y-0 flex items-center opacity-0 group-hover:opacity-100 transition-opacity z-10">
                      <div className="flex items-center gap-0.5 bg-white dark:bg-slate-900 rounded-lg border border-slate-100 dark:border-slate-700 shadow-sm px-1">
                        <button
                          onClick={() => restore(item)}
                          disabled={busy}
                          className="p-1.5 rounded hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-500 dark:text-slate-400 hover:text-blue-600 dark:hover:text-blue-400 disabled:opacity-40"
                          title="Restore"
                        >
                          <RotateCcw size={14} />
                        </button>
                        <button
                          onClick={() => deletePermanent(item)}
                          disabled={busy}
                          className="p-1.5 rounded hover:bg-red-50 dark:hover:bg-red-950 text-slate-500 dark:text-slate-400 hover:text-red-500 disabled:opacity-40"
                          title="Delete permanently"
                        >
                          <Trash2 size={14} />
                        </button>
                      </div>
                    </div>
                  </div>
                )
              })}
            </div>
          </>
        )}
      </div>

      {items.length > 0 && (
        <p className="text-xs text-slate-400 dark:text-slate-500 flex items-center gap-1.5">
          <AlertTriangle size={12} className="shrink-0" />
          Items in trash are not counted toward storage quota.
        </p>
      )}
    </div>
  )
}
