import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { ArrowLeft, Download, RefreshCw, ShieldCheck, X } from 'lucide-react'
import api from '../api/client'
import { useAuthStore } from '../stores/authStore'

const PAGE_SIZE = 50

function fmtTs(ts) {
  if (!ts) return ''
  return new Date(ts * 1000).toLocaleString()
}

function resultPill(r) {
  return r === 'ok'
    ? 'bg-emerald-100 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300'
    : 'bg-red-100 text-red-700 dark:bg-red-950 dark:text-red-300'
}

export default function AuditPage() {
  const navigate = useNavigate()
  const { accessToken } = useAuthStore()
  const [filters, setFilters] = useState({ action: '', username: '', result: '' })
  const [offset, setOffset] = useState(0)

  const params = new URLSearchParams()
  if (filters.action) params.set('action', filters.action)
  if (filters.username) params.set('username', filters.username)
  if (filters.result) params.set('result', filters.result)
  params.set('limit', PAGE_SIZE)
  params.set('offset', offset)

  const { data, isLoading, refetch } = useQuery({
    queryKey: ['audit', filters, offset],
    queryFn: () => api.get(`/audit?${params.toString()}`).then((r) => r.data),
  })

  const exportUrl = () => {
    const p = new URLSearchParams()
    if (filters.action) p.set('action', filters.action)
    if (filters.username) p.set('username', filters.username)
    if (filters.result) p.set('result', filters.result)
    p.set('format', 'csv')
    return `/api/audit/export?${p.toString()}`
  }

  const downloadCsv = async () => {
    // Use fetch so we can attach the Authorization header
    const r = await fetch(exportUrl(), { headers: { Authorization: `Bearer ${accessToken}` } })
    const blob = await r.blob()
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url; a.download = 'audit.csv'; a.click()
    URL.revokeObjectURL(url)
  }

  const rows = data?.rows ?? []
  const total = data?.total ?? 0
  const inputCls = 'px-2 py-1 text-xs rounded border border-slate-300 dark:border-slate-600 bg-white dark:bg-slate-800 text-slate-700 dark:text-slate-200 placeholder-slate-400 focus:outline-none focus:ring-1 focus:ring-blue-500'

  return (
    <div className="min-h-screen bg-slate-50 dark:bg-slate-950">
      <header className="bg-white dark:bg-slate-900 border-b border-slate-200 dark:border-slate-700 px-4 py-3 flex items-center justify-between sticky top-0 z-10">
        <div className="flex items-center gap-3">
          <button onClick={() => navigate('/settings')} className="text-slate-500 dark:text-slate-400 hover:text-slate-800 dark:hover:text-slate-100 flex items-center gap-1.5 text-sm">
            <ArrowLeft size={15} /> Back
          </button>
          <span className="text-slate-300 dark:text-slate-600">|</span>
          <span className="font-semibold text-slate-800 dark:text-slate-100 text-lg flex items-center gap-2">
            <ShieldCheck size={17} /> Audit log
          </span>
        </div>
        <div className="flex items-center gap-2">
          <button onClick={refetch} className="p-2 rounded text-slate-500 dark:text-slate-400 hover:text-slate-800 dark:hover:text-slate-100 hover:bg-slate-100 dark:hover:bg-slate-800" title="Refresh">
            <RefreshCw size={15} />
          </button>
          <button onClick={downloadCsv} className="flex items-center gap-1.5 px-3 py-1.5 text-xs rounded-lg bg-blue-600 hover:bg-blue-700 text-white font-medium">
            <Download size={13} /> Export CSV
          </button>
        </div>
      </header>

      <main className="max-w-6xl mx-auto px-4 py-6">
        <div className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-700 overflow-hidden">
          <div className="px-4 py-3 border-b border-slate-100 dark:border-slate-800 flex flex-wrap items-center gap-2">
            <input className={inputCls} placeholder="action (e.g. files.upload)"
                   value={filters.action} onChange={(e) => { setFilters({ ...filters, action: e.target.value }); setOffset(0) }} />
            <input className={inputCls} placeholder="username"
                   value={filters.username} onChange={(e) => { setFilters({ ...filters, username: e.target.value }); setOffset(0) }} />
            <select className={inputCls} value={filters.result}
                    onChange={(e) => { setFilters({ ...filters, result: e.target.value }); setOffset(0) }}>
              <option value="">all results</option>
              <option value="ok">ok</option>
              <option value="fail">fail</option>
            </select>
            <button onClick={() => { setFilters({ action: '', username: '', result: '' }); setOffset(0) }}
                    className="px-2 py-1 text-xs rounded text-slate-500 dark:text-slate-400 hover:text-slate-700 dark:hover:text-slate-200">
              Clear
            </button>
            <span className="ml-auto text-xs text-slate-500 dark:text-slate-400">{total} events</span>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead className="bg-slate-50 dark:bg-slate-800/50 text-slate-500 dark:text-slate-400 uppercase tracking-wide">
                <tr>
                  <th className="px-3 py-2 text-left">When</th>
                  <th className="px-3 py-2 text-left">User</th>
                  <th className="px-3 py-2 text-left">Action</th>
                  <th className="px-3 py-2 text-left">Target</th>
                  <th className="px-3 py-2 text-left">Result</th>
                  <th className="px-3 py-2 text-left">IP</th>
                  <th className="px-3 py-2 text-left">Details</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {isLoading && (
                  <tr><td colSpan={7} className="px-3 py-8 text-center text-slate-400">Loading…</td></tr>
                )}
                {!isLoading && rows.length === 0 && (
                  <tr><td colSpan={7} className="px-3 py-8 text-center text-slate-400 italic">No events</td></tr>
                )}
                {rows.map((r) => (
                  <tr key={r.id} className="hover:bg-slate-50 dark:hover:bg-slate-800/30">
                    <td className="px-3 py-1.5 whitespace-nowrap text-slate-600 dark:text-slate-400">{fmtTs(r.ts)}</td>
                    <td className="px-3 py-1.5 whitespace-nowrap text-slate-700 dark:text-slate-200">{r.username ?? <em className="text-slate-400">anon</em>}</td>
                    <td className="px-3 py-1.5 whitespace-nowrap font-mono text-slate-700 dark:text-slate-200">{r.action}</td>
                    <td className="px-3 py-1.5 text-slate-600 dark:text-slate-300 max-w-xs truncate" title={r.target_path}>{r.target_path || <span className="text-slate-400">—</span>}</td>
                    <td className="px-3 py-1.5"><span className={`px-1.5 py-0.5 rounded font-medium ${resultPill(r.result)}`}>{r.result}</span></td>
                    <td className="px-3 py-1.5 font-mono text-slate-500 dark:text-slate-400">{r.ip || '—'}</td>
                    <td className="px-3 py-1.5 font-mono text-slate-500 dark:text-slate-400 max-w-xs truncate" title={r.details ? JSON.stringify(r.details) : ''}>
                      {r.details ? JSON.stringify(r.details) : ''}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="px-4 py-2 border-t border-slate-100 dark:border-slate-800 flex items-center justify-between text-xs text-slate-500 dark:text-slate-400">
            <span>Showing {offset + 1}–{Math.min(offset + PAGE_SIZE, total)} of {total}</span>
            <div className="flex gap-1">
              <button disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
                      className="px-2 py-1 rounded disabled:opacity-30 hover:bg-slate-100 dark:hover:bg-slate-800">Prev</button>
              <button disabled={offset + PAGE_SIZE >= total} onClick={() => setOffset(offset + PAGE_SIZE)}
                      className="px-2 py-1 rounded disabled:opacity-30 hover:bg-slate-100 dark:hover:bg-slate-800">Next</button>
            </div>
          </div>
        </div>
      </main>
    </div>
  )
}
