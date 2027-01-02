import { lazy, Suspense, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { ArrowLeft, FlaskConical, RefreshCw } from 'lucide-react'
import { api, type Case, type CasePreview, type Health, type Sample } from './api'
import { Loading, Alert } from './shared'
import Queue from './Queue'
import Upload from './Upload'
import './style.css'

const Workspace = lazy(() => import('./Workspace'))
const screen = () => location.hash.match(/^#\/cases\/([\w-]+)$/)?.[1] || ''

function App() {
  const [id, setId] = useState(screen)
  const [cases, setCases] = useState<CasePreview[]>([])
  const [samples, setSamples] = useState<Sample[]>([])
  const [item, setItem] = useState<Case>()
  const [upload, setUpload] = useState<Sample | null>()
  const [health, setHealth] = useState<Health>()
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [reload, setReload] = useState(0)
  useEffect(() => {
    function navigate() {
      setId(screen())
      window.scrollTo(0, 0)
    }
    window.addEventListener('hashchange', navigate)
    return () => window.removeEventListener('hashchange', navigate)
  }, [])
  useEffect(() => {
    let active = true
    setError('')
    setLoading(true)
    api<Health>('/health')
      .then((h) => {
        if (active) setHealth(h)
      })
      .catch(() => {
        if (active) setHealth(undefined)
      })
    async function load() {
      try {
        if (id) {
          const data = await api<Case>('/cases/' + id)
          if (active) {
            setItem(data)
            document.title = data.name + ' · CreditLens'
          }
        } else {
          const [records, examples] = await Promise.all([api<CasePreview[]>('/cases'), api<Sample[]>('/samples')])
          if (active) {
            setCases(records)
            setSamples(examples)
            document.title = 'CreditLens · Review queue'
          }
        }
      } catch (e) {
        if (active) setError((e as Error).message)
      } finally {
        if (active) setLoading(false)
      }
    }
    load()
    return () => {
      active = false
    }
  }, [id, reload])
  return (
    <>
      <header className="top">
        <div className="spread">
          <div className="inline">
            <a className="brand" href="#/">
              <img src="/mark.svg" width="34" height="34" alt="" />
              CreditLens
            </a>
            <span className="product">Loan underwriting</span>
          </div>
          <div className="inline">
            <span className="synthetic inline">
              <FlaskConical size={15} />
              Synthetic data only
            </span>
            {!!health && (
              <span
                className={'provider' + (health.providers.length ? '' : ' offline')}
                title={
                  'Inference: ' +
                  (health.providers.join(', ') || 'none configured') +
                  (health.version ? ' · Build ' + health.version.slice(0, 7) : '')
                }
              >
                {health.providers.join(' · ') || 'No AI provider'}
              </span>
            )}
          </div>
        </div>
      </header>
      {error ? (
        <main className="empty">
          <Alert>{error}</Alert>
          <button className="secondary" onClick={() => setReload((n) => n + 1)}>
            <RefreshCw size={15} />
            Retry
          </button>
          {id && (
            <a className="link" href="#/">
              <ArrowLeft size={15} />
              Back to queue
            </a>
          )}
        </main>
      ) : loading ? (
        <Loading>Loading {id ? 'application' : 'queue'}…</Loading>
      ) : id ? (
        item?.id === id && (
          <Suspense fallback={<Loading>Opening review…</Loading>}>
            <Workspace key={id} item={item} update={setItem} />
          </Suspense>
        )
      ) : (
        <Queue cases={cases} samples={samples} start={setUpload} />
      )}
      {upload !== undefined && (
        <Upload
          sample={upload}
          offline={!!health && !health.providers.length}
          existing={cases}
          close={() => setUpload(undefined)}
          open={(record) => {
            setUpload(undefined)
            location.hash = '#/cases/' + encodeURIComponent(record.id)
          }}
        />
      )}
    </>
  )
}

createRoot(document.getElementById('root')!).render(<App />)
