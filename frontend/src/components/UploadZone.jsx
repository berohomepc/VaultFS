import { useRef, useState } from 'react'
import { Upload } from 'lucide-react'
import api from '../api/client'

export default function UploadZone({ currentPath, shareId, onUploaded }) {
  const inputRef = useRef()
  const [dragging, setDragging] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [progress, setProgress] = useState(null)

  const upload = async (fileList) => {
    if (!fileList?.length) return
    setUploading(true)
    setProgress(0)
    const form = new FormData()
    for (const f of fileList) form.append('files', f)
    try {
      await api.post(`/files/upload?path=${encodeURIComponent(currentPath)}${shareId ? `&share_id=${shareId}` : ''}`, form, {
        headers: { 'Content-Type': 'multipart/form-data' },
        onUploadProgress: (e) => setProgress(Math.round((e.loaded / e.total) * 100)),
      })
      onUploaded?.()
    } finally {
      setUploading(false)
      setProgress(null)
    }
  }

  const onDrop = (e) => {
    e.preventDefault()
    setDragging(false)
    upload(e.dataTransfer.files)
  }

  return (
    <div
      onDragEnter={() => setDragging(true)}
      onDragLeave={() => setDragging(false)}
      onDragOver={(e) => e.preventDefault()}
      onDrop={onDrop}
      className={`border-2 border-dashed rounded-lg px-6 py-4 text-center transition-colors ${
        dragging
          ? 'border-blue-400 bg-blue-50 dark:bg-blue-950/30'
          : 'border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900'
      }`}
    >
      <input
        ref={inputRef}
        type="file"
        multiple
        className="hidden"
        onChange={(e) => upload(e.target.files)}
      />

      {uploading ? (
        <div className="space-y-2">
          <p className="text-sm text-slate-600 dark:text-slate-400">Uploading… {progress}%</p>
          <div className="w-full bg-slate-200 dark:bg-slate-700 rounded-full h-1.5">
            <div
              className="bg-blue-500 h-1.5 rounded-full transition-all"
              style={{ width: `${progress}%` }}
            />
          </div>
        </div>
      ) : (
        <div className="flex items-center justify-center gap-2 text-sm text-slate-500 dark:text-slate-400">
          <Upload size={16} />
          <span>Drop files here or</span>
          <button
            onClick={() => inputRef.current.click()}
            className="text-blue-600 dark:text-blue-400 hover:underline font-medium"
          >
            browse
          </button>
        </div>
      )}
    </div>
  )
}
