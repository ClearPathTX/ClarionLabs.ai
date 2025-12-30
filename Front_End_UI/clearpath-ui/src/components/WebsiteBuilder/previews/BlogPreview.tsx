/**
 * BlogPreview - Preview component for blog post grid/list
 */
import { Calendar, User, ArrowRight } from 'lucide-react'

interface BlogPreviewProps {
  content: any
  settings?: any
}

export const BlogPreview = ({ content, settings }: BlogPreviewProps) => {
  const columns = settings?.columns || 3
  const bgStyle: React.CSSProperties = settings?.backgroundColor
    ? { backgroundColor: settings.backgroundColor }
    : {}

  const posts = content.posts || [
    { title: 'Getting Started', excerpt: 'Learn the basics of our platform...', author: 'John Doe', date: 'Dec 10, 2024', image: '' },
    { title: 'Best Practices', excerpt: 'Tips and tricks for better results...', author: 'Jane Smith', date: 'Dec 8, 2024', image: '' },
    { title: 'New Features', excerpt: 'Check out our latest updates...', author: 'Mike Johnson', date: 'Dec 5, 2024', image: '' },
  ]

  const gridColsMap: Record<number, string> = {
    1: 'grid-cols-1',
    2: 'grid-cols-2',
    3: 'grid-cols-3',
    4: 'grid-cols-4',
  }
  const gridCols = gridColsMap[columns] || 'grid-cols-3'

  return (
    <div className={`py-8 px-6 ${!settings?.backgroundColor ? 'bg-base-100' : ''}`} style={bgStyle}>
      <div className="flex justify-between items-center mb-6">
        <div>
          <h2 className="text-2xl font-bold text-base-content">{content.title || 'Latest Posts'}</h2>
          <p className="text-base-content/70 mt-1">{content.subtitle || 'Stay updated with our latest news'}</p>
        </div>
        <button className="btn btn-ghost btn-sm gap-1">
          View All <ArrowRight className="w-4 h-4" />
        </button>
      </div>
      <div className={`grid ${gridCols} gap-6`}>
        {posts.map((post: any, i: number) => (
          <div key={i} className="card bg-base-200 overflow-hidden group cursor-pointer">
            <div className="aspect-video bg-base-300" />
            <div className="card-body p-4">
              <h3 className="font-bold text-base-content group-hover:text-primary transition-colors">{post.title}</h3>
              <p className="text-sm text-base-content/60 line-clamp-2">{post.excerpt}</p>
              <div className="flex items-center gap-4 mt-3 text-xs text-base-content/50">
                <span className="flex items-center gap-1">
                  <User className="w-3 h-3" /> {post.author}
                </span>
                <span className="flex items-center gap-1">
                  <Calendar className="w-3 h-3" /> {post.date}
                </span>
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}

export default BlogPreview
