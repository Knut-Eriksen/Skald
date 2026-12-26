import { AnimatePresence, motion } from 'motion/react'
import { useEffect, useState } from 'react'
import { api, fmtRuntime, type Member, type Pick, type Service } from './api'
import Poster from './Poster'
import { Avatar, Icon, stars } from './ui'

const ease = [0.23, 1, 0.32, 1] as const
const reasonIcon = { watchlist: 'bookmark', taste: 'heart', vibe: 'sparkle' } as const

function WhereToWatch({ slug }: { slug: string }) {
  const [data, setData] = useState<{ services: Service[]; country: string | null } | null>(null)
  useEffect(() => {
    let live = true
    setData(null)
    api.availability(slug).then((d) => live && setData(d)).catch(() => live && setData({ services: [], country: null }))
    return () => {
      live = false
    }
  }, [slug])
  if (!data) return <div className="services"><span className="spin" /></div>
  if (!data.services.length) return null
  const order = (s: Service) => (s.kinds.includes('stream') || s.kinds.includes('free') ? 0 : 1)
  return (
    <motion.div className="services" initial={{ opacity: 0 }} animate={{ opacity: 1 }}>
      <span className="eyebrow">Watch{data.country ? ` in ${data.country}` : ''}</span>
      {[...data.services].sort((a, b) => order(a) - order(b)).slice(0, 6).map((s) => (
        <a key={s.name} className="service" href={s.url} target="_blank" rel="noreferrer noopener">
          {s.icon && <img src={s.icon} alt="" />}
          {s.name}
          <span className="kind">{s.kinds.includes('stream') ? 'Stream' : s.kinds.includes('free') ? 'Free' : s.kinds.includes('rent') ? 'Rent' : s.kinds[0] ?? ''}</span>
        </a>
      ))}
    </motion.div>
  )
}

export default function Hero({ pick, members, onTrailer, onSkip, skipLabel }: { pick: Pick; members: Member[]; onTrailer: () => void; onSkip: () => void; skipLabel: string }) {
  const f = pick.film
  const byName = Object.fromEntries(members.map((m) => [m.username, m]))
  const solo = members.length === 1
  return (
    <section className="hero">
      <AnimatePresence>
        <motion.div
          key={f.slug}
          className={`hero-bg ${f.backdrop ? '' : 'poster-fallback'}`}
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.6 }}
        >
          {(f.backdrop || f.poster) && (
            <motion.img
              src={f.backdrop || f.poster!}
              alt=""
              initial={{ scale: 1.08 }}
              animate={{ scale: 1 }}
              transition={{ duration: 12, ease: 'linear' }}
            />
          )}
        </motion.div>
      </AnimatePresence>

      <AnimatePresence mode="wait">
        <motion.div
          key={f.slug}
          className="hero-grid"
          initial="hidden"
          animate="show"
          exit="exit"
          variants={{ hidden: {}, show: { transition: { staggerChildren: 0.04 } }, exit: { opacity: 0, transition: { duration: 0.15 } } }}
        >
          <div className="hero-copy">
            {(['eyebrow', 'title', 'meta', 'tagline', 'syn', 'reasons', 'actions'] as const).map((part) => (
              <motion.div key={part} variants={{ hidden: { opacity: 0, y: 10 }, show: { opacity: 1, y: 0, transition: { duration: 0.32, ease } } }}>
                {part === 'eyebrow' && <span className="eyebrow accent">{skipLabel}</span>}
                {part === 'title' && <h1 className="display hero-title">{f.title}</h1>}
                {part === 'meta' && (
                  <div className="meta-row">
                    {f.year && <b>{f.year}</b>}
                    {f.directors[0] && (<><span className="dot" /><span>Directed by <b>{f.directors.slice(0, 2).join(' & ')}</b></span></>)}
                    {f.runtime && (<><span className="dot" /><span>{fmtRuntime(f.runtime)}</span></>)}
                    {f.rating && (<><span className="dot" /><span><span className="star">★</span> <b>{stars(f.rating)}</b> on Letterboxd</span></>)}
                    {f.genres.length > 0 && (<><span className="dot" /><span>{f.genres.slice(0, 3).join(', ')}</span></>)}
                  </div>
                )}
                {part === 'tagline' && f.tagline && <p className="tagline">{f.tagline}</p>}
                {part === 'syn' && f.synopsis && <p className="synopsis">{f.synopsis}</p>}
                {part === 'reasons' && pick.reasons.length > 0 && (
                  <ul className="reasons">
                    {pick.reasons.map((r) => (
                      <li key={r.text}>
                        <Icon name={reasonIcon[r.kind]} />
                        {r.text}
                      </li>
                    ))}
                  </ul>
                )}
                {part === 'actions' && (
                  <>
                    <div className="hero-actions">
                      {f.trailer && (
                        <button className="btn primary" onClick={onTrailer}>
                          <Icon name="play" /> Play trailer
                        </button>
                      )}
                      <a className="btn" href={`https://letterboxd.com/film/${f.slug}/`} target="_blank" rel="noreferrer noopener">
                        Letterboxd <Icon name="external" />
                      </a>
                      <button className="btn ghost" onClick={onSkip}>
                        <Icon name="shuffle" /> Not tonight
                      </button>
                    </div>
                    <WhereToWatch slug={f.slug} />
                  </>
                )}
              </motion.div>
            ))}
          </div>

          <motion.aside className="hero-side" variants={{ hidden: { opacity: 0, y: 12, scale: 0.98 }, show: { opacity: 1, y: 0, scale: 1, transition: { duration: 0.4, ease } } }}>
            <div className="poster">
              <Poster film={f} eager />
            </div>
            <div className="matchcard">
              <div className="big">
                <span className="eyebrow">{solo ? 'Taste match' : 'Group taste match'}</span>
                <strong>{pick.match}%</strong>
              </div>
              {!solo &&
                pick.members.map((m) => {
                  const p = byName[m.username]
                  return (
                    <div className="member-row" key={m.username}>
                      {p && <Avatar p={p} size={24} />}
                      <span className="name">{p?.display_name ?? m.username}</span>
                      {m.watchlisted && <Icon name="bookmark" className="bm" aria-label="On their watchlist" />}
                      <span className="meter"><div style={{ width: `${m.match}%` }} /></span>
                      <span className="pct">{m.match}</span>
                    </div>
                  )
                })}
              {solo && <div className="member-row" style={{ borderTop: 0, color: 'var(--muted)' }}>{pick.source === 'watchlist' ? 'From your watchlist' : 'A new find for you'}</div>}
            </div>
          </motion.aside>
        </motion.div>
      </AnimatePresence>
    </section>
  )
}
