import { useEffect, useState } from 'react'
import { CalendarDays, Compass, MapPin, UserRound } from 'lucide-react'
import './student.css'

const fields = {
  level: 'Mevcut eğitim düzeyi', department: 'Bölüm', gpa: 'Not ortalaması ve ölçek',
  language: 'Dil ve seviye', exams: 'Sınav puanları', countries: 'Hedef ülkeler',
  areas: 'İlgi alanları', budget: 'Bütçe, para birimi ve dönem',
}
type Profile = Partial<Record<keyof typeof fields | 'target', string>>
type Task = { id?: number, title: string, goal: string | null, kind: string, offer: string, done: boolean }
type Data = { profile: Profile | null, tasks: Task[] }
type Link = { url: string, label: string, ref: string }
type Offer = {
  id: string, university: string, ror: string, country: string, area: string, levels: string[],
  title: string, checked: string, type: string, status: string, campus: Link[], source: Link,
  notes: {checked?:string,text:string, label:string, term:string|null, sources: Link[]}[]
  history: { end: string } | null, event: Link | null,
}
const pages = [['#profil','Profilim',UserRound],['#eslesme','Eşleşmeler',Compass],
  ['#plan','Başvuru planı',CalendarDays],['#yasam','Kampüs ve yaşam',MapPin]] as const

async function api<T>(path: string, body?: object, method = 'POST'): Promise<T> {
  const res = await fetch('/api/student' + path, body ? {
    method, headers: { 'Content-Type': body instanceof File ? 'application/pdf' : 'application/json' },
    body: body instanceof File ? body : JSON.stringify(body),
  } : { cache: 'no-store' })
  if (!res.ok) throw new Error()
  return res.json()
}

function ProfileForm({ profile, saved }: { profile: Profile | null, saved: (p: Profile) => void }) {
  const [draft, update] = useState<Profile>(profile ?? {})
  const [message, note] = useState('')
  const [busy, wait] = useState(false)
  const valid = Object.values(draft).some(v=>v?.trim()) && (!draft.gpa || /^\d{1,3}([.,]\d+)?(\s*\/\s*[1-9]\d{0,2})?$/.test(draft.gpa.trim()) &&
    Number(draft.gpa.split('/')[0].replace(',','.')) <= Number(draft.gpa.split('/')[1] || 100))
  async function read(file: File) {
    wait(true)
    try {
      if (file.type !== 'application/pdf' || !file.size || file.size > 2000000) throw new Error()
      const values = await api<Profile>('/preview', file)
      const names = Object.keys(values) as (keyof typeof fields)[]
      if (!names.length) throw new Error()
      update({ ...draft, ...values })
      note('PDF önizlemesi · ' + names.map(k => fields[k]).join(', ') + '. Kaydetmeden önce kontrol edin. Diğer alanlar korunur.')
    } catch { note('PDF okunamadı veya etiketli alan bulunamadı. Bilgileri elle girebilirsiniz.') }
    finally { wait(false) }
  }
  async function save() {
    wait(true)
    try {
      const result = await api<Profile>('/profile', { profile: draft, approved: true }, 'PUT')
      saved(result)
      update(result)
      note('Profil kaydedildi. Eşleşmeler sekmesinde tercihlerinizi karşılaştırabilirsiniz.')
    } catch { note('Kaydedilemedi. Bağlantıyı ve tarayıcı çerezlerini kontrol edin.') }
    finally { wait(false) }
  }
  return <form className="studyCard" onSubmit={e => { e.preventDefault(); if (valid && !busy) void save() }}>
    <fieldset disabled={busy}>
      <h2>Profil önizlemesi</h2>
      <p>Elle doldurun veya etiketli örnek CV seçin. Örneğin “Bölüm: Bilgisayar mühendisliği”. PDF saklanmaz. Bu tarayıcıyı paylaşan kişiler kayda erişebilir.</p>
      <label className="studyUpload">Metin içeren PDF · 2 MB, 5 sayfa
        <input type="file" accept="application/pdf" onChange={e => {
          const file = e.target.files?.[0]
          if (file) void read(file)
          e.target.value = ''
        }} />
      </label>
      <p role="status">{busy ? 'İşleniyor…' : message}</p>
      <div className="studyGrid">
        {(Object.keys(fields) as (keyof typeof fields)[]).map(key => <label key={key}>{fields[key]}
          <input maxLength={160} value={draft[key] ?? ''} placeholder={key === 'countries' ? 'Türkiye, Almanya' : key === 'areas' ? 'Veri bilimi, Yapay zekâ' : ''}
            onChange={e => { update({ ...draft, [key]: e.target.value }); note('Kaydedilmemiş değişiklikler var.') }} />
        </label>)}
        <label>Hedef eğitim düzeyi<select value={draft.target ?? ''} onChange={e => { update({ ...draft, target: e.target.value }); note('Kaydedilmemiş değişiklikler var.') }}>
          <option value="">Belirtilmedi</option><option>Lisans</option><option>Yüksek lisans</option><option>Doktora</option>
        </select></label>
      </div>
      <p>Birden çok ülke veya alanı virgülle ayırın. Yalnızca onaylanan profil eşleşmelerde kullanılır.</p>
      {!valid && <p>En az bir alan doldurun. Ortalama giriyorsanız 3,2/4 veya 80/100 gibi bir değer kullanın.</p>}
      <button disabled={!valid}>Onayla ve kaydet</button>
    </fieldset>
  </form>
}

function match(p: Profile, o: Offer) {
  const yes: string[] = [], no: string[] = [], check = ['Not, dil, sınav ve bütçe koşulları']
  function compare(name: string, input: string | undefined, options: string[]) {
    if (!input?.trim() || !options.length) { check.push(name); return }
    const values = input.split(',').map(x => x.trim().toLocaleLowerCase('tr'))
    const group = options.some(x => values.includes(x.toLocaleLowerCase('tr'))) ? yes : no
    group.push(name + ' · ' + options.join(' / '))
  }
  compare('Ülke', p.countries, [o.country])
  compare('Hedef düzey', p.target, o.levels)
  compare('Alan', p.areas, o.area === 'Genel' ? [] : [o.area])
  if (o.status === 'Kapandı') no.push('Başvuru dönemi kapandı')
  else check.push(o.status)
  return { yes, no, check }
}

function Matches({ profile, offers }: { profile: Profile | null, offers: Offer[] }) {
  if (!profile) return <a href="#profil">Önce profilinizi onaylayın →</a>
  const rows = offers.map(o => ({ o, ...match(profile, o) })).sort((a,b) => b.yes.length - a.yes.length)
  const statements = [['Eğitim',profile.level],['Bölüm',profile.department],['Not',profile.gpa],['Sınav',profile.exams],['Dil',profile.language],['Bütçe',profile.budget]]
  return <><a href="#danisman">Akademik danışmana sor →</a><p>Tercihler kayıtlı ülke, düzey ve alan adlarıyla birebir karşılaştırılır. Bu sıralama kabul veya burs garantisi vermez. Dönemi belirsiz koşullardan uygunluk çıkarılmaz.</p>
    <div className="studyGrid">{rows.map(({o, yes, no, check}) => <article className="studyCard" key={o.id}>
      <small>{o.university} · {o.type}</small><h2>{o.title}</h2>
      <p><b>Eşleşiyor</b> · {yes.join(', ') || 'Bilinen eşleşme yok'}</p>
      <p><b>Karşılandığı doğrulanan eşikler</b> · Hesaplanmadı. Otomatik uygunluk izni yok.</p>
      <details><summary>Beyanlarım ve kaynak koşulları</summary>
        {statements.map(([name,value])=><p key={name}>{name} · {value || 'Beyan eksik'}</p>)}
        {o.notes.length ? o.notes.map((n,i)=><p key={i}><b>{n.label} {n.term} · {n.checked ?? o.checked}</b> · {n.text} {n.sources.map(s=><a key={s.ref} href={s.url} target="_blank" rel="noreferrer">{s.ref} ↗ </a>)}</p>) : 'Doğrulanmış koşul yok.'}
        <h3>Hazırlık önerileri</h3>
        <ul className="list-disc pl-5">
          {o.status==='Kapandı' && <li>Önce yeni tur duyurusunu bekleyin. Eski koşulları yeni başvuruya taşımayın.</li>}
          {o.type==='Program' && <>
            <li>{profile.gpa?.includes('/') ? 'Ortalamanın özgün ölçeğini transkriptte doğrulayın.' : 'Transkriptteki ortalamayı ölçeğiyle yazın.'}</li>
            <li>{profile.exams ? 'Sınavın puan türünü ve sonuç tarihini belgeleyin. ALES ve GRE ölçeklerini dönüştürmeyin.' : 'İstenen sınav türünü teyit edin ve varsa sonucunu profile ekleyin.'}</li>
            <li>{profile.language ? 'Dil beyanını kurumun kabul ettiği sınav belgesiyle doğrulayın.' : 'Dil düzeyinizi ve varsa sınav belgenizi ekleyin.'}</li>
          </>}
          {o.type==='Burs' && <li>Öğrenci kaydı ve maddi ihtiyaç belgelerini ilgili burs ofisinin listesiyle kontrol edin.</li>}
          <li>{profile.budget ? 'Bütçenizin dönemini ve para birimini ücretle karşılaştırın. Bursu kesin gelir saymayın.' : 'Dönem ve para birimiyle bütçe belirleyin.'}</li>
        </ul>
        <p>Belge teslimi bilinmiyor. Aday kapsamını kurumla doğrulayın.</p>
      </details>
      <p><b>Uyumsuz</b> · {no.join(', ') || 'Bilinen uyumsuzluk yok'}</p>
      <p><b>Doğrulanmalı</b> · {check.join(', ')}</p>
      <a href={'#plan?offer='+o.id}>Görev oluştur</a> · <a href={o.source.url} target="_blank" rel="noreferrer">Resmî kaynak ↗</a> · <a href={'#firsatlar?ror=' + o.ror}>Kurum fırsatları</a>
    </article>)}</div></>
}

function Life({ offers }: { offers: Offer[] }) {
  const schools = [...new Map(offers.map(o => [o.ror,o])).values()]
  const [id, choose] = useState('')
  const school = schools.find(o => o.ror === id) ?? schools[0]
  if (!school) return null
  const visa = school.country === 'Türkiye' ? 'https://www.mfa.gov.tr/visa-information-for-foreigners.en.mfa'
    : school.country === 'Almanya' ? 'https://www.make-it-in-germany.com/en/visa-recognition/visa-types/studying' : ''
  return <><label>Ülke ve kurum<select value={school.ror} onChange={e => choose(e.target.value)}>
    {schools.map(o => <option value={o.ror} key={o.ror}>{o.country} · {o.university}</option>)}
  </select></label>
    <p>Bağlantılar yalnız seçilen hedef içindir. Kurum bağlantılarının kontrolü {school.checked}. Güncel ücret, yer ve kişisel vize uygunluğu doğrulanmadı.</p>
    <div className="studyGrid">{[...school.campus, {label:'Öğrenci vizesi',url:visa}, {label:'Yaşam giderleri',url:''},{label:'Sağlık sigortası',url:''},{label:'Çalışma izni',url:''}].map(link =>
      <article key={link.label} className="studyCard"><h2>{link.label}</h2>
        {link.label === 'Barınma' && <p>Yurt ve ev için ayrı kontenjan veya fiyat bilgisi yok.</p>}
        {link.url ? <a href={link.url} target="_blank" rel="noreferrer">Resmî sayfayı incele ↗</a> : 'Doğrulanmış bilgi yok.'}
      </article>)}</div></>
}

const blank: Task = { title: '', goal: null, kind: 'Başvuru', done: false, offer: '' }
function Planner({ tasks, offers, suggestion, saved }: {
  tasks: Task[], offers: Offer[], suggestion: string, saved: (tasks: Task[]) => void
}) {
  const [draft, update] = useState<Task>(() => {
    const id = new URLSearchParams(location.hash.split('?')[1]).get('offer')
    const o = offers.find(x=>x.id===id)
    return o ? {...blank,title:o.title+' · Koşulları doğrula',offer:o.id,kind:o.type==='Burs'?'Burs':'Başvuru'} : {...blank,title:suggestion}
  })
  const [busy, wait] = useState(false)
  const [error, warn] = useState('')
  async function remove(t:Task) {
    if (!window.confirm('Bu görevi silmek istiyor musunuz?')) return
    wait(true)
    try {
      await api('/tasks/'+t.id,{},'DELETE')
      saved(tasks.filter(x=>x.id!==t.id))
      if (draft.id===t.id) update(blank)
      warn('')
    } catch { warn('Görev silinemedi.') }
    finally { wait(false) }
  }
  async function save(item: Task, editing: boolean) {
    wait(true)
    warn('')
    const { id, ...body } = item
    try {
      const task = await api<Task>(id ? '/tasks/' + id : '/tasks', body, id ? 'PUT' : 'POST')
      saved([...tasks.filter(t => t.id !== task.id), task].sort((a,b) => (a.goal || 'z').localeCompare(b.goal || 'z')))
      if (editing) {
        update(blank)
        warn('Görev kaydedildi.')
      }
      else if (draft.id === id) update({ ...draft, done: item.done })
    } catch { warn('Görev kaydedilemedi. Alanları ve bağlantıyı kontrol edin.') }
    finally { wait(false) }
  }
  return <>
    <form className="studyCard" onSubmit={e => { e.preventDefault(); void save(draft,true) }}>
      <h2>{draft.id ? 'Görevi düzenle' : 'Yeni görev'}</h2>
      <label>Görev<input required maxLength={300} value={draft.title} onChange={e => update({ ...draft,title:e.target.value })}/></label>
      <div className="studyGrid">
        <label>Tür<select value={draft.kind} onChange={e => update({...draft,kind:e.target.value})}>
          {['Belge','Dil sınavı','Başvuru','Burs'].map(k => <option key={k}>{k}</option>)}</select></label>
        <label>Kişisel hedef tarihi<input type="date" value={draft.goal ?? ''} onChange={e => update({...draft,goal:e.target.value || null})}/></label>
      </div>
      <label>İlgili fırsat<select value={draft.offer} onChange={e => update({...draft,offer:e.target.value})}>
        <option value="">Bağımsız görev</option>{offers.map(o => <option key={o.id} value={o.id}>{o.title}</option>)}</select></label>
      <button disabled={busy || !draft.title.trim()}>Onayla ve kaydet</button>
      <button type="button" onClick={() => update(blank)}>Vazgeç</button>
      {error && <p role="status">{error}</p>}
    </form>
    <h2>Tarih sırasıyla görevlerim</h2>
    {!tasks.length && <p>Henüz görev yok. Yukarıdan veya <a href="#danisman">danışman önerisinden</a> görev oluşturabilirsiniz.</p>}
    {tasks.map(t => {
      const o = offers.find(o => o.id === t.offer)
      return <article key={t.id} className="studyCard">
        <small>{t.kind} · {t.done ? 'Tamamlandı' : 'Planlandı'} · Kişisel hedef {t.goal || 'belirtilmedi'}</small>
        <h2>{t.title}</h2><p>{o?.title} · Resmî son tarih {o?.history && o.event ?
          <a href={o.event.url} target="_blank" rel="noreferrer">{o.history.end} (geçmiş dönem)</a> : 'doğrulanmadı'}</p>
        <button disabled={busy} onClick={() => save({...t,done:!t.done},false)}>{t.done ? 'Geri aç' : 'Tamamla'}</button>
        <button disabled={busy} onClick={()=>remove(t)}>Sil</button>
        <button disabled={busy} onClick={() => {update(t); window.scrollTo(0,0)}}>Düzenle</button>
      </article>
    })}
  </>
}

export default function Student({route,suggestion}: {route:string,suggestion:string}) {
  const [data, set] = useState<Data>()
  const [offers, list] = useState<Offer[]>()
  const [error, warn] = useState('')
  useEffect(() => {
    const control = new AbortController()
    api<Data>('').then(x => {if (!control.signal.aborted) set(x)}).catch(() => warn('Öğrenci kayıtları açılamadı.'))
    fetch('/api/opportunities', {signal:control.signal}).then(async r => {
      if (!r.ok) throw new Error()
      list((await r.json()).items)
    }).catch(() => {if (!control.signal.aborted) warn('Fırsat ve kampüs kaynakları yüklenemedi.')})
    return () => control.abort()
  }, [])
  return <main className="study">
    <p className="eyebrow">Öğrenci alanı</p>
    <h1>{pages.find(([path]) => route === path)?.[1]}</h1>
    <nav>{pages.map(([path,title,Icon]) => <a key={path} href={path} aria-current={route === path ? 'page' : undefined}><Icon size={18}/>{title}</a>)}</nav>
    {error && <p role="alert">{error} <button onClick={()=>location.reload()}>Tekrar dene</button></p>}
    {!offers && !error ? 'Yükleniyor…' : route === '#yasam' ? <Life offers={offers ?? []}/> : !data ? !error && 'Yükleniyor…'
      : route === '#profil' ? <ProfileForm profile={data.profile} saved={profile => set({...data,profile})}/>
      : route === '#eslesme' ? <Matches offers={offers ?? []} profile={data.profile}/>
      : <Planner tasks={data.tasks} offers={offers ?? []} suggestion={suggestion} saved={tasks => set({...data,tasks})}/>}
  </main>
}
