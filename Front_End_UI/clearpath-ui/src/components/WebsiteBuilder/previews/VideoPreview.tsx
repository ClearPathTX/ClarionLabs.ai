/**
 * VideoPreview - Preview component for video embeds
 * Supports YouTube, Vimeo, and direct video URLs
 */
import { Play } from 'lucide-react'

interface VideoPreviewProps {
  content: any
  settings?: any
}

// Helper to extract video ID and platform from URL
const parseVideoUrl = (url: string): { platform: 'youtube' | 'vimeo' | 'direct' | null; videoId: string | null } => {
  if (!url) return { platform: null, videoId: null }

  // YouTube patterns
  const youtubeMatch = url.match(/(?:youtube\.com\/(?:watch\?v=|embed\/|v\/)|youtu\.be\/)([a-zA-Z0-9_-]{11})/)
  if (youtubeMatch) {
    return { platform: 'youtube', videoId: youtubeMatch[1] }
  }

  // Vimeo patterns
  const vimeoMatch = url.match(/(?:vimeo\.com\/|player\.vimeo\.com\/video\/)(\d+)/)
  if (vimeoMatch) {
    return { platform: 'vimeo', videoId: vimeoMatch[1] }
  }

  // Direct video file
  if (url.match(/\.(mp4|webm|ogg)(\?|$)/i)) {
    return { platform: 'direct', videoId: url }
  }

  return { platform: null, videoId: null }
}

// Component to render the actual video embed
const VideoEmbed = ({ url, thumbnail }: { url: string; thumbnail?: string }) => {
  const { platform, videoId } = parseVideoUrl(url)

  if (platform === 'youtube' && videoId) {
    return (
      <iframe
        className="w-full h-full absolute inset-0"
        src={`https://www.youtube.com/embed/${videoId}?rel=0`}
        title="YouTube video"
        frameBorder="0"
        allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
        allowFullScreen
      />
    )
  }

  if (platform === 'vimeo' && videoId) {
    return (
      <iframe
        className="w-full h-full absolute inset-0"
        src={`https://player.vimeo.com/video/${videoId}`}
        title="Vimeo video"
        frameBorder="0"
        allow="autoplay; fullscreen; picture-in-picture"
        allowFullScreen
      />
    )
  }

  if (platform === 'direct' && videoId) {
    return (
      <video
        className="w-full h-full absolute inset-0 object-cover"
        controls
        poster={thumbnail}
      >
        <source src={videoId} type="video/mp4" />
        Your browser does not support the video tag.
      </video>
    )
  }

  // Placeholder when no valid URL
  return (
    <div className="absolute inset-0 flex items-center justify-center flex-col gap-2">
      <button className="btn btn-primary btn-circle btn-lg">
        <Play className="w-6 h-6 ml-0.5" />
      </button>
      <div className="text-sm text-base-content/60">
        Add a YouTube, Vimeo, or video URL
      </div>
    </div>
  )
}

export const VideoPreview = ({ content, settings }: VideoPreviewProps) => {
  const variant = settings?.variant || 'embedded'
  const bgStyle: React.CSSProperties = settings?.backgroundColor
    ? { backgroundColor: settings.backgroundColor }
    : {}

  if (variant === 'background') {
    const { platform, videoId } = parseVideoUrl(content.videoUrl || '')
    const hasVideo = platform === 'youtube' && videoId

    return (
      <div className="relative min-h-[300px] rounded-lg overflow-hidden bg-neutral">
        {hasVideo ? (
          <iframe
            className="absolute inset-0 w-full h-full pointer-events-none"
            src={`https://www.youtube.com/embed/${videoId}?autoplay=1&mute=1&loop=1&playlist=${videoId}&controls=0&showinfo=0`}
            title="Background video"
            frameBorder="0"
            allow="autoplay"
          />
        ) : (
          <div className="absolute inset-0 flex items-center justify-center">
            <div className="text-neutral-content/30 text-sm">Add YouTube URL for background video</div>
          </div>
        )}
        <div className="absolute inset-0 bg-black/40" />
        <div className="relative z-10 flex flex-col items-center justify-center min-h-[300px] px-8 text-center">
          <h2 className="text-3xl font-bold text-white mb-4">{content.title || 'Watch Our Story'}</h2>
          <p className="text-white/80 mb-6 max-w-xl">{content.description || 'Discover what makes us different'}</p>
          <button className="btn btn-primary btn-circle btn-lg">
            <Play className="w-6 h-6" />
          </button>
        </div>
      </div>
    )
  }

  if (variant === 'grid') {
    const videos = content.videos || [
      { title: 'Video 1', url: '', thumbnail: '' },
      { title: 'Video 2', url: '', thumbnail: '' },
      { title: 'Video 3', url: '', thumbnail: '' },
    ]
    return (
      <div className={`py-8 px-6 ${!settings?.backgroundColor ? 'bg-base-100' : ''}`} style={bgStyle}>
        <h2 className="text-2xl font-bold text-base-content text-center mb-6">{content.title || 'Our Videos'}</h2>
        <div className="grid grid-cols-3 gap-4">
          {videos.map((video: any, i: number) => {
            const { platform, videoId } = parseVideoUrl(video.url || '')
            const hasThumbnail = platform === 'youtube' && videoId

            return (
              <div key={i} className="relative aspect-video bg-base-300 rounded-lg group cursor-pointer overflow-hidden">
                {hasThumbnail ? (
                  <img
                    src={`https://img.youtube.com/vi/${videoId}/hqdefault.jpg`}
                    alt={video.title}
                    className="w-full h-full object-cover"
                  />
                ) : null}
                <div className="absolute inset-0 flex items-center justify-center bg-black/30 group-hover:bg-black/40 transition-colors">
                  <div className="w-12 h-12 bg-primary/90 rounded-full flex items-center justify-center group-hover:bg-primary transition-colors">
                    <Play className="w-5 h-5 text-primary-content ml-0.5" />
                  </div>
                </div>
                <div className="absolute bottom-2 left-2 text-sm text-white font-medium bg-black/50 px-2 py-1 rounded">
                  {video.title}
                </div>
              </div>
            )
          })}
        </div>
      </div>
    )
  }

  // Default embedded variant
  return (
    <div className={`py-8 px-6 ${!settings?.backgroundColor ? 'bg-base-100' : ''}`} style={bgStyle}>
      <div className="text-center mb-6">
        <h2 className="text-2xl font-bold text-base-content">{content.title || 'Watch Our Video'}</h2>
        <p className="text-base-content/70 mt-2">{content.description || 'Learn more about what we do'}</p>
      </div>
      <div className="max-w-3xl mx-auto">
        <div className="relative aspect-video bg-base-300 rounded-lg overflow-hidden">
          <VideoEmbed url={content.videoUrl || ''} thumbnail={content.thumbnail} />
        </div>
      </div>
    </div>
  )
}

export default VideoPreview
