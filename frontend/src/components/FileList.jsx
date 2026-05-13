import { useState, useRef, useEffect } from 'react'
import {
  Folder, File, FileText, Film, Music, Image,
  Download, Trash2, Eye, ChevronRight, Pencil, Check, X, Shield, Copy as CopyIcon, History, Link as LinkIcon,
} from 'lucide-react'
import api from '../api/client'
import { registry } from '../extensions/registry'
import PermissionsModal from './PermissionsModal'
import VersionsModal from './VersionsModal'
import CreateLinkModal from './CreateLinkModal'
import '../extensions/TextViewer'
import '../extensions/MediaPlayer'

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

function FileModal({ file, shareId, onClose }) {
  const ext = registry.resolve(file.mime_type)
  const Viewer = ext?.component

  return (
    <div
      className="fixed inset-0 bg-black/60 flex items-center justify-center z-50 p-4"
      onClick={onClose}
    >
      <div
        className="bg-white dark:bg-slate-900 rounded-xl shadow-xl w-full max-w-3xl overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between px-4 py-3 border-b border-slate-100 dark:border-slate-800">
          <span className="font-medium text-slate-800 dark:text-slate-100 text-sm truncate">{file.name}</span>
          <button
            onClick={onClose}
            className="text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 text-lg leading-none"
          >
            ×
          </button>
        </div>
        {Viewer ? (
          <Viewer file={file} shareId={shareId} />
        ) : (
          <div className="p-8 text-center text-slate-500 dark:text-slate-400 text-sm">
            No viewer available for this file type.
            <br />
            <a
              href={`/api/files/download/${file.path}${shareId ? `?share_id=${shareId}` : ''}`}
              className="text-blue-600 hover:underline mt-2 inline-block"
              download
            >
              Download instead
            </a>
          </div>
        )}
      </div>
    </div>
  )
}

export default function FileList({ files, shareId, isOwner, onNavigate, onDeleted, searchMode = false }) {
  const [preview, setPreview] = useState(null)
  const [permsFor, setPermsFor] = useState(null)
  const [versionsFor, setVersionsFor] = useState(null)
  const [linkFor, setLinkFor] = useState(null)
  const [deleting, setDeleting] = useState(null)
  const [renamingPath, setRenamingPath] = useState(null)
  const [newName, setNewName] = useState('')
  const renameInputRef = useRef(null)

  const handleCopy = async (file) => {
    const dest = prompt(`Copy "${file.name}" to (relative path):`, file.path + ' copy')
    if (!dest) return
    try {
      await api.post(
        `/files/copy/${file.path}${shareId ? `?share_id=${shareId}` : ''}`,
        { destination: dest.trim() },
      )
      onDeleted?.()
    } catch (err) {
      alert(err.response?.data?.detail || 'Copy failed')
    }
  }

  useEffect(() => {
    if (renamingPath) renameInputRef.current?.select()
  }, [renamingPath])

  const startRename = (file) => {
    setRenamingPath(file.path)
    setNewName(file.name)
  }

  const cancelRename = () => { setRenamingPath(null); setNewName('') }

  const submitRename = async (file) => {
    const trimmed = newName.trim()
    if (!trimmed || trimmed === file.name) { cancelRename(); return }
    const parts = file.path.split('/')
    const parent = parts.slice(0, -1).join('/')
    const destination = parent ? `${parent}/${trimmed}` : trimmed
    try {
      await api.post(
        `/files/move/${file.path}${shareId ? `?share_id=${shareId}` : ''}`,
        { destination },
      )
      cancelRename()
      onDeleted?.()
    } catch (err) {
      alert(err.response?.data?.detail || 'Rename failed')
    }
  }

  const handleDelete = async (file) => {
    if (!confirm(`Delete "${file.name}"?`)) return
    setDeleting(file.path)
    try {
      await api.delete(`/files/delete/${file.path}${shareId ? `?share_id=${shareId}` : ''}`)
      onDeleted?.(file.path)
    } finally {
      setDeleting(null)
    }
  }

  if (!files.length) {
    return (
      <div className="py-16 text-center text-slate-400 dark:text-slate-500 text-sm">
        {searchMode ? 'No results found' : 'This folder is empty'}
      </div>
    )
  }

  return (
    <>
      <div className="divide-y divide-slate-100 dark:divide-slate-800">
        {files.map((file) => {
          const Icon = fileIcon(file.mime_type, file.is_dir)
          const canPreview = !file.is_dir && !!registry.resolve(file.mime_type)

          return (
            <div
              key={file.path}
              className="relative flex items-center gap-3 px-4 py-3 hover:bg-slate-50 dark:hover:bg-slate-800/50 group"
            >
              <Icon
                size={18}
                className={file.is_dir ? 'text-blue-400' : 'text-slate-400 dark:text-slate-500'}
              />

              {renamingPath === file.path ? (
                <form
                  className="flex-1 flex items-center gap-1 min-w-0"
                  onSubmit={(e) => { e.preventDefault(); submitRename(file) }}
                >
                  <input
                    ref={renameInputRef}
                    value={newName}
                    onChange={(e) => setNewName(e.target.value)}
                    onKeyDown={(e) => e.key === 'Escape' && cancelRename()}
                    className="flex-1 min-w-0 px-2 py-0.5 text-sm border border-blue-400 rounded bg-white dark:bg-slate-800 text-slate-800 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-500"
                  />
                  <button type="submit" className="p-1 rounded hover:bg-slate-200 dark:hover:bg-slate-700 text-green-600 dark:text-green-400" title="Save"><Check size={14} /></button>
                  <button type="button" onClick={cancelRename} className="p-1 rounded hover:bg-slate-200 dark:hover:bg-slate-700 text-slate-500" title="Cancel"><X size={14} /></button>
                </form>
              ) : (
                <button
                  className="flex-1 text-left text-sm text-slate-700 dark:text-slate-200 hover:text-blue-600 dark:hover:text-blue-400 truncate font-medium"
                  onClick={() => file.is_dir ? onNavigate(file.path) : setPreview(file)}
                >
                  {file.name}
                  {file.is_dir && <ChevronRight size={14} className="inline ml-1 text-slate-400" />}
                </button>
              )}

              {searchMode && file.snippet && (
                <span
                  className="hidden md:block text-xs text-slate-400 dark:text-slate-500 max-w-xs truncate"
                  dangerouslySetInnerHTML={{
                    // Server escapes all HTML before adding <b> tags (H-1)
                    __html: file.snippet.replace(/<(?!\/?(b)>)/gi, '&lt;'),
                  }}
                />
              )}

              <span className="hidden sm:block text-xs text-slate-400 dark:text-slate-500 w-20 text-right">
                {formatSize(file.size)}
              </span>
              <span className="hidden md:block text-xs text-slate-400 dark:text-slate-500 w-28 text-right">
                {formatDate(file.modified_at)}
              </span>

              {renamingPath !== file.path && (
                <div className="absolute right-3 inset-y-0 flex items-center opacity-0 group-hover:opacity-100 transition-opacity z-10">
                  <div className="flex items-center gap-0.5 bg-white dark:bg-slate-900 rounded-lg border border-slate-100 dark:border-slate-700 shadow-sm px-1">
                    {canPreview && (
                      <button
                        onClick={() => setPreview(file)}
                        className="p-1.5 rounded hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-500 dark:text-slate-400"
                        title="Preview"
                      >
                        <Eye size={14} />
                      </button>
                    )}
                    <a
                      href={
                        file.is_dir
                          ? `/api/files/download/${file.path}?archive=zip${shareId ? `&share_id=${shareId}` : ''}`
                          : `/api/files/download/${file.path}${shareId ? `?share_id=${shareId}` : ''}`
                      }
                      download
                      className="p-1.5 rounded hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-500 dark:text-slate-400"
                      title={file.is_dir ? 'Download as ZIP' : 'Download'}
                    >
                      <Download size={14} />
                    </a>
                    <button
                      onClick={() => handleCopy(file)}
                      className="p-1.5 rounded hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-500 dark:text-slate-400"
                      title="Copy"
                    >
                      <CopyIcon size={14} />
                    </button>
                    {!file.is_dir && (
                      <button
                        onClick={() => setVersionsFor(file)}
                        className="p-1.5 rounded hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-500 dark:text-slate-400"
                        title="Version history"
                      >
                        <History size={14} />
                      </button>
                    )}
                    <button
                      onClick={() => setLinkFor(file)}
                      className="p-1.5 rounded hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-500 dark:text-slate-400"
                      title="Public link"
                    >
                      <LinkIcon size={14} />
                    </button>
                    <button
                      onClick={() => startRename(file)}
                      className="p-1.5 rounded hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-500 dark:text-slate-400"
                      title="Rename"
                    >
                      <Pencil size={14} />
                    </button>
                    {shareId && isOwner && (
                      <button
                        onClick={() => setPermsFor(file)}
                        className="p-1.5 rounded hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-500 dark:text-slate-400"
                        title="Permissions"
                      >
                        <Shield size={14} />
                      </button>
                    )}
                    <button
                      onClick={() => handleDelete(file)}
                      disabled={deleting === file.path}
                      className="p-1.5 rounded hover:bg-red-50 dark:hover:bg-red-950 text-slate-500 dark:text-slate-400 hover:text-red-500"
                      title="Delete"
                    >
                      <Trash2 size={14} />
                    </button>
                  </div>
                </div>
              )}
            </div>
          )
        })}
      </div>

      {preview && <FileModal file={preview} shareId={shareId} onClose={() => setPreview(null)} />}
      {permsFor && (
        <PermissionsModal
          shareId={shareId}
          path={permsFor.path}
          isOwner={isOwner}
          onClose={() => setPermsFor(null)}
        />
      )}
      {versionsFor && (
        <VersionsModal
          file={versionsFor}
          shareId={shareId}
          onClose={() => setVersionsFor(null)}
          onReverted={() => onDeleted?.()}
        />
      )}
      {linkFor && (
        <CreateLinkModal
          file={linkFor}
          shareId={shareId}
          onClose={() => setLinkFor(null)}
        />
      )}
    </>
  )
}
