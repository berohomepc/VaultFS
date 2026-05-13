import { useState, useCallback } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  LogOut, FolderPlus, Search, X, Settings,
  Plus, UserPlus, Copy, Check, HardDrive, Users, Trash2,
} from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import api from '../api/client'
import { useAuthStore } from '../stores/authStore'
import Breadcrumbs from '../components/Breadcrumbs'
import FileList from '../components/FileList'
import UploadZone from '../components/UploadZone'
import TrashView from '../components/TrashView'

// ── share action helpers ──────────────────────────────────────────────────────

const fetchShares = () => api.get('/shares').then((r) => r.data)

function NewShareModal({ onClose, onCreated }) {
  const [name, setName] = useState('')
  const [result, setResult] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [copied, setCopied] = useState(false)

  const handleSubmit = async (e) => {
    e.preventDefault()
    setLoading(true)
    setError('')
    try {
      const { data } = await api.post('/shares', { name: name.trim() })
      setResult(data)
      onCreated?.()
    } catch (err) {
      setError(err.response?.data?.detail || 'Failed to create share')
    } finally {
      setLoading(false)
    }
  }

  const copyCode = () => {
    navigator.clipboard.writeText(result.invite_code)
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }

  const inputCls = 'w-full px-3 py-2 border border-slate-300 dark:border-slate-600 rounded-lg text-sm bg-white dark:bg-slate-800 text-slate-800 dark:text-slate-100 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-blue-500'

  return (
    <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50 p-4" onClick={onClose}>
      <div className="bg-white dark:bg-slate-900 rounded-xl shadow-xl w-full max-w-sm p-6" onClick={(e) => e.stopPropagation()}>
        <h2 className="text-lg font-semibold text-slate-800 dark:text-slate-100 mb-4">
          {result ? 'Share created' : 'New shared space'}
        </h2>

        {result ? (
          <div className="space-y-4">
            <p className="text-sm text-slate-500 dark:text-slate-400">
              Share this code with others so they can join <strong>{result.name}</strong>:
            </p>
            <div className="flex items-center gap-2">
              <code className="flex-1 bg-slate-100 dark:bg-slate-800 text-slate-800 dark:text-slate-200 font-mono text-sm px-3 py-2 rounded-lg tracking-widest text-center">
                {result.invite_code}
              </code>
              <button
                onClick={copyCode}
                className="p-2 rounded-lg bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-700"
              >
                {copied ? <Check size={16} /> : <Copy size={16} />}
              </button>
            </div>
            <button onClick={onClose} className="w-full py-2 bg-blue-600 hover:bg-blue-700 text-white rounded-lg text-sm font-medium">
              Done
            </button>
          </div>
        ) : (
          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label className="block text-sm font-medium text-slate-700 dark:text-slate-300 mb-1">Name</label>
              <input
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                className={inputCls}
                placeholder="Project files, etc."
                required
                autoFocus
              />
            </div>
            {error && <p className="text-sm text-red-500">{error}</p>}
            <div className="flex gap-2">
              <button type="button" onClick={onClose} className="flex-1 py-2 border border-slate-300 dark:border-slate-600 rounded-lg text-sm text-slate-600 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-slate-800">
                Cancel
              </button>
              <button type="submit" disabled={loading} className="flex-1 py-2 bg-blue-600 hover:bg-blue-700 disabled:opacity-60 text-white rounded-lg text-sm font-medium">
                {loading ? 'Creating…' : 'Create'}
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  )
}

function JoinShareModal({ onClose, onJoined }) {
  const [code, setCode] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const handleSubmit = async (e) => {
    e.preventDefault()
    setLoading(true)
    setError('')
    try {
      await api.post('/shares/join', { invite_code: code.trim().toUpperCase() })
      onJoined?.()
      onClose()
    } catch (err) {
      setError(err.response?.data?.detail || 'Invalid or expired invite code')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50 p-4" onClick={onClose}>
      <div className="bg-white dark:bg-slate-900 rounded-xl shadow-xl w-full max-w-sm p-6" onClick={(e) => e.stopPropagation()}>
        <h2 className="text-lg font-semibold text-slate-800 dark:text-slate-100 mb-4">Join a shared space</h2>
        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="block text-sm font-medium text-slate-700 dark:text-slate-300 mb-1">Invite code</label>
            <input
              type="text"
              value={code}
              onChange={(e) => setCode(e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, ''))}
              className="w-full px-3 py-2 border border-slate-300 dark:border-slate-600 rounded-lg text-sm bg-white dark:bg-slate-800 text-slate-800 dark:text-slate-100 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-blue-500 font-mono tracking-widest text-center uppercase"
              placeholder="XXXXXXXXXXXX"
              maxLength={12}
              required
              autoFocus
            />
          </div>
          {error && <p className="text-sm text-red-500">{error}</p>}
          <div className="flex gap-2">
            <button type="button" onClick={onClose} className="flex-1 py-2 border border-slate-300 dark:border-slate-600 rounded-lg text-sm text-slate-600 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-slate-800">
              Cancel
            </button>
            <button type="submit" disabled={loading || code.length < 6} className="flex-1 py-2 bg-blue-600 hover:bg-blue-700 disabled:opacity-60 text-white rounded-lg text-sm font-medium">
              {loading ? 'Joining…' : 'Join'}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

function CopyCodeButton({ code }) {
  const [copied, setCopied] = useState(false)
  const copy = (e) => {
    e.stopPropagation()
    navigator.clipboard.writeText(code)
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }
  return (
    <button
      onClick={copy}
      className="ml-auto shrink-0 p-1 rounded text-slate-400 hover:text-slate-700 dark:hover:text-slate-200"
      title={`Copy invite code: ${code}`}
    >
      {copied ? <Check size={12} /> : <Copy size={12} />}
    </button>
  )
}

// ── main page ─────────────────────────────────────────────────────────────────

export default function FileBrowserPage() {
  const { username, userId, logout } = useAuthStore()
  const navigate = useNavigate()
  const queryClient = useQueryClient()

  const [activeShare, setActiveShare] = useState(null)
  const [showTrash, setShowTrash] = useState(false)
  const [currentPath, setCurrentPath] = useState('')
  const [searchQuery, setSearchQuery] = useState('')
  const [isSearching, setIsSearching] = useState(false)
  const [showNewShare, setShowNewShare] = useState(false)
  const [showJoinShare, setShowJoinShare] = useState(false)

  const sharesQuery = useQuery({ queryKey: ['shares', userId], queryFn: fetchShares })

  const shareId = activeShare?.id ?? null

  const filesQuery = useQuery({
    queryKey: ['files', userId, currentPath, shareId],
    queryFn: () =>
      api.get(`/files/list?path=${encodeURIComponent(currentPath)}${shareId ? `&share_id=${shareId}` : ''}`).then((r) => r.data),
    enabled: !isSearching,
  })

  const searchResult = useQuery({
    queryKey: ['search', userId, searchQuery, currentPath, shareId],
    queryFn: () =>
      api.get(`/files/search?q=${encodeURIComponent(searchQuery)}&path=${encodeURIComponent(currentPath)}${shareId ? `&share_id=${shareId}` : ''}`).then((r) => r.data),
    enabled: isSearching && searchQuery.length > 1,
  })

  const refetch = useCallback(() => filesQuery.refetch(), [filesQuery])

  const handleSearch = (e) => {
    const q = e.target.value
    setSearchQuery(q)
    setIsSearching(q.length > 0)
  }

  const clearSearch = () => { setSearchQuery(''); setIsSearching(false) }

  const handleLogout = async () => {
    const rt = useAuthStore.getState().refreshToken
    if (rt) {
      try { await api.post('/auth/logout', { refresh_token: rt }) } catch {}
    }
    queryClient.clear()
    logout()
    navigate('/login')
  }

  const handleMkdir = async () => {
    const name = prompt('Folder name:')
    if (!name) return
    const path = currentPath ? `${currentPath}/${name}` : name
    await api.post(`/files/mkdir?path=${encodeURIComponent(path)}${shareId ? `&share_id=${shareId}` : ''}`)
    filesQuery.refetch()
  }

  const switchSpace = (share) => {
    setActiveShare(share)
    setShowTrash(false)
    setCurrentPath('')
    setSearchQuery('')
    setIsSearching(false)
  }

  const openTrash = () => {
    setShowTrash(true)
    setActiveShare(null)
    setCurrentPath('')
    setSearchQuery('')
    setIsSearching(false)
  }

  const files = isSearching ? (searchResult.data ?? []) : (filesQuery.data ?? [])
  const isLoading = isSearching ? searchResult.isLoading : filesQuery.isLoading
  const loadError = isSearching ? searchResult.error : filesQuery.error

  const allShares = sharesQuery.data ?? []

  const sidebarItemCls = (active) =>
    `w-full flex items-center gap-2 px-3 py-2 rounded-lg text-sm font-medium transition-colors ${
      active
        ? 'bg-blue-50 dark:bg-blue-950/50 text-blue-700 dark:text-blue-400'
        : 'text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800'
    }`

  return (
    <div className="min-h-screen bg-slate-50 dark:bg-slate-950 flex flex-col">
      {/* Header */}
      <header className="bg-white dark:bg-slate-900 border-b border-slate-200 dark:border-slate-700 px-4 py-3 flex items-center justify-between sticky top-0 z-10">
        <span className="font-semibold text-slate-800 dark:text-slate-100 text-lg shrink-0">VaultFS</span>

        <div className="flex-1 max-w-md mx-4 relative">
          <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
          <input
            type="text"
            placeholder="Search files and content…"
            value={searchQuery}
            onChange={handleSearch}
            className="w-full pl-9 pr-8 py-1.5 text-sm border border-slate-300 dark:border-slate-600 rounded-lg bg-white dark:bg-slate-800 text-slate-800 dark:text-slate-100 placeholder-slate-400 dark:placeholder-slate-500 focus:outline-none focus:ring-2 focus:ring-blue-500"
          />
          {isSearching && (
            <button onClick={clearSearch} className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600 dark:hover:text-slate-200">
              <X size={14} />
            </button>
          )}
        </div>

        <div className="flex items-center gap-1 shrink-0">
          <span className="text-sm text-slate-500 dark:text-slate-400 hidden sm:block mr-2">{username}</span>
          <button onClick={() => navigate('/settings')} className="p-2 rounded-lg text-slate-500 dark:text-slate-400 hover:text-slate-800 dark:hover:text-slate-100 hover:bg-slate-100 dark:hover:bg-slate-800" title="Settings">
            <Settings size={16} />
          </button>
          <button onClick={handleLogout} className="p-2 rounded-lg text-slate-500 dark:text-slate-400 hover:text-slate-800 dark:hover:text-slate-100 hover:bg-slate-100 dark:hover:bg-slate-800" title="Sign out">
            <LogOut size={16} />
          </button>
        </div>
      </header>

      <div className="flex flex-1 overflow-hidden">
        {/* Sidebar */}
        <aside className="hidden md:flex flex-col w-56 shrink-0 bg-white dark:bg-slate-900 border-r border-slate-200 dark:border-slate-700 p-3 gap-1 overflow-y-auto">
          <button onClick={() => switchSpace(null)} className={sidebarItemCls(!activeShare && !showTrash)}>
            <HardDrive size={15} />
            My Files
          </button>

          {/* Shared spaces */}
          <div className="mt-3">
            <div className="px-3 mb-1 flex items-center justify-between">
              <span className="text-xs font-semibold text-slate-400 dark:text-slate-500 uppercase tracking-wide">Shared</span>
              <div className="flex gap-1">
                <button
                  onClick={() => setShowNewShare(true)}
                  className="p-0.5 rounded text-slate-400 hover:text-blue-600 dark:hover:text-blue-400"
                  title="New shared space"
                >
                  <Plus size={13} />
                </button>
                <button
                  onClick={() => setShowJoinShare(true)}
                  className="p-0.5 rounded text-slate-400 hover:text-blue-600 dark:hover:text-blue-400"
                  title="Join shared space"
                >
                  <UserPlus size={13} />
                </button>
              </div>
            </div>

            {sharesQuery.isLoading && (
              <p className="px-3 text-xs text-slate-400 dark:text-slate-500">Loading…</p>
            )}

            {!sharesQuery.isLoading && allShares.length === 0 && (
              <p className="px-3 text-xs text-slate-400 dark:text-slate-500 italic">No shared spaces yet</p>
            )}

            <div className="space-y-0.5 mb-1">
              {allShares.map((share) => (
                <button
                  key={share.id}
                  onClick={() => switchSpace(share)}
                  className={sidebarItemCls(activeShare?.id === share.id)}
                >
                  <Users size={14} className="shrink-0" />
                  <span className="flex-1 text-left truncate">{share.name}</span>
                  {share.role && (
                    <span className="text-[10px] uppercase tracking-wide text-slate-400 dark:text-slate-500 shrink-0">
                      {share.role}
                    </span>
                  )}
                  {share.is_owner && <CopyCodeButton code={share.invite_code} />}
                </button>
              ))}
            </div>
          </div>

          <div className="mt-auto pt-2 border-t border-slate-100 dark:border-slate-800">
            <button onClick={openTrash} className={sidebarItemCls(showTrash)}>
              <Trash2 size={15} />
              Trash
            </button>
          </div>
        </aside>

        {/* Main content */}
        <main className="flex-1 px-4 py-6 space-y-4 overflow-auto">
          {showTrash && <TrashView userId={userId} />}

          {!showTrash && <>
          {/* Breadcrumbs + actions */}
          <div className="flex items-center justify-between flex-wrap gap-2">
            <div className="flex items-center gap-2 min-w-0">
              {activeShare && (
                <span className="text-sm font-medium text-blue-600 dark:text-blue-400 shrink-0">
                  {activeShare.name}
                  {activeShare.is_owner
                    ? <span className="ml-1 text-xs text-slate-400 dark:text-slate-500 font-normal">(owner)</span>
                    : <span className="ml-1 text-xs text-slate-400 dark:text-slate-500 font-normal">(shared)</span>
                  }
                </span>
              )}
              {activeShare && currentPath && <span className="text-slate-300 dark:text-slate-600">/</span>}
              <Breadcrumbs path={currentPath} onNavigate={setCurrentPath} />
            </div>
            {!isSearching && (
              <button
                onClick={handleMkdir}
                className="flex items-center gap-1.5 text-sm text-slate-600 dark:text-slate-400 hover:text-blue-600 dark:hover:text-blue-400"
              >
                <FolderPlus size={15} />
                New folder
              </button>
            )}
          </div>

          {!isSearching && (
            <UploadZone currentPath={currentPath} shareId={shareId} onUploaded={refetch} />
          )}

          {/* File list */}
          <div className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-700 overflow-hidden">
            <div className="flex items-center gap-3 px-4 py-2 border-b border-slate-100 dark:border-slate-800 bg-slate-50 dark:bg-slate-800/50 text-xs font-medium text-slate-500 dark:text-slate-400 uppercase tracking-wide">
              <span className="shrink-0 w-[18px]" />
              <span className="flex-1">Name</span>
              {isSearching && <span className="hidden md:block w-48">Snippet</span>}
              <span className="hidden sm:block w-20 text-right">Size</span>
              <span className="hidden md:block w-28 text-right">Modified</span>
            </div>

            {isLoading && <div className="py-12 text-center text-slate-400 dark:text-slate-500 text-sm">Loading…</div>}
            {loadError && <div className="py-12 text-center text-red-400 text-sm">Failed to load: {loadError.message}</div>}
            {!isLoading && !loadError && (
              <FileList
                files={files}
                shareId={shareId}
                isOwner={activeShare?.is_owner}
                onNavigate={setCurrentPath}
                onDeleted={refetch}
                searchMode={isSearching}
              />
            )}
          </div>
          </>}
        </main>
      </div>

      {showNewShare && (
        <NewShareModal
          onClose={() => setShowNewShare(false)}
          onCreated={() => queryClient.invalidateQueries({ queryKey: ['shares'] })}
        />
      )}
      {showJoinShare && (
        <JoinShareModal
          onClose={() => setShowJoinShare(false)}
          onJoined={() => queryClient.invalidateQueries({ queryKey: ['shares'] })}
        />
      )}
    </div>
  )
}
