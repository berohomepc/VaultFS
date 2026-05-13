import { useQuery } from '@tanstack/react-query'
import api from '../api/client'
import { registry } from './registry'

function TextViewer({ file, shareId }) {
  const { data, isLoading, error } = useQuery({
    queryKey: ['ext', 'textviewer', file.path, shareId],
    queryFn: () =>
      api.get(`/ext/textviewer/content/${file.path}${shareId ? `?share_id=${shareId}` : ''}`).then((r) => r.data),
  })

  if (isLoading) return <p className="p-4 text-slate-500 text-sm">Loading…</p>
  if (error) return <p className="p-4 text-red-500 text-sm">Failed to load file</p>

  return (
    <pre className="p-4 text-sm font-mono text-slate-800 dark:text-slate-200 whitespace-pre-wrap overflow-auto max-h-[70vh]">
      {data}
    </pre>
  )
}

registry.register({
  name: 'textviewer',
  handles: [
    'text/*',
    'application/json',
    'application/xml',
    'application/javascript',
    'application/x-yaml',
  ],
  component: TextViewer,
})

export default TextViewer
