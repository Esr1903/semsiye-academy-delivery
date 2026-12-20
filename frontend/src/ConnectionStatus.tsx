import { useEffect, useState } from 'react'
import { RefreshCw, Server, ServerOff } from 'lucide-react'

type Connection =
  | { state: 'loading' }
  | { state: 'success'; version: string; checkedAt: string }
  | { state: 'error' }

async function readVersion(signal: AbortSignal): Promise<string> {
  const response = await fetch('/api/health', { signal, cache: 'no-store' })
  if (!response.ok) throw new Error('Sunucu isteği başarısız.')

  const data = await response.json()
  if (data?.status !== 'ok' || data.service !== 'semsiye-academy' ||
      typeof data.version !== 'string' || !data.version.trim()) {
    throw new Error('Beklenmeyen sağlık yanıtı.')
  }
  return data.version
}

export default function ConnectionStatus() {
  const [connection, setConnection] = useState<Connection>({ state: 'loading' })
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    const timeout = window.setTimeout(() => controller.abort(), 5000)
    let active = true

    readVersion(controller.signal)
      .then((version) => {
        if (active) {
          const checkedAt = new Date().toLocaleTimeString('tr-TR')
          setConnection({ state: 'success', version, checkedAt })
        }
      })
      .catch(() => {
        if (active) setConnection({ state: 'error' })
      })
      .finally(() => window.clearTimeout(timeout))

    return () => {
      active = false
      window.clearTimeout(timeout)
      controller.abort()
    }
  }, [attempt])

  function retry() {
    setConnection({ state: 'loading' })
    setAttempt((previous) => previous + 1)
  }

  const loading = connection.state === 'loading'
  const failed = connection.state === 'error'
  const Icon = failed ? ServerOff : Server

  return (
    <section aria-label="Bağlantı durumu"
      className="flex flex-col gap-5 rounded-2xl border border-forest/20 bg-white/40 p-5 sm:flex-row sm:items-center sm:justify-between sm:px-8 sm:py-6">
      <div role="status" aria-atomic="true" className="flex items-center gap-4 sm:gap-5">
        <span className={`grid size-12 shrink-0 place-items-center rounded-full sm:size-14 ${
          failed ? 'bg-[#f6dfce] text-[#893c20]' : 'bg-[#e1ebd5]'
        }`}>
          <Icon aria-hidden="true" size={24} strokeWidth={1.7} />
        </span>
        <div>
          <h2 className={`flex items-center gap-2 font-semibold sm:text-lg ${failed ? 'text-[#893c20]' : ''}`}>
            {loading && 'Bağlantı kontrol ediliyor…'}
            {failed && 'Sunucuya bağlanılamadı'}
            {connection.state === 'success' && <>Sunucuya bağlandı<span className="status-dot" /></>}
          </h2>
          <p className="mt-1 text-sm text-[#526258]">
            {loading && 'Sunucudan yanıt bekleniyor.'}
            {failed && 'Sunucuyu başlatıp tekrar dene.'}
            {connection.state === 'success' && (
              <>API v{connection.version} <span className="mx-1">·</span> Son kontrol {connection.checkedAt}</>
            )}
          </p>
        </div>
      </div>
      <button type="button" disabled={loading} onClick={retry}
        className="flex min-h-12 shrink-0 items-center justify-center gap-3 rounded-xl bg-forest px-6 text-[0.9375rem] font-semibold text-cream transition-colors hover:bg-[#234332] focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-forest disabled:cursor-wait disabled:opacity-75">
        <RefreshCw aria-hidden="true" size={17} className={loading ? 'motion-safe:animate-spin' : ''} />
        Yeniden kontrol et
      </button>
    </section>
  )
}
