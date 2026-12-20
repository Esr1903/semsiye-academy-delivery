import { useEffect, useState } from 'react'
import { ArrowLeft, ArrowRight, ChartColumn, CheckCheck, ChevronDown, CodeXml, Columns2, Play, Settings2 } from 'lucide-react'
import { failure, labRequest, methodName, type Archive, type Live, type Pair, type Stage } from './labApi'
import LabCharts from './LabCharts'
import { LabTrial, Prompt } from './LabTrial'
import illustration from './observatory.svg'
import './lab.css'

const versions: Record<string, string> = {
  v1: 'Zero-shot · Örneksiz, doğrudan yanıt. Standart kol modelin öğrendiği bilgileri kullanır.',
  v2: 'Rol ve yapı · Eğitim danışmanı rolü, hedef, derece, aday ve dönem denetimi. Sonuç ile gerekçe birlikte istenir.',
  v3: 'Few-shot ve bağlam · Kurgusal örnekler, rol ve yapılandırılmış JSON. Standard serbest yanıt üretir. RAG kanıt seçer, sunucu atıfları denetleyip metni oluşturur.',
  v4r1: 'Kapsam denetimli RAG · Kurum, program ve dereceye göre kanıt seçimi, izinli ekler ve ayrı seçim veya çekimserlik şemaları. Yalnız ek deney kolu.',
}
const views = [['Yanıtlar', Columns2], ['Grafikler', ChartColumn], ['Promptlar', CodeXml]] as const
const defaults = { standard: 'v3-standard', rag: 'v3-rag' }

function Settings({ data }: { data: Pair }) {
  return <details className="labSettings">
    <summary><Settings2 size={16} /> Deney koşulları · {data.model}</summary>
    {'run' in data && <p>Koşu · {String(data.run)}</p>}
    <p>{Object.entries(data.options).map(([key, value]) => key + ' ' + value).join(' · ')}</p>
    <p>Top-K {data.top_k} · Eşik {data.threshold} · Veri sürümü {data.source_versions.join(', ')}</p>
    <small>Derlem SHA-256 · {data.corpus_sha256}</small>
    <p>V3 kollarında aynı model ve soru kullanılır. Talimat, çıktı şeması ve nihai metni oluşturma biçimi değiştiği için farkın tamamı aramaya bağlanamaz.</p>
  </details>
}

function Results({ data, methods = defaults, change }: {
  data: Pair, methods?: typeof defaults, change?: (methods: typeof defaults) => void
}) {
  const { standard, rag } = methods
  const options = (arm: string) => data.trials.filter(t => t.method.endsWith(arm)).sort((a,b) => a.method.localeCompare(b.method))
  const trials = [standard, rag].map(key => data.trials.find(t => t.method === key))
  return <>
    <div className="labControls">
      <Settings data={data} />
      {change && <div>
        <select aria-label="Standard LLM sürümü" value={standard} onChange={e => change({ standard: e.target.value, rag })}>
          {options('standard').map(t => <option key={t.method} value={t.method}>{methodName(t.method)}</option>)}
        </select>
        <span>ve</span>
        <select aria-label="RAG sürümü" value={rag} onChange={e => change({ standard, rag: e.target.value })}>
          {options('rag').map(t => <option key={t.method} value={t.method}>{methodName(t.method)}</option>)}
        </select>
      </div>}
    </div>
    {standard.split('-')[0] !== rag.split('-')[0] && <p className="labNote">Farklı sürümler seçildi. V3 dışındaki sürümlerin eş kolu bu aşamada planlanmadı.</p>}
    {data.trials.some(t => t.synthetic) && <p className="labNote">Sentetik kanıt · Bu senaryoda kurgusal kaynaklar kullanıldı.</p>}
    <div className="labGrid">{trials.map((t,i) => t ? <LabTrial key={t.method} t={t} /> :
      <p key={i}>Planlanan kayıt bulunamadı.</p>)}</div>
  </>
}

function Question({ data, select }: { data: Archive, select: (id: string) => void }) {
  const ids = Object.keys(data.questions)
  const index = ids.indexOf(data.selected)
  return <div className="labQuestion labBox">
    <label><span>{data.selected} <ChevronDown size={16} /></span>
      <select aria-label="Öğrenci sorusu" value={data.selected} onChange={e => select(e.target.value)}>
        {ids.map(id => <option key={id} value={id}>{id} · {data.questions[id]}</option>)}
      </select>
    </label>
    <h2>{data.questions[data.selected]}</h2>
    <div>
      <button aria-label="Önceki soru" disabled={!index} onClick={() => select(ids[index - 1])}><ArrowLeft /></button>
      <span>{index + 1} / {ids.length}</span>
      <button aria-label="Sonraki soru" disabled={index === ids.length - 1} onClick={() => select(ids[index + 1])}><ArrowRight /></button>
    </div>
  </div>
}

function History({ stage }: { stage: Exclude<Stage, 'live'> }) {
  const [data, setData] = useState<Archive>()
  const [view, setView] = useState('Yanıtlar')
  const [methods, setMethods] = useState(defaults)
  const [error, setError] = useState('')
  const [request, setRequest] = useState({ id: '' })
  function select(id: string) {
    setData(undefined)
    setError('')
    setRequest({ id })
  }
  useEffect(() => {
    const controller = new AbortController()
    const signal = controller.signal
    labRequest<Archive>(stage + '?question_id=' + encodeURIComponent(request.id), signal)
      .then(d => { if (!signal.aborted) setData(d) })
      .catch(e => { if (!signal.aborted) setError(failure(e)) })
    return () => controller.abort()
  }, [stage, request])

  if (error) return <div className="labBox labError" role="alert">{error}
    <button onClick={() => select(request.id)}>Yeniden dene</button></div>
  if (!data) return <p role="status">Kayıtlar kontrol ediliyor…</p>
  const failed = data.trials.filter(t => !t.answer && !t.restricted)
  return <>
    <div className="labToolbar">
      <div>{views.map(([name, Icon]) =>
        <button key={name} aria-pressed={view === name} onClick={() => setView(name)}><Icon size={17} />{name}</button>)}</div>
      <span><CheckCheck size={17} /> {Object.keys(data.questions).length} soru · {data.stats.reduce((a,s) => a + s.attempts, 0)} deneme</span>
    </div>
    {view === 'Grafikler' ? <><LabCharts rows={data.stats} /><Settings data={data} /></> :
      <>
        <Question data={data} select={select} />
        {data.trials.some(t => t.restricted) && <p className="labNote">Bazı kanıtların yeniden inceleme süresi doldu veya izni değişti. İlgili metinler gizlendi. Ölçümler tarihsel koşuya aittir.</p>}
        {failed.length > 0 && <p className="labNote">Teknik hata · {failed.map(t => methodName(t.method)).join(', ')} kolunda nihai yanıt yok.</p>}
        {view === 'Yanıtlar' ? <Results data={data} methods={methods} change={setMethods} /> : <>
          <Settings data={data} />
          <div className="labGrid">{data.stats.map(s => {
            const t = data.trials.find(t => t.method === s.method)!
            return <article className="labBox labMethod" key={s.method}>
              <h3>{methodName(s.method)}</h3><p>{versions[s.method.split('-')[0]]}</p>
              <Prompt t={t} />
            </article>
          })}</div>
          <p className="labNote">{stage === 'optimization' ? 'V4 R1 ek kolu için bağımsız değerlendirmeyi açın.' : 'V2 Standard için optimizasyonu açın.'}</p>
        </>}
      </>}
  </>
}

function Compare() {
  const [text, setText] = useState('')
  const [result, setResult] = useState<Live>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function run() {
    setError('')
    setResult(undefined)
    setBusy(true)
    try {
      setResult(await labRequest<Live>('compare', undefined, text.trim()))
    } catch (err) {
      setError(failure(err))
    } finally {
      setBusy(false)
    }
  }
  return <>
    <form className="labBox labLive" onSubmit={e => { e.preventDefault(); if (!busy && text.trim()) void run() }}>
      <h2>Canlı V3 karşılaştırması</h2>
      <p>Kişisel bilgi içermeyen yeni bir örnek sorun. İki yanıt aynı yerel modelle üretilir. Bu deneme arşive kaydedilmez ve grafiklere katılmaz.</p>
      <textarea aria-label="Yeni örnek soru" maxLength={600} required value={text} disabled={busy}
        placeholder="Örnek sorunuzu yazın…" onChange={e => setText(e.target.value)} />
      <button disabled={busy || !text.trim()}><Play size={16} />{busy ? 'Yanıtlar hazırlanıyor…' : 'İki yanıtı karşılaştır'}</button>
      {error && <p role="alert">{error}</p>}
    </form>
    {result && <section key={result.question}><h2>{result.question}</h2><Results data={result} /></section>}
  </>
}

export default function Lab() {
  const [stage, setStage] = useState<Stage>('optimization')
  return <main className="lab">
    <section className="labHero">
      <div><p className="eyebrow">Akademik deneyler</p><h1>AI <em>Lab</em></h1>
        <p>Aynı soruya verilen yanıtları karşılaştır, kaynakları ve ölçümleri incele.</p>
      </div>
      <img src={illustration} alt="" />
    </section>
    <div className="labStages" role="group" aria-label="Deney aşaması">
      <button aria-pressed={stage === 'optimization'} onClick={() => setStage('optimization')}>Optimizasyon</button>
      <button aria-pressed={stage === 'final'} onClick={() => setStage('final')}>Bağımsız değerlendirme</button>
      <button aria-pressed={stage === 'live'} onClick={() => setStage('live')}><Play size={15} />Canlı karşılaştırma</button>
    </div>
    {stage === 'live' ? <Compare /> : <History key={stage} stage={stage} />}
  </main>
}
