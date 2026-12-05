import { useRef, useState } from 'react'
import { api } from '../api.js'

// Upload a CSV/XLSX, optionally strip personal columns, and preview the first rows.
export default function DataPanel({ sessionId, dataset, onUploaded, disabled, hasVersions }) {
  const [file, setFile] = useState(null)
  const [stripPii, setStripPii] = useState(true)
  const [uploading, setUploading] = useState(false)
  const [error, setError] = useState(null)
  const inputRef = useRef(null)

  async function upload(chosen, strip) {
    if (!chosen || !sessionId) return
    if (hasVersions && !window.confirm('Replacing the data starts a new thread (current versions are cleared). Continue?')) return
    setUploading(true)
    setError(null)
    try {
      onUploaded(await api.upload(sessionId, chosen, strip))
    } catch (err) {
      setError(err.message)
    } finally {
      setUploading(false)
    }
  }

  function chooseFile(e) {
    const chosen = e.target.files?.[0]
    e.target.value = '' // allow choosing the same file again later
    setFile(chosen ?? null)
    upload(chosen, stripPii)
  }

  function toggleStrip(e) {
    setStripPii(e.target.checked)
    if (file) upload(file, e.target.checked) // re-process the same file with the new setting
  }

  const stripped = Object.entries(dataset?.stripped_columns ?? {})
  const detected = Object.entries(dataset?.pii_detected_not_stripped ?? {})

  return (
    <section className="panel data-panel" data-testid="data-panel">
      <div className="panel-title">
        <h2>Dataset</h2>
        {dataset && <span className="pill">{dataset.dataset_name} · {dataset.preview.row_count.toLocaleString()} rows</span>}
      </div>

      <div className="upload-row">
        <button type="button" onClick={() => inputRef.current?.click()} disabled={disabled || uploading}>
          {uploading ? 'Uploading...' : dataset ? 'Replace file' : 'Choose CSV or XLSX'}
        </button>
        <input ref={inputRef} type="file" accept=".csv,.xlsx,.xls" hidden onChange={chooseFile}
               data-testid="file-input" />
        <label className="checkbox">
          <input type="checkbox" checked={stripPii} onChange={toggleStrip} data-testid="strip-pii" />
          Strip names and contact columns
        </label>
      </div>

      {error && <div className="error-box">{error}</div>}
      {stripped.length > 0 && (
        <p className="notice ok">Removed before analysis: {stripped.map(([c, why]) => `${c} (${why})`).join(', ')}</p>
      )}
      {detected.length > 0 && (
        <p className="notice warn">
          Possible personal data kept: {detected.map(([c, why]) => `${c} (${why})`).join(', ')}.
          Reports still show aggregates only.
        </p>
      )}

      {dataset && <DataPreview preview={dataset.preview} />}
    </section>
  )
}

function DataPreview({ preview }) {
  return (
    <div className="table-scroll" data-testid="data-preview">
      <table className="preview-table">
        <thead>
          <tr>{preview.columns.map((c) => <th key={c}>{c}</th>)}</tr>
        </thead>
        <tbody>
          {preview.rows.map((row, i) => (
            <tr key={i}>
              {row.map((v, j) => <td key={j} className={v === null ? 'missing' : ''}>{v === null ? '—' : String(v)}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
      <p className="meta">Showing first {preview.rows.length} of {preview.row_count.toLocaleString()} rows.</p>
    </div>
  )
}
