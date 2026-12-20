import { useEffect, useRef, useState } from 'react'
import { ArrowUpRight, BookOpen, RotateCcw, X } from 'lucide-react'
import './opportunities.css'
import campus from './campus.svg'

const labels = {
  ror: 'Üniversite', country: 'Ülke', level: 'Eğitim seviyesi',
  area: 'Akademik alan', type: 'Tür', status: 'Başvuru durumu',
}
type Key = keyof typeof labels
type Link = { url: string, section: string, ref: string, label: string }
type Offer = {
  id: string, university: string, title: string, levels: string[], area: string,
  country: string, status: string, term: string | null, checked: string, type: string,
  topics: Link[], campus: Link[], source: Link, event: Link | null,
  notes: { checked?: string, text: string, term: string | null, label: string, sources: Link[] }[]
  history: {start: string, end: string} | null,
}
type Result = { items: Offer[], options: Record<Key, string[]>, schools: Record<string, string> }

function Links({ links }: { links: Link[] }) {
  return links.map(link => <a className="topic" key={link.label} href={link.url} target="_blank" rel="noreferrer">
    <span>{link.label}<small>{link.section}</small></span><ArrowUpRight />
  </a>)
}

// Yalnız yayımlanmış özetlere bağlan. Tutar, aday ve dönem birlikte kalır.
const topics = ['Eğitim dili','Akademik koşul','Dil ve sınav','Ücret','Burs / destek','Belgeler']
const evidence: Record<string,string[]> = {
  'metu-ceng':['','','M14','','','M14'],
  'metu-di':['','M19','M19','','','M19'],
  'metu-ms':['','M17','M17','','','M17'],
  'metu-phd':['','M17','M17','','','M17'],
  'tum-dea':['T06','T06','T06','','','T06'],
  'tum-bsc':['T04','','','T14','',''],
  'tum-msc':['T33','','T33','','','T33'],
  'metu-support':['','M24','','','M24','M24'],
  'tum-support':['','T17','','','T17',''],
  'tum-prep':['T32','T32','','','',''],
  'tum-endo':['','T30','','','','T30'],
}
function noteFor(o: Offer, i: number) {
  if (i===5 && ['tum-bsc','tum-support','tum-prep'].includes(o.id)) return o.notes.find(n=>n.checked)
  if (i===2 && o.id==='tum-bsc') return o.notes.find(n=>n.checked)
  const ref = evidence[o.id]?.[i]
  return o.notes.find(n => n.sources.some(s => s.ref === ref))
}
function PlanLink({item}:{item:Offer}) {
  return <a className="underline" href={'#plan?offer=' + encodeURIComponent(item.id)}>Görev taslağı oluştur</a>
}
function Comparison({items,remove}:{items:Offer[],remove:(o:Offer)=>void}) {
  if (!items.length) return null
  const rows = ['Üniversite / ülke','Derece / alan','Dönem / son tarih',...topics,'Kaynaklı açıklamalar','Kaynak / kontrol']
  function cell(o:Offer,i:number) {
    if (!i) return o.university + ' · ' + o.country
    if (i===1) return (o.levels.join(', ') || 'Düzey belirsiz') + ' · ' + o.area
    if (i===2) return [o.status,o.term || 'Dönem belirsiz',o.history?.end || 'Son tarih doğrulanmadı'].join(' · ')
    if (i<9) {
      const note=noteFor(o,i-3)
      if (!note) return 'Bilgi yok'
      const sentences = note.text.split(/(?<=\.)\s+(?=[A-ZÇĞİÖŞÜ])/u)
      const split = ['metu-ms','metu-phd','metu-di','tum-msc','tum-dea'].includes(o.id)
      const value = split && sentences.length===2 ? sentences[i===8 ? 1 : 0] : note.text
      return <><p>{value}</p><a href={'#fact-' + o.id + '-' + o.notes.indexOf(note)} onClick={e => {
        e.preventDefault()
        document.getElementById('fact-' + o.id + '-' + o.notes.indexOf(note))?.focus()
      }}>{note.sources.map(s=>s.ref).join(' · ')} · {note.term || note.label} ↓</a></>
    }
    if (i===9) return o.notes.length ? o.notes.map((n,j)=><p tabIndex={-1} key={j} id={'fact-'+o.id+'-'+j}>
      <b>{n.label} · {n.term} · {n.checked ?? o.checked}</b> {n.text} {n.sources.map(s=><a key={s.ref} href={s.url} target="_blank" rel="noreferrer">{s.ref} ↗ </a>)}</p>) : 'Yalnız kurum bağlantısı'
    return <><a href={o.source.url} target="_blank" rel="noreferrer">Resmî sayfa ↗</a> · {o.checked}<br/><PlanLink item={o}/></>
  }
  return <section className="compareBox">
    <h2>Karşılaştırma · {items.length}/3</h2>
    {items.map(o=><button key={o.id} onClick={()=>remove(o)}>{o.title} ×</button>)}
    {items.length===1 ? <p>Bir kayıt daha seçin. Filtre değiştirirken seçiminiz korunur.</p> : <>
      <p>Farklı dönem ve aday grupları birbirine denk sayılmaz. İşaretli kaynak kodları aşağıdaki koşullu özetlere gider. Bilgi yoksa resmî sayfayı kontrol edin.</p>
      <div tabIndex={0} role="region" aria-label="Karşılaştırma tablosu"><table>
        <thead><tr><th>Ölçüt</th>{items.map(o=><th key={o.id}>{o.title}</th>)}</tr></thead>
        <tbody>{rows.map((label,i)=><tr key={label}><th scope="row">{label}</th>{items.map(o=><td key={o.id}>{cell(o,i)}</td>)}</tr>)}</tbody>
      </table></div>
      <a href="#profil">Profilimle devam et →</a>
    </>}
  </section>
}

function Guide({ item, close, toggle, chosen, full }: { item: Offer, close: () => void, toggle:()=>void,chosen:boolean,full:boolean }) {
  const modal = useRef<HTMLDialogElement>(null)
  useEffect(() => { modal.current?.showModal() }, [])
  return <dialog ref={modal} aria-labelledby="guide-title" onClose={close}>
    <button className="dismiss" aria-label="Kapat" onClick={() => modal.current?.close()}><X /></button>
    <h2 id="guide-title">{item.title}</h2>
    <p>{item.university} · {item.country}</p>
    <div className="period">
      <strong>{item.status}</strong> · {item.term ?? 'Dönem belirtilmemiş'}
      {item.history && <small>Geçmiş başvuru aralığı · {item.history.start} – {item.history.end}</small>}
      {item.event && <a href={item.event.url} target="_blank" rel="noreferrer">Takvim kaynağı ↗</a>}
    </div>
    <p>{item.type} · {item.area} · {item.levels.join(', ') || 'Derece belirtilmemiş'}</p>
    <p>İlgili bölüm ayrıca teyit edilmeli. {item.history ? '' : 'Kesin son tarih doğrulanmadı.'}</p>
    <p>Bilgi eksik · {topics.filter((_,i)=>!noteFor(item,i)).join(', ') || 'Yok'}</p>
    <div className="compareBox"><PlanLink item={item}/>
      <button disabled={full && !chosen} onClick={()=>{toggle();close()}}>{chosen?'Karşılaştırmadan çıkar':full?'En fazla üç kayıt':'Karşılaştırmaya ekle'}</button>
    </div>
    {item.notes.map(note => <section key={note.text} className="my-4">
      <strong>{note.label}{note.term && ' · ' + note.term}</strong>
      <p className="my-2">{note.text}</p>
      <small>Kaynak kontrolü {note.checked ?? item.checked} · Uygunluk kararı verilmez.</small>
      {note.sources.map(source => <a key={source.ref} className="topic" href={source.url}
        target="_blank" rel="noreferrer">{source.section}<ArrowUpRight /></a>)}
    </section>)}
    <h3><BookOpen /> Resmî kaynakta incele</h3>
    <p>Bağlantı kontrolü {item.checked}. Başlıklar ilgili bölümü bulmana yardımcı olur. Güncel koşulları ve varsa ücretleri kurumdan teyit et.</p>
    <Links links={item.topics} />
    <h3>Kampüs ve iletişim</h3>
    <Links links={item.campus} />
  </dialog>
}

export default function Opportunities({ ror }: { ror: string }) {
  const [filters, setFilters] = useState<Record<string, string>>(() => {
    const params = new URLSearchParams(location.hash.split('?')[1])
    return {ror, level:params.get('level') || '',area:params.get('area') || '',type:params.get('type') || ''}
  })
  const [items, setItems] = useState<Offer[]>([])
  const chosen = (o:Offer)=>items.some(x=>x.id===o.id)
  function toggle(o:Offer) {
    setItems(prev=>prev.some(x=>x.id===o.id)?prev.filter(x=>x.id!==o.id):[...prev,o].slice(0,3))
  }
  const [result, setResult] = useState<Result>()
  const [state, setState] = useState('loading')
  const [selected, select] = useState<Offer>()
  function change(next: Record<string, string>) {
    setState('loading')
    setFilters(next)
  }
  useEffect(() => {
    const controller = new AbortController()
    fetch('/api/opportunities?' + new URLSearchParams(filters), { signal: controller.signal })
      .then(response => {
        if (!response.ok) throw new Error()
        return response.json()
      }).then(data => {
        if (!controller.signal.aborted) {
          setResult(data)
          setState('ready')
        }
      }).catch(() => { if (!controller.signal.aborted) setState('error') })
    return () => controller.abort()
  }, [filters])
  return <main className="catalog offers">
    <div className="intro">
      <div>
        <p className="eyebrow">Başvuru rehberi</p>
        <h1>Eğitim <em>Fırsatları</em></h1>
        <p>ODTÜ ve TUM için programları, destekleri ve araştırma bağlantılarını incele.</p>
      </div>
      <img src={campus} alt="" />
    </div>
    <div className="facets">
      {(Object.keys(labels) as Key[]).map(key => <label key={key}>{labels[key]}
        <select value={filters[key] || ''} onChange={e => change({ ...filters, [key]: e.target.value })}>
          <option value="">Tümü</option>
          {key === 'ror' && filters.ror && !result?.schools[filters.ror] &&
            <option value={filters.ror}>Seçilen kurum</option>}
          {result?.options[key].map(value => <option value={value} key={value}>
            {key === 'ror' ? result.schools[value] : value}
          </option>)}
        </select>
      </label>)}
    </div>
    <Comparison items={items} remove={toggle}/>
    <div className="toolbar">
      <button className="verified" onClick={() => change({})}><RotateCcw /> Filtreleri temizle</button>
      <span role="status">{state === 'ready' ? result?.items.length + ' kayıt' : state === 'loading' ? 'Yükleniyor…' : ''}</span>
    </div>
    {state === 'error' && <div className="notice">Rehbere bağlanılamadı.<button onClick={() => change({...filters})}>Tekrar dene</button></div>}
    {state === 'ready' && result && (result.items.length ? <section className="cards">
      {result.items.map(item => <article className="school" key={item.id}>
        <div className="cardTop"><strong>{item.type}</strong><span className="badge plain">{item.status}</span></div>
        <h2><button onClick={() => select(item)}>{item.title}</button></h2>
        <p>{item.university}</p>
        <small>{[...item.levels, item.area, item.term].filter(Boolean).join(' · ')}</small>
        <button className="pick" aria-pressed={chosen(item)} disabled={!chosen(item) && items.length>=3} onClick={()=>toggle(item)}>
          {chosen(item)?'Seçildi ✓':'Karşılaştır +'}
        </button>
        <div className="cardBottom">
          <a href={item.source.url} target="_blank" rel="noreferrer">Resmî kaynak <ArrowUpRight /></a>
          <button onClick={()=>select(item)}>İncele ↗</button>
        </div>
      </article>)}
    </section> : <div className="notice">
      {filters.ror && !result.schools[filters.ror] ? 'Bu kurum için henüz fırsat kaydı bulunmuyor.' : 'Seçtiğin filtrelerle eşleşen kayıt bulunamadı.'}
    </div>)}
    {selected && <Guide toggle={()=>toggle(selected)} chosen={chosen(selected)} full={items.length>=3} item={selected} close={() => select(undefined)} />}
  </main>
}
