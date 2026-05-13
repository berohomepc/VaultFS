import { useNavigate } from 'react-router-dom'
import { useQuery, useQueryClient, useMutation } from '@tanstack/react-query'
import { ArrowLeft, Link as LinkIcon, Trash2, Copy, Check } from 'lucide-react'
import { useState } from 'react'
import api from '../api/client'

function fmtTs(ts) { return ts ? new Date(ts * 1000).toLocaleString() : '—' }

function CopyLinkButton({ token }) {
  const [copied, setCopied] = useState(false)
  const full = `${window.location.origin}/p/${token}`
  return (
    <button
      onClick={() => { navigator.clipboard.writeText(full); setCopied(true); setTimeout(() => setCopied(false), 2000) }}
      className="p-1 rounded text-slate-400 hover:text-slate-700 dark:hover:text-slate-200"
      title="Copy link"
    >
      {copied ? <Check size={13} /> : <Copy size={13} />}
    </button>
  )
}

export default function LinksPage() {
  const navigate = useNavigate()
  const qc = useQueryClient()
  const { data: links = [], isLoading } = useQuery({
    queryKey: ['links'],
    queryFn: () => api.get('/links').then((r) => r.data),
  })
  const revoke = useMutation({
    mutationFn: (token) => api.delete(`/links/${token}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['links'] }),
  })

  const pill = (s) => s
    ? 'bg-red-100 text-red-700 dark:bg-red-950 dark:text-red-300'
    : 'bg-emerald-100 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300'

  return (
    <div className="min-h-screen bg-slate-50 dark:bg-slate-950">
      <header className="bg-white dark:bg-slate-900 border-b border-slate-200 dark:border-slate-700 px-4 py-3 flex items-center gap-3 sticky top-0 z-10">
        <button onClick={() => navigate('/settings')} className="text-slate-500 dark:text-slate-400 hover:text-slate-800 dark:hover:text-slate-100 flex items-center gap-1.5 text-sm">
          <ArrowLeft size={15} /> Back
        </button>
        <span className="text-slate-300 dark:text-slate-600">|</span>
        <span className="font-semibold text-slate-800 dark:text-slate-100 text-lg flex items-center gap-2">
          <LinkIcon size={17} /> Public links
        </span>
      </header>

      <main className="max-w-4xl mx-auto px-4 py-6">
        <div className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-700 overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead className="bg-slate-50 dark:bg-slate-800/50 text-slate-500 dark:text-slate-400 uppercase tracking-wide">
                <tr>
                  <th className="px-3 py-2 text-left">Target</th>
                  <th className="px-3 py-2 text-left">Perm</th>
                  <th className="px-3 py-2 text-left">Used</th>
                  <th className="px-3 py-2 text-left">Password</th>
                  <th className="px-3 py-2 text-left">Expires</th>
                  <th className="px-3 py-2 text-left">Created</th>
                  <th className="px-3 py-2 text-left">Status</th>
                  <th className="px-3 py-2"></th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {isLoading && <tr><td colSpan={8} className="p-8 text-center text-slate-400">Loading…</td></tr>}
                {!isLoading && links.length === 0 && (
                  <tr><td colSpan={8} className="p-8 text-center text-slate-400 italic">No public links yet</td></tr>
                )}
                {links.map((l) => {
                  const revoked = !!l.revoked_at
                  const expired = l.expires_at && l.expires_at < Date.now() / 1000
                  const exhausted = l.max_uses != null && l.used_count >= l.max_uses
                  const dead = revoked || expired || exhausted
                  return (
                    <tr key={l.token}>
                      <td className="px-3 py-1.5 max-w-xs truncate" title={l.target_path}>{l.target_path || '/'}</td>
                      <td className="px-3 py-1.5">{l.permission}</td>
                      <td className="px-3 py-1.5">{l.used_count}{l.max_uses != null ? `/${l.max_uses}` : ''}</td>
                      <td className="px-3 py-1.5">{l.password_set ? 'yes' : '—'}</td>
                      <td className="px-3 py-1.5">{l.expires_at ? fmtTs(l.expires_at) : '—'}</td>
                      <td className="px-3 py-1.5">{fmtTs(l.created_at)}</td>
                      <td className="px-3 py-1.5">
                        <span className={`px-1.5 py-0.5 rounded font-medium ${pill(dead)}`}>
                          {revoked ? 'revoked' : expired ? 'expired' : exhausted ? 'exhausted' : 'active'}
                        </span>
                      </td>
                      <td className="px-3 py-1.5 text-right">
                        <div className="flex items-center justify-end gap-1">
                          <CopyLinkButton token={l.token} />
                          {!revoked && (
                            <button
                              onClick={() => revoke.mutate(l.token)}
                              className="p-1 rounded text-slate-400 hover:text-red-500"
                              title="Revoke"
                            >
                              <Trash2 size={13} />
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </div>
      </main>
    </div>
  )
}
