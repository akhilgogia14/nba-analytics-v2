import { useEffect, useState } from 'react'
import App from './App.tsx'
import DocsPage from './DocsPage.tsx'
import { isAdvancedHash, pageFromHash } from './lib/pages.ts'
import PicksPage from './PicksPage.tsx'
import PlayersAdvancedPage from './PlayersAdvancedPage.tsx'
import PredictionsPage from './PredictionsPage.tsx'
import TeamsAdvancedPage from './TeamsAdvancedPage.tsx'
import TeamsPage from './TeamsPage.tsx'
import TodayPage from './TodayPage.tsx'

// The team and player pages are keyed by the address: a link or Back to another selection starts them from that address. (Their own
// choices are written with replaceState, which does not fire hashchange, so they are not restarted by them.)
/** Shows Today's games (the default), the Teams page ("#/teams"), the Players page ("#/players") or Predictions ("#/predictions"), by the address. */
export default function Root() {
  const read = () => ({ page: pageFromHash(window.location.hash), advanced: isAdvancedHash(window.location.hash), at: window.location.hash })
  const [route, setRoute] = useState(read)
  useEffect(() => {
    const onChange = () => setRoute(read())
    window.addEventListener('hashchange', onChange)
    return () => window.removeEventListener('hashchange', onChange)
  }, [])
  if (route.page === 'today') return <TodayPage />
  if (route.page === 'picks') return <PicksPage />
  if (route.page === 'docs') return <DocsPage />
  if (route.page === 'predictions') return <PredictionsPage key={route.at} />
  if (route.page === 'teams') return route.advanced ? <TeamsAdvancedPage key={route.at} /> : <TeamsPage key={route.at} />
  return route.advanced ? <PlayersAdvancedPage key={route.at} /> : <App key={route.at} />
}
