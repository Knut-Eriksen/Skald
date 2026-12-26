import { Icon } from './ui'

export default function Ask({ value, onChange, onSubmit, onClear, busy, error }: {
  value: string
  onChange: (v: string) => void
  onSubmit: () => void
  onClear: () => void
  busy?: boolean
  error?: string | null
}) {
  return (
    <form
      className="ask"
      role="search"
      onSubmit={(e) => {
        e.preventDefault()
        if (value.trim() && !busy) onSubmit()
      }}
    >
      <div className="ask-row">
        <Icon name="sparkle" />
        <input
          value={value}
          onChange={(e) => onChange(e.target.value)}
          maxLength={300}
          placeholder="A Christmas movie, or like Train Dreams…"
          aria-label="Ask Mimir for a film"
          enterKeyHint="search"
          autoComplete="off"
        />
        {value && !busy && (
          <button type="button" className="btn icon small ghost" onClick={onClear} aria-label="Clear request">
            <Icon name="close" />
          </button>
        )}
        <button className="btn small" disabled={busy || !value.trim()}>
          {busy ? 'Asking…' : 'Ask'}
        </button>
      </div>
      {error && <p role="alert">{error}</p>}
    </form>
  )
}
