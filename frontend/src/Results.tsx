import { AnimatePresence, motion } from 'motion/react'
import { useEffect, useMemo, useState } from 'react'
import { api, type Answers, type Results as R } from './api'
import Ask from './Ask'
import Card from './Card'
import Hero from './Hero'
import Tune from './Tune'
import { Icon, Toast, TrailerModal } from './ui'

const ease = [0.23, 1, 0.32, 1] as const

type Filter = 'all' | 'watchlist' | 'discovery'

export default function Results({ data, answers, onAnswers, busy, mimir, askError }: { data: R; answers: Answers; onAnswers: (a: Answers) => void; busy: boolean; mimir: boolean; askError: string | null }) {
  const [ask, setAsk] = useState(answers.ask)
  useEffect(() => setAsk(answers.ask), [answers.ask]) // picking a mood in the drawer clears the request
  const [skipped, setSkipped] = useState<string[]>([])
  const [chosen, setChosen] = useState<string | null>(null)
  const [trailer, setTrailer] = useState<string | null>(null)
  const [tune, setTune] = useState(false)
  const [filter, setFilter] = useState<Filter>('all')
  const [streamOnly, setStreamOnly] = useState(false)
  const [streamable, setStreamable] = useState<Record<string, boolean>>({})
  const [checking, setChecking] = useState(false)

  // "Streaming now": look up availability for every pick (cached server-side for a day)
  useEffect(() => {
    if (!streamOnly) return
    const todo = data.picks.map((p) => p.film.slug).filter((s) => !(s in streamable))
    if (!todo.length) return
    let live = true
    setChecking(true)
    Promise.all(
      todo.map((s) =>
        api.availability(s).then(
          (a) => [s, !!a.unknown || a.services.some((x) => x.kinds.includes('stream') || x.kinds.includes('free'))] as const, // couldn't check: keep it
          () => [s, false] as const,
        ),
      ),
    ).then((rows) => {
      if (!live) return
      setStreamable((m) => ({ ...m, ...Object.fromEntries(rows) }))
      setChecking(false)
    })
    return () => {
      live = false
    }
  }, [streamOnly, data]) // eslint-disable-line react-hooks/exhaustive-deps
  const [toast, setToast] = useState<string | null>(null)
  const [pastHero, setPastHero] = useState(false)
  useEffect(() => {
    const onScroll = () => setPastHero(window.scrollY > window.innerHeight * 0.6)
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => window.removeEventListener('scroll', onScroll)
  }, [])
  const solo = data.members.length === 1

  // new results (re-tuned vibe) reset the hero
  useEffect(() => {
    setSkipped([])
    setChosen(null)
  }, [data])

  useEffect(() => {
    if (!toast) return
    const t = setTimeout(() => setToast(null), 2200)
    return () => clearTimeout(t)
  }, [toast])

  const available = data.picks.filter(
    (p) => !skipped.includes(p.film.slug) && (!streamOnly || checking || streamable[p.film.slug]),
  )
  const hero = (chosen && data.picks.find((p) => p.film.slug === chosen)) || available[0]
  const rest = useMemo(
    () => available.filter((p) => p !== hero && (filter === 'all' || p.source === filter)),
    [available, hero, filter],
  )
  const rank = hero ? data.picks.indexOf(hero) : 0

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement || trailer || tune) return
      if (e.key === 't' && hero?.film.trailer) setTrailer(hero.film.trailer)
      if (e.key === 'n') skip()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })

  const skip = () => {
    if (!hero) return
    setSkipped((s) => [...s, hero.film.slug])
    setChosen(null)
    setToast(`Skipped ${hero.film.title}`)
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }

  const askBox = mimir && (
    <div className="ask-top">
      <Ask
        value={ask}
        onChange={setAsk}
        onSubmit={() => onAnswers({ ...answers, ask: ask.trim(), moods: [] })}
        onClear={() => (answers.ask ? onAnswers({ ...answers, ask: '' }) : setAsk(''))}
        busy={busy && ask.trim() !== answers.ask}
        error={askError}
      />
    </div>
  )

  if (!hero) {
    return (
      <>
      {askBox}
      <section className="more" style={{ paddingTop: 190 }}>
        <div className="empty">
          <h3 className="display">{streamOnly ? 'None of these are streaming here.' : answers.ask ? `Nothing found for “${answers.ask}”.` : 'Nothing fits that exact vibe.'}</h3>
          <p>
            {streamOnly
              ? 'They’re all rent-or-buy where you are. Show everything, or loosen the vibe for more options.'
              : answers.ask
              ? 'Try asking another way, or loosen a filter like runtime or subtitles.'
              : 'Loosen a filter (runtime, era or subtitles usually does it) and the picks come straight back.'}
          </p>
          <div style={{ display: 'flex', gap: 10, justifyContent: 'center', marginTop: 20 }}>
            {streamOnly && (
              <button className="btn" onClick={() => setStreamOnly(false)}>
                Show everything
              </button>
            )}
            <button className="btn primary" onClick={() => setTune(true)}>
              <Icon name="sliders" /> Adjust the vibe
            </button>
          </div>
        </div>
        <Tune open={tune} onClose={() => setTune(false)} answers={answers} onChange={onAnswers} />
      </section>
      </>
    )
  }

  const label = rank === 0 ? (solo ? 'Your film tonight' : 'Tonight’s pick for all of you') : chosen ? `Pick #${rank + 1}` : 'Next up'

  return (
    <>
      {askBox}
      <Hero pick={hero} members={data.members} onTrailer={() => setTrailer(hero.film.trailer)} onSkip={skip} skipLabel={label} />

      <section className="more">
        <div className="more-head">
          <div>
            <span className="eyebrow">Also worth a look{busy && ' · updating…'}</span>
            <h3 className="display">{rest.length} more for {solo ? 'you' : 'the group'}</h3>
          </div>
          <div className="filters">
            {(['all', 'watchlist', 'discovery'] as Filter[]).map((f) => (
              <button key={f} className="seg" aria-pressed={filter === f} onClick={() => setFilter(f)}>
                {{ all: 'Everything', watchlist: solo ? 'My watchlist' : 'Watchlists', discovery: 'New finds' }[f]}
              </button>
            ))}
            <button className="seg" aria-pressed={streamOnly} onClick={() => setStreamOnly((v) => !v)}>
              {checking ? 'Checking services…' : 'Streaming now'}
            </button>
            <button className="seg" onClick={() => setTune(true)}>
              Adjust the vibe
            </button>
          </div>
        </div>
        {/* no layout animation: 120 cards animating layout on the main thread janks every filter toggle */}
        <div className="grid" style={{ opacity: busy ? 0.5 : 1, transition: 'opacity 200ms ease' }}>
            {rest.map((p, i) => (
              <Card
                key={p.film.slug}
                pick={p}
                i={i}
                rank={data.picks.indexOf(p) + 1}
                onClick={() => {
                  setChosen(p.film.slug)
                  window.scrollTo({ top: 0, behavior: 'smooth' })
                }}
              />
            ))}
        </div>
        {rest.length === 0 && <div className="empty">Nothing in this shelf with the current vibe.</div>}
        <p className="stats-line" style={{ marginTop: 56 }}>
          Weighed {data.stats.considered.toLocaleString()} films · {data.stats.watchlisted.toLocaleString()} from watchlists ·{' '}
          {data.stats.discovered.toLocaleString()} found through {solo ? 'your' : 'everyone’s'} favourites · Shortcuts:{' '}
          <span className="kbd">T</span> trailer <span className="kbd">N</span> not tonight
        </p>
      </section>

      <TrailerModal url={trailer} onClose={() => setTrailer(null)} />
      <Tune open={tune} onClose={() => setTune(false)} answers={answers} onChange={onAnswers} />
      <Toast text={toast} />
      <AnimatePresence>
        {pastHero && (
          <motion.button className="btn fab" onClick={() => setTune(true)} initial={{ opacity: 0, y: 16, scale: 0.96 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: 12, scale: 0.96 }} transition={{ duration: 0.22, ease }}>
            <Icon name="sliders" /> Adjust the vibe
          </motion.button>
        )}
      </AnimatePresence>
    </>
  )
}
