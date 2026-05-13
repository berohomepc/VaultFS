import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, Sun, Moon, Monitor, LogOut, ShieldCheck, ShieldOff, Copy, Check, RefreshCw, KeyRound, HardDrive, ScrollText, ChevronRight, Smartphone, Trash2, Link as LinkIcon } from 'lucide-react'
import { QRCodeSVG } from 'qrcode.react'
import { useThemeStore } from '../stores/themeStore'
import { useAuthStore } from '../stores/authStore'
import api from '../api/client'

const THEMES = [
  { value: 'light',  label: 'Light',  Icon: Sun },
  { value: 'dark',   label: 'Dark',   Icon: Moon },
  { value: 'system', label: 'System', Icon: Monitor },
]

// ── Sessions section ──────────────────────────────────────────────────────────

function SessionsSection() {
  const qc = useQueryClient()
  const { data: sessions = [], isLoading } = useQuery({
    queryKey: ['sessions'],
    queryFn: () => api.get('/auth/sessions').then((r) => r.data),
  })
  const revoke = useMutation({
    mutationFn: (jti) => api.delete(`/auth/sessions/${jti}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['sessions'] }),
  })
  const revokeAll = useMutation({
    mutationFn: () => api.delete('/auth/sessions'),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['sessions'] }),
  })

  const fmt = (ts) => (ts ? new Date(ts * 1000).toLocaleString() : '—')

  return (
    <div className="px-6 py-5">
      <h2 className="text-xs font-semibold text-slate-400 dark:text-slate-500 uppercase tracking-wider mb-4">
        Sessions
      </h2>
      <p className="text-xs text-slate-400 dark:text-slate-500 mb-3">
        Active refresh sessions for your account. Revoke one to force a sign-out on that device.
      </p>
      {isLoading && <p className="text-xs text-slate-400">Loading…</p>}
      <div className="space-y-2 mb-3">
        {sessions.map((s) => (
          <div key={s.jti} className="flex items-start gap-3 p-3 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50/50 dark:bg-slate-800/30">
            <Smartphone size={15} className="text-slate-400 mt-0.5 shrink-0" />
            <div className="flex-1 min-w-0">
              <p className="text-sm text-slate-700 dark:text-slate-200 truncate" title={s.user_agent}>
                {s.user_agent || 'unknown device'}
              </p>
              <p className="text-xs text-slate-400 dark:text-slate-500 mt-0.5">
                IP {s.ip || '—'} · created {fmt(s.created_at)} · last used {fmt(s.last_used_at)}
              </p>
              <p className="text-[10px] text-slate-300 dark:text-slate-600 font-mono mt-0.5">{s.jti}</p>
            </div>
            <button
              onClick={() => revoke.mutate(s.jti)}
              className="p-1 rounded text-slate-400 hover:text-red-500"
              title="Revoke this session"
            >
              <Trash2 size={14} />
            </button>
          </div>
        ))}
        {!isLoading && sessions.length === 0 && (
          <p className="text-xs italic text-slate-400 dark:text-slate-500">No active sessions</p>
        )}
      </div>
      <button
        onClick={() => confirm('Sign out from all sessions?') && revokeAll.mutate()}
        disabled={sessions.length === 0}
        className="px-4 py-2 text-sm rounded-lg border border-red-300 dark:border-red-800 text-red-600 dark:text-red-400 hover:bg-red-50 dark:hover:bg-red-950 disabled:opacity-40 font-medium"
      >
        Sign out everywhere
      </button>
    </div>
  )
}

// ── Recovery codes section ───────────────────────────────────────────────────

function RecoveryCodesSection({ otpEnabled }) {
  const [generated, setGenerated] = useState(null)
  const { data: status, refetch: refetchStatus } = useQuery({
    queryKey: ['recovery-status'],
    queryFn: () => api.get('/auth/otp/recovery_codes').then((r) => r.data),
    enabled: !!otpEnabled,
  })

  const regen = useMutation({
    mutationFn: () => api.post('/auth/otp/recovery_codes/regenerate').then((r) => r.data),
    onSuccess: (d) => { setGenerated(d.recovery_codes); refetchStatus() },
  })

  if (!otpEnabled) return null

  return (
    <div className="px-6 py-5">
      <h2 className="text-xs font-semibold text-slate-400 dark:text-slate-500 uppercase tracking-wider mb-4">
        Recovery codes
      </h2>
      <p className="text-xs text-slate-400 dark:text-slate-500 mb-3">
        One-time codes you can use instead of the authenticator app if you lose access to it.
      </p>
      {status && (
        <p className="text-sm text-slate-600 dark:text-slate-300 mb-3">
          {status.remaining} of {status.total} unused
        </p>
      )}

      {generated && (
        <div className="mb-3 p-3 bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-900 rounded-lg">
          <p className="text-xs text-amber-700 dark:text-amber-400 mb-2 font-medium">
            Save these codes now — they will not be shown again.
          </p>
          <div className="grid grid-cols-2 gap-1.5 font-mono text-sm text-amber-800 dark:text-amber-300">
            {generated.map((c) => <code key={c} className="bg-white dark:bg-slate-800 px-2 py-1 rounded">{c}</code>)}
          </div>
          <button
            onClick={() => {
              const blob = new Blob([generated.join("\n") + "\n"], { type: 'text/plain' })
              const url = URL.createObjectURL(blob)
              const a = document.createElement('a')
              a.href = url; a.download = 'vaultfs-recovery-codes.txt'; a.click()
              URL.revokeObjectURL(url)
            }}
            className="mt-2 px-3 py-1 text-xs rounded bg-amber-600 hover:bg-amber-700 text-white"
          >
            Download as .txt
          </button>
        </div>
      )}

      <button
        onClick={() => regen.mutate()}
        disabled={regen.isPending}
        className="px-4 py-2 text-sm rounded-lg border border-slate-300 dark:border-slate-600 text-slate-600 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-slate-800 font-medium"
      >
        {regen.isPending ? 'Generating…' : 'Regenerate codes'}
      </button>
    </div>
  )
}

// ── OTP section ───────────────────────────────────────────────────────────────

function OTPSection() {
  const qc = useQueryClient()

  const { data: status } = useQuery({
    queryKey: ['otp-status'],
    queryFn: () => api.get('/auth/otp/status').then((r) => r.data),
  })

  // Setup flow state
  const [setup, setSetup] = useState(null) // { secret, uri } | null
  const [enableCode, setEnableCode] = useState('')
  const [disableCode, setDisableCode] = useState('')
  const [showDisable, setShowDisable] = useState(false)
  const [error, setError] = useState('')

  const startSetup = async () => {
    setError('')
    const { data } = await api.post('/auth/otp/setup')
    setSetup(data)
    setEnableCode('')
  }

  const [justGeneratedCodes, setJustGeneratedCodes] = useState(null)

  const enableMut = useMutation({
    mutationFn: () => api.post('/auth/otp/enable', { secret: setup.secret, code: enableCode }).then((r) => r.data),
    onSuccess: (data) => {
      qc.invalidateQueries({ queryKey: ['otp-status'] })
      qc.invalidateQueries({ queryKey: ['recovery-status'] })
      setSetup(null)
      setEnableCode('')
      setError('')
      if (data.recovery_codes) setJustGeneratedCodes(data.recovery_codes)
    },
    onError: (e) => setError(e.response?.data?.detail || 'Invalid code'),
  })

  const disableMut = useMutation({
    mutationFn: () => api.post('/auth/otp/disable', { code: disableCode }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['otp-status'] })
      setShowDisable(false)
      setDisableCode('')
      setError('')
    },
    onError: (e) => setError(e.response?.data?.detail || 'Invalid code'),
  })

  const otpInputCls = 'px-3 py-2 border border-slate-300 dark:border-slate-600 rounded-lg text-sm bg-white dark:bg-slate-800 text-slate-800 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-500 w-32 text-center font-mono tracking-widest'

  return (
    <div className="px-6 py-5">
      <h2 className="text-xs font-semibold text-slate-400 dark:text-slate-500 uppercase tracking-wider mb-4">
        Security
      </h2>

      <div className="flex items-start justify-between gap-4">
        <div>
          <p className="text-sm font-medium text-slate-700 dark:text-slate-200">
            Two-factor authentication
          </p>
          <p className="text-xs text-slate-400 dark:text-slate-500 mt-0.5">
            {status?.enabled
              ? 'OTP is active. Your account requires a code on each login.'
              : 'Add a second layer of security using an authenticator app.'}
          </p>
        </div>

        {status?.enabled ? (
          <span className="flex items-center gap-1.5 text-xs font-medium text-emerald-600 dark:text-emerald-400 shrink-0">
            <ShieldCheck size={14} /> Enabled
          </span>
        ) : (
          <span className="flex items-center gap-1.5 text-xs font-medium text-slate-400 shrink-0">
            <ShieldOff size={14} /> Disabled
          </span>
        )}
      </div>

      {error && <p className="mt-3 text-xs text-red-500">{error}</p>}

      {justGeneratedCodes && (
        <div className="mt-4 p-3 bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-900 rounded-lg">
          <p className="text-xs text-amber-700 dark:text-amber-400 mb-2 font-medium">
            Recovery codes — save them now, they will not be shown again.
          </p>
          <div className="grid grid-cols-2 gap-1.5 font-mono text-sm text-amber-800 dark:text-amber-300">
            {justGeneratedCodes.map((c) => <code key={c} className="bg-white dark:bg-slate-800 px-2 py-1 rounded">{c}</code>)}
          </div>
          <button
            onClick={() => setJustGeneratedCodes(null)}
            className="mt-2 px-3 py-1 text-xs rounded bg-amber-600 hover:bg-amber-700 text-white"
          >
            I saved them
          </button>
        </div>
      )}

      {/* ── Enable flow ── */}
      {!status?.enabled && !setup && (
        <button
          onClick={startSetup}
          className="mt-4 px-4 py-2 text-sm rounded-lg bg-blue-600 hover:bg-blue-700 text-white font-medium transition-colors"
        >
          Enable 2FA
        </button>
      )}

      {!status?.enabled && setup && (
        <div className="mt-4 space-y-4">
          <p className="text-sm text-slate-600 dark:text-slate-300">
            Scan this QR code with your authenticator app (Google Authenticator, Authy, etc.), then enter the 6-digit code to confirm.
          </p>

          <div className="flex justify-center p-4 bg-white rounded-xl border border-slate-200 dark:border-slate-700 w-fit">
            <QRCodeSVG value={setup.uri} size={180} />
          </div>

          <div className="text-xs text-slate-400 dark:text-slate-500 font-mono break-all">
            Manual key: {setup.secret}
          </div>

          <div className="flex items-center gap-2">
            <input
              type="text"
              inputMode="numeric"
              maxLength={6}
              value={enableCode}
              onChange={(e) => { setEnableCode(e.target.value.replace(/\D/g, '')); setError('') }}
              placeholder="000000"
              className={otpInputCls}
              autoFocus
            />
            <button
              onClick={() => enableMut.mutate()}
              disabled={enableCode.length !== 6 || enableMut.isPending}
              className="px-4 py-2 text-sm rounded-lg bg-blue-600 hover:bg-blue-700 disabled:opacity-60 text-white font-medium transition-colors"
            >
              {enableMut.isPending ? 'Verifying…' : 'Confirm'}
            </button>
            <button
              onClick={() => { setSetup(null); setError('') }}
              className="px-4 py-2 text-sm rounded-lg text-slate-500 dark:text-slate-400 hover:text-slate-700 dark:hover:text-slate-200"
            >
              Cancel
            </button>
          </div>
        </div>
      )}

      {/* ── Disable flow ── */}
      {status?.enabled && !showDisable && (
        <button
          onClick={() => { setShowDisable(true); setError('') }}
          className="mt-4 px-4 py-2 text-sm rounded-lg border border-red-300 dark:border-red-800 text-red-600 dark:text-red-400 hover:bg-red-50 dark:hover:bg-red-950 font-medium transition-colors"
        >
          Disable 2FA
        </button>
      )}

      {status?.enabled && showDisable && (
        <div className="mt-4 space-y-3">
          <p className="text-sm text-slate-600 dark:text-slate-300">
            Enter your current OTP code to disable two-factor authentication.
          </p>
          <div className="flex items-center gap-2">
            <input
              type="text"
              inputMode="numeric"
              maxLength={6}
              value={disableCode}
              onChange={(e) => { setDisableCode(e.target.value.replace(/\D/g, '')); setError('') }}
              placeholder="000000"
              className={otpInputCls}
              autoFocus
            />
            <button
              onClick={() => disableMut.mutate()}
              disabled={disableCode.length !== 6 || disableMut.isPending}
              className="px-4 py-2 text-sm rounded-lg bg-red-600 hover:bg-red-700 disabled:opacity-60 text-white font-medium transition-colors"
            >
              {disableMut.isPending ? 'Disabling…' : 'Disable'}
            </button>
            <button
              onClick={() => { setShowDisable(false); setDisableCode(''); setError('') }}
              className="px-4 py-2 text-sm text-slate-500 dark:text-slate-400 hover:text-slate-700 dark:hover:text-slate-200"
            >
              Cancel
            </button>
          </div>
        </div>
      )}
    </div>
  )
}

// ── Change password section ───────────────────────────────────────────────────

function ChangePasswordSection() {
  const [open, setOpen] = useState(false)
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [confirm, setConfirm] = useState('')
  const [error, setError] = useState('')
  const [success, setSuccess] = useState(false)
  const [loading, setLoading] = useState(false)

  const mismatch = next && confirm && next !== confirm

  const cancel = () => {
    setOpen(false)
    setCurrent(''); setNext(''); setConfirm(''); setError(''); setSuccess(false)
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    if (next !== confirm) { setError('New passwords do not match'); return }
    setLoading(true)
    setError('')
    try {
      await api.post('/auth/password', { current_password: current, new_password: next })
      setSuccess(true)
      setOpen(false)
      setCurrent(''); setNext(''); setConfirm('')
    } catch (err) {
      setError(err.response?.data?.detail || 'Failed to change password')
    } finally {
      setLoading(false)
    }
  }

  const fieldCls = 'w-full px-3 py-2 border border-slate-300 dark:border-slate-600 rounded-lg text-sm bg-white dark:bg-slate-800 text-slate-800 dark:text-slate-100 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-blue-500'

  return (
    <div className="px-6 py-5">
      <h2 className="text-xs font-semibold text-slate-400 dark:text-slate-500 uppercase tracking-wider mb-4">
        Password
      </h2>

      <div className="flex items-center justify-between">
        <div>
          <p className="text-sm font-medium text-slate-700 dark:text-slate-200">Account password</p>
          <p className="text-xs text-slate-400 dark:text-slate-500 mt-0.5">
            {success ? 'Password changed successfully.' : 'Update your login password.'}
          </p>
        </div>
        {!open && (
          <button
            onClick={() => { setOpen(true); setSuccess(false) }}
            className="px-4 py-2 text-sm rounded-lg border border-slate-300 dark:border-slate-600 text-slate-600 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-slate-800 font-medium transition-colors shrink-0"
          >
            Change password
          </button>
        )}
      </div>

      {open && (
        <form onSubmit={handleSubmit} className="mt-4 space-y-3 max-w-sm">
          <div>
            <label className="block text-xs font-medium text-slate-500 dark:text-slate-400 mb-1">Current password</label>
            <input type="password" value={current} onChange={(e) => setCurrent(e.target.value)} className={fieldCls} required autoComplete="current-password" autoFocus />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-500 dark:text-slate-400 mb-1">New password</label>
            <input type="password" value={next} onChange={(e) => { setNext(e.target.value); setError('') }} className={fieldCls} required autoComplete="new-password" minLength={8} />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-500 dark:text-slate-400 mb-1">Confirm new password</label>
            <input
              type="password"
              value={confirm}
              onChange={(e) => { setConfirm(e.target.value); setError('') }}
              className={`${fieldCls} ${mismatch ? 'border-red-400 focus:ring-red-400' : ''}`}
              required
              autoComplete="new-password"
            />
            {mismatch && <p className="mt-1 text-xs text-red-500">Passwords do not match</p>}
          </div>
          {error && <p className="text-xs text-red-500">{error}</p>}
          <div className="flex gap-2">
            <button
              type="submit"
              disabled={loading || !!mismatch}
              className="px-4 py-2 text-sm rounded-lg bg-blue-600 hover:bg-blue-700 disabled:opacity-60 text-white font-medium transition-colors"
            >
              {loading ? 'Saving…' : 'Save'}
            </button>
            <button type="button" onClick={cancel} className="px-4 py-2 text-sm rounded-lg text-slate-500 dark:text-slate-400 hover:text-slate-700 dark:hover:text-slate-200">
              Cancel
            </button>
          </div>
        </form>
      )}
    </div>
  )
}

// ── Storage quota section (admin only) ───────────────────────────────────────

function StorageSection() {
  const qc = useQueryClient()
  const [inputGb, setInputGb] = useState('')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  const { data, isLoading, refetch } = useQuery({
    queryKey: ['quota'],
    queryFn: () => api.get('/files/quota').then((r) => r.data),
  })

  const used = data?.used_bytes ?? 0
  const quota = data?.quota_bytes ?? null
  const usedGb = (used / 1024 ** 3).toFixed(2)
  const quotaGb = quota ? (quota / 1024 ** 3).toFixed(1) : null
  const pct = quota ? Math.min(100, (used / quota) * 100) : 0
  const nearLimit = quota && pct >= 90

  const saveQuota = async (e) => {
    e.preventDefault()
    const gb = parseFloat(inputGb)
    if (isNaN(gb) || gb <= 0) { setError('Enter a valid size in GB'); return }
    setSaving(true)
    setError('')
    try {
      await api.post('/files/quota', { quota_bytes: Math.round(gb * 1024 ** 3) })
      setInputGb('')
      refetch()
      qc.invalidateQueries({ queryKey: ['quota'] })
    } catch (err) {
      setError(err.response?.data?.detail || 'Failed to save quota')
    } finally {
      setSaving(false)
    }
  }

  const removeLimit = async () => {
    await api.post('/files/quota', { quota_bytes: null })
    refetch()
  }

  return (
    <div className="px-6 py-5">
      <h2 className="text-xs font-semibold text-slate-400 dark:text-slate-500 uppercase tracking-wider mb-4">
        Storage
      </h2>

      <div className="flex items-start gap-3 mb-4">
        <HardDrive size={16} className="text-slate-400 mt-0.5 shrink-0" />
        <div className="flex-1 min-w-0">
          <p className="text-sm font-medium text-slate-700 dark:text-slate-200 mb-1">
            {isLoading ? 'Loading…' : quota
              ? <>{usedGb} GB <span className="font-normal text-slate-400">of {quotaGb} GB used</span></>
              : <>{usedGb} GB used <span className="font-normal text-slate-400">(no limit)</span></>
            }
          </p>
          {quota && (
            <div className="w-full bg-slate-100 dark:bg-slate-800 rounded-full h-2 overflow-hidden">
              <div
                className={`h-2 rounded-full transition-all ${nearLimit ? 'bg-red-500' : 'bg-blue-500'}`}
                style={{ width: `${pct}%` }}
              />
            </div>
          )}
          {nearLimit && (
            <p className="mt-1 text-xs text-red-500">Storage is {Math.round(pct)}% full</p>
          )}
        </div>
      </div>

      <form onSubmit={saveQuota} className="flex items-center gap-2 flex-wrap">
        <div className="flex items-center gap-1.5">
          <input
            type="number"
            value={inputGb}
            onChange={(e) => { setInputGb(e.target.value); setError('') }}
            placeholder={quotaGb ?? 'e.g. 50'}
            min="0.1"
            step="any"
            className="w-28 px-3 py-2 border border-slate-300 dark:border-slate-600 rounded-lg text-sm bg-white dark:bg-slate-800 text-slate-800 dark:text-slate-100 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-blue-500"
          />
          <span className="text-sm text-slate-500 dark:text-slate-400">GB</span>
        </div>
        <button
          type="submit"
          disabled={saving || !inputGb}
          className="px-4 py-2 text-sm rounded-lg bg-blue-600 hover:bg-blue-700 disabled:opacity-60 text-white font-medium transition-colors"
        >
          {saving ? 'Saving…' : quota ? 'Update limit' : 'Set limit'}
        </button>
        {quota && (
          <button
            type="button"
            onClick={removeLimit}
            className="px-4 py-2 text-sm rounded-lg border border-slate-300 dark:border-slate-600 text-slate-600 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-slate-800"
          >
            Remove limit
          </button>
        )}
      </form>
      {error && <p className="mt-2 text-xs text-red-500">{error}</p>}
    </div>
  )
}

// ── Registration key section (admin only) ─────────────────────────────────────

function RegistrationKeySection() {
  const qc = useQueryClient()
  const [copied, setCopied] = useState(false)

  const { data, isLoading } = useQuery({
    queryKey: ['rkey'],
    queryFn: () => api.get('/auth/admin/rkey').then((r) => r.data),
  })

  const rotateMut = useMutation({
    mutationFn: () => api.post('/auth/admin/rkey').then((r) => r.data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['rkey'] }),
  })

  const disableMut = useMutation({
    mutationFn: () => api.delete('/auth/admin/rkey'),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['rkey'] }),
  })

  const copy = () => {
    if (!data?.key) return
    navigator.clipboard.writeText(data.key)
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }

  return (
    <div className="px-6 py-5">
      <h2 className="text-xs font-semibold text-slate-400 dark:text-slate-500 uppercase tracking-wider mb-4">
        Registration
      </h2>

      <div className="flex items-start justify-between gap-4 mb-4">
        <div>
          <p className="text-sm font-medium text-slate-700 dark:text-slate-200 flex items-center gap-1.5">
            <KeyRound size={14} />
            Registration key
          </p>
          <p className="text-xs text-slate-400 dark:text-slate-500 mt-0.5">
            {data?.enabled
              ? 'Share this key so new users can create accounts.'
              : 'Registration is disabled. Generate a key to allow new accounts.'}
          </p>
        </div>
        {data?.enabled && (
          <span className="flex items-center gap-1.5 text-xs font-medium text-emerald-600 dark:text-emerald-400 shrink-0">
            <ShieldCheck size={14} /> Enabled
          </span>
        )}
      </div>

      {isLoading && <p className="text-xs text-slate-400">Loading…</p>}

      {!isLoading && data?.enabled && (
        <div className="flex items-center gap-2 mb-4">
          <code className="flex-1 bg-slate-100 dark:bg-slate-800 text-slate-800 dark:text-slate-200 font-mono text-sm px-3 py-2 rounded-lg tracking-wide break-all">
            {data.key}
          </code>
          <button
            onClick={copy}
            className="p-2 rounded-lg bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-700 shrink-0"
            title="Copy key"
          >
            {copied ? <Check size={15} /> : <Copy size={15} />}
          </button>
        </div>
      )}

      <div className="flex gap-2">
        <button
          onClick={() => rotateMut.mutate()}
          disabled={rotateMut.isPending}
          className="flex items-center gap-1.5 px-4 py-2 text-sm rounded-lg bg-blue-600 hover:bg-blue-700 disabled:opacity-60 text-white font-medium transition-colors"
        >
          <RefreshCw size={13} />
          {data?.enabled ? 'Rotate key' : 'Generate key'}
        </button>
        {data?.enabled && (
          <button
            onClick={() => disableMut.mutate()}
            disabled={disableMut.isPending}
            className="px-4 py-2 text-sm rounded-lg border border-red-300 dark:border-red-800 text-red-600 dark:text-red-400 hover:bg-red-50 dark:hover:bg-red-950 font-medium transition-colors"
          >
            Disable registration
          </button>
        )}
      </div>
    </div>
  )
}

// ── Page ──────────────────────────────────────────────────────────────────────

export default function SettingsPage() {
  const navigate = useNavigate()
  const { theme, setTheme } = useThemeStore()
  const { username, logout, isAdmin } = useAuthStore()
  const qc = useQueryClient()
  const { data: otpStatus } = useQuery({
    queryKey: ['otp-status'],
    queryFn: () => api.get('/auth/otp/status').then((r) => r.data),
  })

  const handleLogout = async () => {
    const rt = useAuthStore.getState().refreshToken
    if (rt) {
      try { await api.post('/auth/logout', { refresh_token: rt }) } catch {}
    }
    qc.clear()
    logout()
    navigate('/login')
  }

  return (
    <div className="min-h-screen bg-slate-50 dark:bg-slate-950">
      <header className="bg-white dark:bg-slate-900 border-b border-slate-200 dark:border-slate-700 px-4 py-3 flex items-center justify-between sticky top-0 z-10">
        <div className="flex items-center gap-3">
          <button
            onClick={() => navigate('/')}
            className="text-slate-500 dark:text-slate-400 hover:text-slate-800 dark:hover:text-slate-100 flex items-center gap-1.5 text-sm"
          >
            <ArrowLeft size={15} /> Back
          </button>
          <span className="text-slate-300 dark:text-slate-600">|</span>
          <span className="font-semibold text-slate-800 dark:text-slate-100 text-lg">Settings</span>
        </div>
        <div className="flex items-center gap-3">
          <span className="text-sm text-slate-500 dark:text-slate-400 hidden sm:block">{username}</span>
          <button
            onClick={handleLogout}
            className="flex items-center gap-1.5 text-sm text-slate-500 dark:text-slate-400 hover:text-slate-800 dark:hover:text-slate-100"
          >
            <LogOut size={15} />
            <span className="hidden sm:block">Sign out</span>
          </button>
        </div>
      </header>

      <main className="max-w-2xl mx-auto px-4 py-8">
        <div className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-700 divide-y divide-slate-100 dark:divide-slate-800">

          {/* Appearance */}
          <div className="px-6 py-5">
            <h2 className="text-xs font-semibold text-slate-400 dark:text-slate-500 uppercase tracking-wider mb-4">
              Appearance
            </h2>
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm font-medium text-slate-700 dark:text-slate-200">Theme</p>
                <p className="text-xs text-slate-400 dark:text-slate-500 mt-0.5">Choose how VaultFS looks</p>
              </div>
              <div className="flex gap-2">
                {THEMES.map(({ value, label, Icon }) => {
                  const active = theme === value
                  return (
                    <button
                      key={value}
                      onClick={() => setTheme(value)}
                      className={`flex flex-col items-center gap-1.5 px-4 py-3 rounded-lg border text-xs font-medium transition-colors ${
                        active
                          ? 'border-blue-500 bg-blue-50 dark:bg-blue-950 text-blue-600 dark:text-blue-400'
                          : 'border-slate-200 dark:border-slate-700 text-slate-500 dark:text-slate-400 hover:border-slate-300 dark:hover:border-slate-600 hover:bg-slate-50 dark:hover:bg-slate-800'
                      }`}
                    >
                      <Icon size={18} />
                      {label}
                    </button>
                  )
                })}
              </div>
            </div>
          </div>

          {/* Change password */}
          <ChangePasswordSection />

          {/* OTP */}
          <OTPSection />

          {/* Recovery codes — visible only if OTP is enabled */}
          <RecoveryCodesSection otpEnabled={!!otpStatus?.enabled} />

          {/* Active sessions */}
          <SessionsSection />

          {/* Public links */}
          <div className="px-6 py-5">
            <h2 className="text-xs font-semibold text-slate-400 dark:text-slate-500 uppercase tracking-wider mb-4">
              Sharing
            </h2>
            <button
              onClick={() => navigate('/settings/links')}
              className="w-full flex items-center justify-between text-left p-3 rounded-lg border border-slate-200 dark:border-slate-700 hover:bg-slate-50 dark:hover:bg-slate-800 transition-colors"
            >
              <div className="flex items-center gap-2">
                <LinkIcon size={16} className="text-slate-400" />
                <div>
                  <p className="text-sm font-medium text-slate-700 dark:text-slate-200">Public links</p>
                  <p className="text-xs text-slate-400 dark:text-slate-500">Manage shareable file URLs</p>
                </div>
              </div>
              <ChevronRight size={15} className="text-slate-400" />
            </button>
          </div>

          {/* Storage quota — admin only */}
          {isAdmin && <StorageSection />}

          {/* Registration key — admin only */}
          {isAdmin && <RegistrationKeySection />}

          {/* Audit log — admin only */}
          {isAdmin && (
            <div className="px-6 py-5">
              <h2 className="text-xs font-semibold text-slate-400 dark:text-slate-500 uppercase tracking-wider mb-4">
                Audit
              </h2>
              <button
                onClick={() => navigate('/settings/audit')}
                className="w-full flex items-center justify-between text-left p-3 rounded-lg border border-slate-200 dark:border-slate-700 hover:bg-slate-50 dark:hover:bg-slate-800 transition-colors"
              >
                <div className="flex items-center gap-2">
                  <ScrollText size={16} className="text-slate-400" />
                  <div>
                    <p className="text-sm font-medium text-slate-700 dark:text-slate-200">Audit log</p>
                    <p className="text-xs text-slate-400 dark:text-slate-500">View and export user activity</p>
                  </div>
                </div>
                <ChevronRight size={15} className="text-slate-400" />
              </button>
            </div>
          )}

        </div>
      </main>
    </div>
  )
}
