import { useState } from 'react'
import { useNavigate, Link } from 'react-router-dom'
import axios from 'axios'
import { useAuthStore } from '../stores/authStore'

export default function LoginPage() {
  const navigate = useNavigate()
  const login = useAuthStore((s) => s.login)

  const [form, setForm] = useState({ username: '', password: '' })
  const [step, setStep] = useState('credentials') // 'credentials' | 'otp'
  const [tempToken, setTempToken] = useState('')
  const [otpCode, setOtpCode] = useState('')
  const [otpMode, setOtpMode] = useState('totp') // 'totp' | 'recovery'
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  const handleCredentials = async (e) => {
    e.preventDefault()
    setError('')
    setLoading(true)
    try {
      const { data } = await axios.post('/api/auth/login', form)
      if (data.otp_required) {
        setTempToken(data.temp_token)
        setStep('otp')
      } else {
        const me = await axios.get('/api/auth/me', {
          headers: { Authorization: `Bearer ${data.access_token}` },
        })
        login(data.access_token, data.refresh_token, me.data.username, me.data.id, me.data.is_admin)
        navigate('/')
      }
    } catch (err) {
      setError(err.response?.data?.detail || 'Login failed')
    } finally {
      setLoading(false)
    }
  }

  const handleOtp = async (e) => {
    e.preventDefault()
    setError('')
    setLoading(true)
    try {
      const { data } = await axios.post('/api/auth/otp/verify', {
        temp_token: tempToken,
        code: otpCode,
      })
      const me = await axios.get('/api/auth/me', {
        headers: { Authorization: `Bearer ${data.access_token}` },
      })
      login(data.access_token, data.refresh_token, me.data.username, me.data.id, me.data.is_admin)
      navigate('/')
    } catch (err) {
      setError(err.response?.data?.detail || 'Invalid code')
      setOtpCode('')
    } finally {
      setLoading(false)
    }
  }

  const inputCls = 'w-full px-3 py-2 border border-slate-300 dark:border-slate-600 rounded-lg text-sm bg-white dark:bg-slate-800 text-slate-800 dark:text-slate-100 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-blue-500'

  return (
    <div className="min-h-screen flex items-center justify-center bg-slate-50 dark:bg-slate-950">
      <div className="w-full max-w-sm bg-white dark:bg-slate-900 rounded-xl shadow-sm border border-slate-200 dark:border-slate-700 p-8">
        <h1 className="text-2xl font-semibold text-slate-800 dark:text-slate-100 mb-1">VaultFS</h1>

        {step === 'credentials' ? (
          <>
            <p className="text-sm text-slate-500 dark:text-slate-400 mb-6">Sign in to continue</p>
            <form onSubmit={handleCredentials} className="space-y-4">

              <div>
                <label className="block text-sm font-medium text-slate-700 dark:text-slate-300 mb-1">Username</label>
                <input
                  type="text"
                  value={form.username}
                  onChange={(e) => setForm({ ...form, username: e.target.value })}
                  className={inputCls}
                  required
                  autoFocus
                />
              </div>
              <div>
                <label className="block text-sm font-medium text-slate-700 dark:text-slate-300 mb-1">Password</label>
                <input
                  type="password"
                  value={form.password}
                  onChange={(e) => setForm({ ...form, password: e.target.value })}
                  className={inputCls}
                  required
                />
              </div>
              {error && <p className="text-sm text-red-500">{error}</p>}
              <button
                type="submit"
                disabled={loading}
                className="w-full py-2 bg-blue-600 hover:bg-blue-700 disabled:opacity-60 text-white rounded-lg text-sm font-medium transition-colors"
              >
                {loading ? 'Signing in…' : 'Sign in'}
              </button>
            </form>
            <p className="mt-5 text-center text-xs text-slate-400 dark:text-slate-500">
              Have a registration key?{' '}
              <Link to="/register" className="text-blue-600 dark:text-blue-400 hover:underline font-medium">
                Create account
              </Link>
            </p>
          </>
        ) : (
          <>
            <p className="text-sm text-slate-500 dark:text-slate-400 mb-6">
              {otpMode === 'totp'
                ? 'Enter the 6-digit code from your authenticator app'
                : 'Enter one of your saved recovery codes (XXXX-XXXX)'}
            </p>
            <form onSubmit={handleOtp} className="space-y-4">
              {otpMode === 'totp' ? (
                <input
                  type="text"
                  inputMode="numeric"
                  pattern="[0-9]{6}"
                  maxLength={6}
                  value={otpCode}
                  onChange={(e) => setOtpCode(e.target.value.replace(/\D/g, ''))}
                  placeholder="000000"
                  className={`${inputCls} text-center text-xl tracking-[0.5em] font-mono`}
                  required
                  autoFocus
                />
              ) : (
                <input
                  type="text"
                  maxLength={9}
                  value={otpCode}
                  onChange={(e) => setOtpCode(e.target.value.toUpperCase())}
                  placeholder="XXXX-XXXX"
                  className={`${inputCls} text-center text-base tracking-widest font-mono uppercase`}
                  required
                  autoFocus
                />
              )}
              {error && <p className="text-sm text-red-500">{error}</p>}
              <button
                type="submit"
                disabled={loading || (otpMode === 'totp' ? otpCode.length !== 6 : otpCode.length < 8)}
                className="w-full py-2 bg-blue-600 hover:bg-blue-700 disabled:opacity-60 text-white rounded-lg text-sm font-medium transition-colors"
              >
                {loading ? 'Verifying…' : 'Verify'}
              </button>
              <button
                type="button"
                onClick={() => { setOtpMode(otpMode === 'totp' ? 'recovery' : 'totp'); setOtpCode(''); setError('') }}
                className="w-full text-xs text-blue-600 dark:text-blue-400 hover:underline"
              >
                {otpMode === 'totp' ? 'Use a recovery code instead' : 'Use authenticator app instead'}
              </button>
              <button
                type="button"
                onClick={() => { setStep('credentials'); setError(''); setOtpCode(''); setOtpMode('totp') }}
                className="w-full py-2 text-sm text-slate-500 dark:text-slate-400 hover:text-slate-700 dark:hover:text-slate-200"
              >
                ← Back
              </button>
            </form>
          </>
        )}
      </div>
    </div>
  )
}
