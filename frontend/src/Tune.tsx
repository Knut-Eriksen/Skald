import { motion } from 'motion/react'
import type { Answers } from './api'
import { steps } from './Quiz'
import { Icon, Overlay } from './ui'

const drawerEase = [0.32, 0.72, 0, 1] as const

export default function Tune({ open, onClose, answers, onChange }: { open: boolean; onClose: () => void; answers: Answers; onChange: (a: Answers) => void }) {
  return (
    <Overlay open={open} onClose={onClose}>
      <motion.aside className="drawer" initial={{ x: '100%' }} animate={{ x: 0, transition: { duration: 0.4, ease: drawerEase } }} exit={{ x: '100%', transition: { duration: 0.25, ease: drawerEase } }} aria-label="Adjust the vibe">
        <header>
          <h3 className="display">Adjust the vibe</h3>
          <button className="btn icon small ghost" onClick={onClose} aria-label="Close">
            <Icon name="close" />
          </button>
        </header>
        <div className="body">
          {steps().map((s) => (
            <section key={s.key}>
              <span className="eyebrow">{s.eyebrow}</span>
              <div className="pills">
                {s.options.map((o) => {
                  const cur = answers[s.key]
                  const on = s.multi ? (cur as string[]).includes(o.v as string) : cur === o.v
                  return (
                    <button
                      key={String(o.v)}
                      className="pill"
                      aria-pressed={on}
                      onClick={() => {
                        if (s.multi) {
                          const arr = cur as string[]
                          const v = o.v as string
                          onChange({ ...answers, ask: '', [s.key]: on ? arr.filter((x) => x !== v) : [...arr, v].slice(-s.multi) })
                        } else onChange({ ...answers, [s.key]: o.v })
                      }}
                    >
                      {o.label}
                    </button>
                  )
                })}
              </div>
            </section>
          ))}
        </div>
        <footer>
          <span>Picks update as you tap.</span>
          <button className="btn small primary" onClick={onClose}>Done</button>
        </footer>
      </motion.aside>
    </Overlay>
  )
}
