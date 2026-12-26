import { useState } from 'react'
import type { Film } from './api'

export default function Poster({ film, eager }: { film: Film; eager?: boolean }) {
  const [broken, setBroken] = useState(false)
  return film.poster && !broken ? (
    <img src={film.poster} alt={`${film.title} poster`} loading={eager ? 'eager' : 'lazy'} onError={() => setBroken(true)} />
  ) : (
    <div className="no-poster">{film.title}</div>
  )
}
