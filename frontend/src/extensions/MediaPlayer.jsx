import { useAuthStore } from '../stores/authStore'
import { registry } from './registry'

function MediaPlayer({ file, shareId }) {
  const token = useAuthStore((s) => s.accessToken)
  const src = `/api/ext/mediaplayer/stream/${file.path}?token=${token}${shareId ? `&share_id=${shareId}` : ''}`
  const isAudio = file.mime_type?.startsWith('audio/')

  return (
    <div className="p-4 bg-black flex items-center justify-center">
      {isAudio ? (
        <audio
          controls
          src={src}
          className="w-full"
          controlsList="nodownload"
        />
      ) : (
        <video
          controls
          src={src}
          className="max-h-[70vh] max-w-full"
          controlsList="nodownload"
        >
          Your browser does not support video playback.
        </video>
      )}
    </div>
  )
}

registry.register({
  name: 'mediaplayer',
  handles: ['video/*', 'audio/*'],
  component: MediaPlayer,
})

export default MediaPlayer
