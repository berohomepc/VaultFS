import { useState } from 'react'
import { useQuery, useQueryClient, useMutation } from '@tanstack/react-query'
import { Users, Lock, Trash2, X } from 'lucide-react'
import api from '../api/client'

const PERMS = ['files:read', 'files:write', 'files:delete', 'files:share']
const ROLES = ['editor', 'viewer']

function MembersTab({ shareId, isOwner }) {
  const qc = useQueryClient()
  const { data } = useQuery({
    queryKey: ['share-members', shareId],
    queryFn: () => api.get(`/shares/${shareId}/members`).then((r) => r.data),
  })

  const setRole = useMutation({
    mutationFn: ({ user_id, role }) =>
      api.patch(`/shares/${shareId}/members/${user_id}`, { role }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['share-members', shareId] }),
  })

  const kick = useMutation({
    mutationFn: (user_id) => api.delete(`/shares/${shareId}/members/${user_id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['share-members', shareId] }),
  })

  if (!data) return <div className="py-8 text-center text-sm text-slate-400">Loading…</div>

  const rowCls = 'flex items-center gap-3 px-4 py-2.5 border-b border-slate-100 dark:border-slate-800 last:border-0'

  return (
    <div>
      <div className={rowCls}>
        <Users size={14} className="text-blue-500 shrink-0" />
        <span className="flex-1 text-sm text-slate-700 dark:text-slate-200">{data.owner.username}</span>
        <span className="text-xs font-medium text-blue-600 dark:text-blue-400">owner</span>
      </div>
      {data.members.map((m) => (
        <div key={m.user_id} className={rowCls}>
          <Users size={14} className="text-slate-400 shrink-0" />
          <span className="flex-1 text-sm text-slate-700 dark:text-slate-200">{m.username}</span>
          {isOwner ? (
            <>
              <select
                value={m.role}
                onChange={(e) => setRole.mutate({ user_id: m.user_id, role: e.target.value })}
                className="text-xs px-2 py-1 rounded border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-700 dark:text-slate-200"
              >
                {ROLES.map((r) => <option key={r} value={r}>{r}</option>)}
              </select>
              <button
                onClick={() => confirm(`Remove ${m.username}?`) && kick.mutate(m.user_id)}
                className="p-1 rounded text-slate-400 hover:text-red-500"
                title="Remove member"
              >
                <Trash2 size={13} />
              </button>
            </>
          ) : (
            <span className="text-xs text-slate-500 dark:text-slate-400">{m.role}</span>
          )}
        </div>
      ))}
      {data.members.length === 0 && (
        <div className="px-4 py-6 text-center text-xs text-slate-400 dark:text-slate-500 italic">
          No members yet — share the invite code from the sidebar.
        </div>
      )}
    </div>
  )
}

function ACLTab({ shareId, path, isOwner }) {
  const qc = useQueryClient()
  const { data: entries = [] } = useQuery({
    queryKey: ['acl', shareId, path],
    queryFn: () =>
      api.get(`/acl?share_id=${shareId}&path=${encodeURIComponent(path)}`).then((r) => r.data),
  })
  const { data: members } = useQuery({
    queryKey: ['share-members', shareId],
    queryFn: () => api.get(`/shares/${shareId}/members`).then((r) => r.data),
  })

  const [form, setForm] = useState({
    principal_type: 'share_role',
    principal_id: 'share:viewer',
    permission: 'files:read',
    mode: 'deny',
    propagate: true,
  })

  const add = useMutation({
    mutationFn: () =>
      api.post('/acl', {
        share_id: shareId,
        target_path: path,
        ...form,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['acl', shareId, path] })
      qc.invalidateQueries({ queryKey: ['files'] })
    },
  })

  const del = useMutation({
    mutationFn: (id) => api.delete(`/acl/${id}`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['acl', shareId, path] })
      qc.invalidateQueries({ queryKey: ['files'] })
    },
  })

  const inputCls = 'text-xs px-2 py-1 rounded border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-700 dark:text-slate-200'

  const principalOptions =
    form.principal_type === 'share_role'
      ? ['share:owner', 'share:editor', 'share:viewer'].map((r) => ({ value: r, label: r }))
      : (members?.members ?? []).map((m) => ({ value: String(m.user_id), label: m.username }))

  return (
    <div>
      <div className="px-4 py-3 border-b border-slate-100 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-800/30">
        <p className="text-xs text-slate-500 dark:text-slate-400">
          Path: <code className="text-slate-700 dark:text-slate-300">{path || '/ (root)'}</code>
        </p>
      </div>

      {entries.length === 0 && (
        <div className="px-4 py-6 text-center text-xs text-slate-400 dark:text-slate-500 italic">
          No ACL entries on this node — share-role defaults apply.
        </div>
      )}

      {entries.map((e) => (
        <div key={e.id} className="flex items-center gap-2 px-4 py-2 border-b border-slate-100 dark:border-slate-800 last:border-0 text-xs">
          <span className={`px-1.5 py-0.5 rounded font-medium ${e.mode === 'deny' ? 'bg-red-100 text-red-700 dark:bg-red-950 dark:text-red-300' : 'bg-emerald-100 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300'}`}>
            {e.mode}
          </span>
          <span className="font-mono text-slate-600 dark:text-slate-300">{e.permission}</span>
          <span className="text-slate-400">→</span>
          <span className="text-slate-700 dark:text-slate-200">{e.principal_label}</span>
          <span className="text-slate-400">({e.principal_type === 'user' ? 'user' : 'role'})</span>
          {e.propagate ? <Lock size={11} className="text-slate-400" title="Propagates to children" /> : null}
          {isOwner && (
            <button
              onClick={() => del.mutate(e.id)}
              className="ml-auto p-1 rounded text-slate-400 hover:text-red-500"
              title="Remove entry"
            >
              <Trash2 size={12} />
            </button>
          )}
        </div>
      ))}

      {isOwner && (
        <div className="px-4 py-3 border-t border-slate-100 dark:border-slate-800 space-y-2">
          <p className="text-xs font-medium text-slate-500 dark:text-slate-400">Add entry</p>
          <div className="flex flex-wrap items-center gap-1.5">
            <select
              value={form.mode}
              onChange={(e) => setForm({ ...form, mode: e.target.value })}
              className={inputCls}
            >
              <option value="deny">deny</option>
              <option value="allow">allow</option>
            </select>
            <select
              value={form.permission}
              onChange={(e) => setForm({ ...form, permission: e.target.value })}
              className={inputCls}
            >
              {PERMS.map((p) => <option key={p} value={p}>{p}</option>)}
            </select>
            <span className="text-xs text-slate-400">→</span>
            <select
              value={form.principal_type}
              onChange={(e) => setForm({
                ...form,
                principal_type: e.target.value,
                principal_id: e.target.value === 'share_role' ? 'share:viewer' : (members?.members?.[0]?.user_id ? String(members.members[0].user_id) : ''),
              })}
              className={inputCls}
            >
              <option value="share_role">role</option>
              <option value="user">user</option>
            </select>
            <select
              value={form.principal_id}
              onChange={(e) => setForm({ ...form, principal_id: e.target.value })}
              className={inputCls}
            >
              {principalOptions.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
            </select>
            <label className="flex items-center gap-1 text-xs text-slate-500 dark:text-slate-400">
              <input
                type="checkbox"
                checked={form.propagate}
                onChange={(e) => setForm({ ...form, propagate: e.target.checked })}
              />
              propagate
            </label>
            <button
              onClick={() => add.mutate()}
              disabled={!form.principal_id || add.isPending}
              className="ml-auto px-3 py-1 text-xs rounded bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white font-medium"
            >
              Add
            </button>
          </div>
        </div>
      )}
    </div>
  )
}

export default function PermissionsModal({ shareId, path, isOwner, onClose }) {
  const [tab, setTab] = useState('members')

  return (
    <div
      className="fixed inset-0 bg-black/60 flex items-center justify-center z-50 p-4"
      onClick={onClose}
    >
      <div
        className="bg-white dark:bg-slate-900 rounded-xl shadow-xl w-full max-w-xl overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between px-4 py-3 border-b border-slate-100 dark:border-slate-800">
          <span className="font-medium text-slate-800 dark:text-slate-100 text-sm">
            Permissions {path && <span className="text-slate-400 font-normal">— {path}</span>}
          </span>
          <button
            onClick={onClose}
            className="text-slate-400 hover:text-slate-600 dark:hover:text-slate-200"
          >
            <X size={16} />
          </button>
        </div>

        <div className="flex gap-1 px-2 py-2 border-b border-slate-100 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-800/20">
          {['members', 'acl'].map((t) => (
            <button
              key={t}
              onClick={() => setTab(t)}
              className={`px-3 py-1 text-xs font-medium rounded ${
                tab === t
                  ? 'bg-white dark:bg-slate-700 text-slate-800 dark:text-slate-100 shadow-sm'
                  : 'text-slate-500 dark:text-slate-400 hover:text-slate-700 dark:hover:text-slate-200'
              }`}
            >
              {t === 'members' ? 'Members' : 'ACL entries'}
            </button>
          ))}
        </div>

        <div className="max-h-[60vh] overflow-y-auto">
          {tab === 'members' && <MembersTab shareId={shareId} isOwner={isOwner} />}
          {tab === 'acl' && <ACLTab shareId={shareId} path={path} isOwner={isOwner} />}
        </div>
      </div>
    </div>
  )
}
