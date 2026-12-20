import { useEffect, useRef, useState } from 'react'
import {
  ArrowRight, ArrowUpRight, BadgeCheck, BookOpen, Building2, ChevronDown,
  ChevronLeft, ChevronRight, Globe2, MapPin, RotateCcw, Search, X,
} from 'lucide-react'
import campus from './campus.svg'
import './catalog.css'

type Observation = {
  value: string
  status: string
  url: string
  reviewed_at: string
  next_review_at: string
}
type Institution = {
  id: string
  name: string
  aliases: string[]
  locations: {country: string, label: string | null, geonames_id: number}[]
  websites: string[]
  observations: Record<string, Observation>
  ror_url: string
  modified: string
}
export type Result = {
  items: Institution[]
  total: number
  countries: Record<string, string>
  cities: string[]
  version: string
  page_size: number
}

const regions = { all: 'Tümü', domestic: 'Yurt içi', abroad: 'Yurt dışı' }
const initial = { level: '', area: '', q: '', region: 'all', country: '', city: '', verification: 'all', page: 1 }
export type CatalogQuery = typeof initial
const fields: Record<string, string> = {
  name: 'Kurum adı', city: 'Şehir', country: 'Ülke', code: 'Ülke kodu', domain: 'Alan adı',
}
const date = (value: string) => new Date(value).toLocaleDateString('tr-TR')
const count = (n: number) => n.toLocaleString('tr-TR')

function Details({ item, countries, close, program, demo }: {
  demo: boolean
  item: Institution, countries: Result['countries'], program: string, close: () => void,
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    dialog.current?.showModal()
  }, [])
  const observed = Object.keys(item.observations).length
  return (
    <dialog ref={dialog} aria-labelledby="detailTitle" onClose={close}>
      <button className="dismiss" aria-label="Kapat" onClick={() => dialog.current?.close()}><X /></button>
      <h2 id="detailTitle">{item.name}</h2>
      {!demo && <a className="exploreLink mt-4" href={'#firsatlar?ror=' + item.id + program}>Eğitim fırsatlarına git <ArrowRight /></a>}
      <a className="underline" href={'#plan?school=' + encodeURIComponent(item.name)}>Başvuru görevi oluştur</a>
      {observed > 0 && <section>
        <h3><BadgeCheck /> Son doğrulamada gözlendi</h3>
        <dl>{Object.entries(fields).map(([key, label]) => {
          const field = item.observations[key]
          return field && <div className="proof" key={key}>
            <dt>{label}</dt>
            <dd><a href={field.url} target="_blank" rel="noreferrer">{field.value} <ArrowUpRight /></a>
              <small>İnceleme {date(field.reviewed_at)} · Yeniden inceleme {date(field.next_review_at)}</small>
            </dd>
          </div>
        })}</dl>
      </section>}
      <h3><BookOpen /> ROR eğitim kurumu dizini</h3>
      <p>Bu bölümdeki bilgiler ROR kaydından alınmıştır. Dizin kaydı tek başına resmî doğrulama sağlamaz.</p>
      <dl>
        <dt>Konum</dt><dd>{item.locations.map(p =>
          [p.label, countries[p.country]].filter(Boolean).join(', ')).join(' · ')}</dd>
        <dt>Diğer adlar ve kısaltmalar</dt><dd>{item.aliases.join(' · ') || 'Belirtilmemiş'}</dd>
        <dt>Kurumsal web adresi</dt>
        <dd>{item.websites.length ? item.websites.map(url =>
          <a key={url} href={url} target="_blank" rel="noreferrer">{url} <ArrowUpRight /></a>
        ) : 'Belirtilmemiş'}</dd>
        <dt>ROR kaydı · Son değişiklik {date(item.modified)}</dt>
        <dd><a href={item.ror_url} target="_blank" rel="noreferrer">{item.ror_url} <ArrowUpRight /></a></dd>
      </dl>
    </dialog>
  )
}

function Card({ item, countries, open }: {
  item: Institution, countries: Result['countries'], open: () => void,
}) {
  const observed = Object.keys(item.observations).length
  return <article className="school">
    <div className="cardTop">
      <svg viewBox="0 0 96 64" width="86" height="58" aria-hidden="true">
        <use href={import.meta.env.BASE_URL + 'schools.svg#' + (Number(item.id.slice(-2)) % 3)} />
      </svg>
      {observed > 0 ? <span className="badge"><BadgeCheck />{observed} alan doğrulandı</span>
        : <span className="badge plain"><BookOpen />Dizin kaydı</span>}
    </div>
    <h2><button onClick={open}>{item.name}</button></h2>
    <p><MapPin />{item.locations.map(p => [p.label, countries[p.country]].filter(Boolean).join(', ')).join(' · ')}</p>
    <div className="cardBottom">
      <a href={item.ror_url} target="_blank" rel="noreferrer">ROR eğitim dizini <ArrowUpRight /></a>
      <span>İncele <ArrowRight /></span>
    </div>
  </article>
}

async function searchApi(filter: CatalogQuery, signal: AbortSignal): Promise<Result> {
  const params = new URLSearchParams({ ...filter, page: String(filter.page) })
  const response = await fetch('/api/universities?' + params, { signal })
  if (!response.ok) throw new Error()
  return response.json()
}

export default function Catalog() {
  return <CatalogView search={searchApi} />
}

export function CatalogView({ search, demo = false }: { search: typeof searchApi, demo?: boolean }) {
  const [filter, setFilter] = useState(initial)
  const [data, setData] = useState<Result>()
  const [state, setState] = useState('loading')
  const [selected, setSelected] = useState<Institution>()
  const results = useRef<HTMLDivElement>(null)
  const [countries, setCountries] = useState<Result['countries']>({})
  const change = (values: Partial<typeof initial>) => {
    setState('loading')
    setFilter({ ...filter, page: 1, ...values })
  }
  useEffect(() => {
    const controller = new AbortController()
    const timer = window.setTimeout(async () => {
      try {
        const result = await search(filter, controller.signal)
        if (!controller.signal.aborted) {
          setCountries(previous => ({ ...previous, ...result.countries }))
          setData(result)
          setState('ready')
        }
      } catch {
        if (!controller.signal.aborted) setState('error')
      }
    }, filter.q ? 220 : 0)
    return () => { clearTimeout(timer); controller.abort() }
  }, [filter, search])

  const pages = data ? Math.ceil(data.total / data.page_size) : 0
  function navigate(page: number) {
    change({ page })
    results.current?.scrollIntoView({ block: 'start' })
  }
  return <main className="catalog">
    <section className="intro">
      <div>
        <p className="eyebrow">Eğitim atlası</p>
        <h1>Üniversite <em>Keşfi</em></h1>
        <p>9 ülkedeki üniversiteleri ve diğer eğitim kurumlarını keşfet.</p>
      </div>
      <img src={campus} alt="" />
    </section>

    <section aria-label="Katalog filtreleri" className="filters">
      <label className="searchBox"><Search />
        <input aria-label="Kurum ara" type="search" maxLength={150}
          placeholder="Kurum adı veya kısaltma ara" value={filter.q}
          onChange={e => change({ q: e.target.value })} />
      </label>
      <label><Globe2 />
        <select aria-label="Ülke" disabled={state === 'loading'} value={filter.country} onChange={e => change({ country: e.target.value, city: '' })}>
          <option value="">Tüm ülkeler</option>
          {Object.entries(data?.countries ?? {}).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
        </select><ChevronDown />
      </label>
      <label><Building2 />
        <select aria-label="Şehir" disabled={state === 'loading'} value={filter.city} onChange={e => change({ city: e.target.value })}>
          <option value="">Tüm şehirler</option>
          {data?.cities.map(c => <option key={c}>{c}</option>)}
        </select><ChevronDown />
      </label>
      <button onClick={() => change(initial)}><RotateCcw /> Sıfırla</button>
    </section>

    {!demo && <div className="programFilters">
      <label>Derece<select value={filter.level} onChange={e => change({level:e.target.value, city:''})}>
        <option value="">Tüm dereceler</option><option>Lisans</option><option>Yüksek lisans</option><option>Doktora</option>
      </select></label>
      <label>Program alanı<select value={filter.area} onChange={e => change({area:e.target.value, city:''})}>
        <option value="">Tüm alanlar</option><option>Bilgisayar mühendisliği</option><option>Veri bilimi</option>
      </select></label>
      <small>Bu iki filtre yalnız kaynaklı program kayıtlarını tarar.</small>
    </div>}
    <div className="toolbar" ref={results}>
      <div className="regions" role="group" aria-label="Bölge">
        {Object.entries(regions).map(([region, label]) =>
          <button key={region} aria-pressed={filter.region === region}
            onClick={() => change({ region, country: '', city: '' })}>{label}</button>)}
      </div>
      {!demo && <button className="verified" aria-pressed={filter.verification === 'observed'}
        onClick={() => change({ verification: filter.verification === 'observed' ? 'all' : 'observed' })}>
        <BadgeCheck /> Doğrulanmış alanı olanlar
      </button>}
      <span aria-live="polite">{state === 'ready' && data && <><strong>{count(data.total)}</strong> kurum</>}</span>
    </div>
    {state !== 'ready' || !data?.items.length ? <div className="notice" role="status">
      {state === 'loading' ? 'Kurumlar yükleniyor…' : state === 'error'
        ? <>Kataloğa bağlanılamadı.<button onClick={() => change(filter)}>Tekrar dene</button></>
        : <>Filtrelerinle eşleşen kurum bulunamadı.<button onClick={() => change(initial)}>Filtreleri temizle</button></>}
    </div> : <>
      <section className="cards" aria-label="Eğitim kurumları">
        {data.items.map(item => <Card key={item.id} item={item} countries={countries} open={() => setSelected(item)} />)}
      </section>
      {pages > 1 && <nav aria-label="Sayfalar" className="pages">
        <button aria-label="Önceki sayfa" disabled={filter.page === 1} onClick={() => navigate(filter.page - 1)}><ChevronLeft /></button>
        {filter.page} / {pages}
        <button aria-label="Sonraki sayfa" disabled={filter.page === pages} onClick={() => navigate(filter.page + 1)}><ChevronRight /></button>
      </nav>}
    </>}
    <footer>
      <a href="https://ror.readme.io/docs/data-dump">ROR {data?.version} · CC0</a>
      <span>Konumlar <a href="https://www.geonames.org/">GeoNames</a> · <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a></span>
    </footer>
    {selected && <Details demo={demo} program={filter.area || filter.level ? '&' + new URLSearchParams({area:filter.area,level:filter.level,type:'Program'}) : ''} item={selected} countries={countries} close={() => setSelected(undefined)} />}
  </main>
}
