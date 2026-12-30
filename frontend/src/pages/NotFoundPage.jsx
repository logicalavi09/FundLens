import { Link } from 'react-router-dom'
import { PageHeader } from '../components/ui'

export default function NotFoundPage() {
  return (
    <div>
      <PageHeader title="Page not found" lead="The link may be outdated, or the page moved." />
      <div className="flex flex-wrap gap-3">
        <Link to="/" className="btn btn-primary">
          Back to home
        </Link>
        <Link to="/funds" className="btn btn-secondary">
          Explore funds
        </Link>
      </div>
    </div>
  )
}
