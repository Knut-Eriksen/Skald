import { motion } from 'motion/react'
import { fmtRuntime, type Pick } from './api'
import Poster from './Poster'
import { Icon, stars } from './ui'

const ease = [0.23, 1, 0.32, 1] as const

export default function Card({ pick, onClick, i, rank }: { pick: Pick; onClick: () => void; i: number; rank: number }) {
  const f = pick.film
  return (
    <motion.button
      className="card"
      onClick={onClick}
      initial={{ opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.35, delay: Math.min(i, 10) * 0.025, ease }}
    >
      <div className="poster">
        <Poster film={f} />
        <span className="badge" title={`${pick.match}% taste match`}>#{rank}</span>
        <span className="src" title={pick.source === 'watchlist' ? 'On a watchlist' : 'New find'}>
          <Icon name={pick.source === 'watchlist' ? 'bookmark' : 'sparkle'} />
        </span>
        <div className="overlay">
          {pick.reasons.slice(0, 2).map((r) => (
            <div key={r.text}>{r.text}</div>
          ))}
        </div>
      </div>
      <div>
        <div className="t">{f.title}</div>
        <div className="s">
          {[f.year, fmtRuntime(f.runtime), f.rating ? `★ ${stars(f.rating)}` : null].filter(Boolean).join('  ·  ')}
        </div>
      </div>
    </motion.button>
  )
}
