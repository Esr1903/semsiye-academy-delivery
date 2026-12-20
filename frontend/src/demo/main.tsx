import { useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { Check, Compass, FlaskConical, Menu, Trash2, Umbrella, X } from 'lucide-react'
import './demo.css'
import campus from '../campus.svg'
import { CatalogView } from '../Catalog'
import Results from './Results'
import { searchDirectory } from './directory'

type Task = { id: string, title: string, due: string, done: boolean }

function Plan({ school, tasks, update }: {
  school: string, tasks: Task[], update: (items: Task[]) => void
}) {
  const [title, setTitle] = useState(school ? school.slice(0, 180) + ' · Başvuru koşullarını incele' : '')
  const [due, setDue] = useState('')
  return <main className="catalog mx-auto max-w-3xl pb-14">
    <section className="intro my-6"><div>
      <p className="eyebrow">Öğrenci alanı</p><h1>Başvuru <em>planı</em></h1>
      <p>Görevler bu sekmede tutulur ve sayfa yenilendiğinde silinir. Kişisel bilgi yazmadan dene.</p>
    </div></section>
    <form className="grid gap-4 rounded-2xl border border-forest/20 bg-white/60 p-5 sm:grid-cols-[1fr_auto]" onSubmit={event => {
      event.preventDefault()
      if (!title.trim()) return
      update([...tasks, { id: crypto.randomUUID(), title: title.trim(), due, done: false }])
      setTitle('')
      setDue('')
    }}>
      <label>Görev<input className="mt-2 block w-full rounded-lg border p-2" maxLength={240} required
        value={title} onChange={e => setTitle(e.target.value)} placeholder="Dil sınavı belgesini kontrol et" /></label>
      <label>Kişisel hedef tarihi<input type="date" className="mt-2 block rounded-lg border p-2"
        value={due} onChange={e => setDue(e.target.value)} /></label>
      <button className="w-fit rounded-full bg-forest px-5 py-3 text-white" disabled={!title.trim()}>Görev ekle</button>
    </form>
    <p className="mt-6" role="status">{tasks.length ? tasks.filter(t => t.done).length + ' / ' + tasks.length + ' tamamlandı' : 'Henüz görev eklemedin.'}</p>
    {[...tasks].sort((a,b) => (a.due || 'z').localeCompare(b.due || 'z')).map(t =>
      <article key={t.id} className="flex items-center gap-3 border-b border-forest/20 py-4">
        <button aria-pressed={t.done} aria-label={t.done ? 'Yeniden aç' : 'Tamamla'}
          className="rounded-full border p-1 aria-pressed:bg-forest aria-pressed:text-white"
          onClick={() => update(tasks.map(item => item === t ? { ...t, done: !t.done } : item))}>
          <Check className={t.done ? '' : 'invisible'} />
        </button>
        <div className="min-w-0 grow wrap-anywhere"><p className={t.done ? 'line-through' : ''}>{t.title}</p>
          <small>{t.due ? t.due.split('-').reverse().join('.') : 'Tarih seçilmedi'}</small></div>
        <button aria-label="Görevi sil" onClick={() => update(tasks.filter(item => item !== t))}><Trash2 /></button>
      </article>)}
    <a href="#kesif" className="exploreLink mt-6">Kurum seç</a>
  </main>
}

function Demo() {
  const [hash, setHash] = useState(location.hash)
  const [open, setOpen] = useState(false)
  const [tasks, setTasks] = useState<Task[]>([])
  const [route, query] = hash.split('?')
  const school = new URLSearchParams(query).get('school') ?? ''
  useEffect(() => {
    const navigate = () => { setOpen(false); setHash(location.hash); window.scrollTo(0, 0) }
    addEventListener('hashchange', navigate)
    return () => removeEventListener('hashchange', navigate)
  }, [])
  return <div className="mx-auto w-[91%] max-w-[1160px]">
    <header className="masthead" onKeyDown={e => { if (e.key === 'Escape') setOpen(false) }}>
      <a href="#baslangic" className="brand font-serif" onClick={() => setOpen(false)}>
        <Umbrella className="size-7 -rotate-12 sm:size-9" /><span><strong>Şemsiye</strong> Academy</span>
      </a>
      <button className="menuButton" aria-expanded={open} aria-controls="navigation" onClick={() => setOpen(!open)}>
        {open ? <X size={19} /> : <Menu size={19} />} Menü
      </button>
      <nav id="navigation" className={open ? 'isOpen' : ''} onClick={() => setOpen(false)}>
        <a href="#baslangic" aria-current={!route || route === '#baslangic' ? 'page' : undefined}>Başlangıç</a>
        <a href="#kesif" aria-current={route === '#kesif' ? 'page' : undefined}><Compass size={17}/> Üniversite Keşfi</a>
        <a href="#plan" aria-current={route === '#plan' ? 'page' : undefined}>Başvuru planı</a>
        <a href="#ai-lab" aria-current={route === '#ai-lab' ? 'page' : undefined}><FlaskConical size={17}/> AI Lab</a>
      </nav>
    </header>
    {route === '#kesif' ? <CatalogView search={searchDirectory} demo /> :
      route === '#ai-lab' ? <Results /> :
      route === '#plan' ? <Plan key={school} school={school} tasks={tasks} update={setTasks} /> :
      <main className="pb-8">
        <section className="hero"><div>
          <p className="eyebrow">Etkileşimli demo</p>
          <h1 className="font-serif">Geleceğin,<br/>tek bir şemsiyenin<br/><em>altında.</em></h1>
          <p className="max-w-lg text-lg text-[#48594f]">9 ülkede 7.374 eğitim kurumunu keşfet, başvuru hazırlığını planla ve AI Lab’de kayıtlı deneyleri karşılaştır.</p>
          <a className="exploreLink mt-6" href="#kesif"><Compass size={19}/> Üniversiteleri keşfet</a>
        </div><img src={campus} alt="" width="620" height="480" className="w-full"/></section>
      </main>}
    <footer className="border-t border-forest/20 py-5 text-sm leading-relaxed text-[#48594f]">
      <strong>Tarayıcı demosu</strong> · Canlı yapay zekâ danışmanı, profil, CV ve fırsat incelemesi yerel uygulamada çalışır.
      <p>Canlı danışman için bilgisayarınıza Ollama ve donanımınıza uygun bir yerel model kurun. Varsayılan Qwen3 4B Instruct’tır. Onaylı kaynaklar ve yerel indeks gerekir. Harici API bağlantısı kapalıdır. Böyle bir hizmet ayrıca ücretli olabilir.</p>
      <a className="underline" href="https://github.com/Esr1903/semsiye-academy-delivery/blob/main/docs/LOCAL.md">Yerel kurulum ve eksik veri rehberi</a>
      AI Lab kayıtlı ölçümleri gösterir. <a className="underline" href="./licenses.md">Yazılım lisansları</a>
    </footer>
  </div>
}

createRoot(document.getElementById('root')!).render(<Demo />)
