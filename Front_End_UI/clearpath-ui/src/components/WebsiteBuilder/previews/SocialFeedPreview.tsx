/**
 * SocialFeedPreview - Preview component for social media embeds
 */
import { Instagram, Twitter, Facebook, Heart, MessageCircle, Share2 } from 'lucide-react'

interface SocialFeedPreviewProps {
  content: any
  settings?: any
}

export const SocialFeedPreview = ({ content, settings }: SocialFeedPreviewProps) => {
  const bgStyle: React.CSSProperties = settings?.backgroundColor
    ? { backgroundColor: settings.backgroundColor }
    : {}

  const platform = content.platform || 'instagram'
  const posts = content.posts || [
    { image: '', likes: 234, comments: 12 },
    { image: '', likes: 567, comments: 34 },
    { image: '', likes: 890, comments: 56 },
    { image: '', likes: 123, comments: 8 },
  ]

  const iconMap: Record<string, typeof Instagram> = {
    instagram: Instagram,
    twitter: Twitter,
    facebook: Facebook,
  }
  const PlatformIcon = iconMap[platform] || Instagram

  return (
    <div className={`py-8 px-6 ${!settings?.backgroundColor ? 'bg-base-100' : ''}`} style={bgStyle}>
      <div className="flex items-center justify-center gap-2 mb-6">
        <PlatformIcon className="w-6 h-6 text-primary" />
        <h2 className="text-2xl font-bold text-base-content">{content.title || 'Follow Us'}</h2>
      </div>
      <p className="text-center text-base-content/70 mb-6">
        {content.handle ? `@${content.handle}` : '@yourhandle'}
      </p>
      <div className="grid grid-cols-4 gap-2">
        {posts.slice(0, 8).map((post: any, i: number) => (
          <div key={i} className="aspect-square bg-base-300 rounded-lg relative group cursor-pointer overflow-hidden">
            <div className="absolute inset-0 bg-black/50 opacity-0 group-hover:opacity-100 transition-opacity flex items-center justify-center gap-3 text-white">
              <span className="flex items-center gap-1 text-sm">
                <Heart className="w-4 h-4" /> {post.likes}
              </span>
              <span className="flex items-center gap-1 text-sm">
                <MessageCircle className="w-4 h-4" /> {post.comments}
              </span>
            </div>
          </div>
        ))}
      </div>
      <div className="text-center mt-6">
        <button className="btn btn-outline btn-primary btn-sm gap-2">
          <Share2 className="w-4 h-4" />
          Follow on {platform.charAt(0).toUpperCase() + platform.slice(1)}
        </button>
      </div>
    </div>
  )
}

export default SocialFeedPreview
