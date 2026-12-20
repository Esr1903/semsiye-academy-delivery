import { useEffect, useRef, useState } from 'react'
import {
  ArrowUpRight, BookOpen, Check, Copy, ExternalLink, GraduationCap, HandCoins, Info,
  Landmark, LoaderCircle, PenLine, Plus, RotateCcw, Send, ShieldCheck, Sparkles,
} from 'lucide-react'
import { AdvisorError, ask, type Reply } from './advisorApi'
import campus from './campus.svg'
import './advisor.css'

const starters = [
  { icon: GraduationCap, label: 'Başvuru koşulları',
    question: 'ODTÜ Bilgisayar Mühendisliği tezli yüksek lisansı için hangi puanlar gerekiyor?' },
  { icon: HandCoins, label: 'Burslar',
    question: 'TUM uluslararası öğrenci bursuna kimler başvurabilir?' },
  { icon: Landmark, label: 'Öğrenim ücreti',
    question: 'TUM Informatics lisansında 2027/28 kışında yeni kayıt ücreti ne kadar?' },
]

type Turn = { question: string, reply?: Reply, error?: string }
const date = new Intl.DateTimeFormat('tr-TR', { dateStyle: 'long', timeZone: 'UTC' })

type PlanAction = { onPlan: (text: string) => void }
function Answer({ reply, onPlan }: { reply: Reply } & PlanAction) {
  const [copy, setCopy] = useState('Cevabı kopyala')
  const insufficient = reply.status === 'insufficient'

  async function copyAnswer() {
    const content = [reply.answer, reply.follow_up, ...reply.warnings,
      ...reply.sources.map(s => [s.university, s.section, s.term, s.checked, s.url].filter(Boolean).join(' · '))]
    try {
      await navigator.clipboard.writeText(content.filter(Boolean).join('\n\n'))
      setCopy('Kopyalandı')
    } catch {
      setCopy('Kopyalanamadı, tekrar dene')
    }
  }

  return (
    <>
      {insufficient && <h3>Yeterli bilgi yok</h3>}
      {reply.answer.split('\n\n').map((block, i) => {
        const [title, ...body] = block.split('\n')
        return <div className="answerBody" key={i}>
          {body.length > 0 && <h3>{title}</h3>}
          <p>{body.length ? body.join('\n') : title}</p>
        </div>
      })}
      {reply.follow_up && <p className="nextStep"><strong>Danışman önerisi</strong> {reply.follow_up}</p>}
      {!insufficient && <button type="button" className="my-2 font-semibold underline"
        onClick={() => onPlan(reply.follow_up || 'Danışman kaynaklarını incele · ' + reply.answer.split('\n')[0].slice(0, 220))}>Görev taslağı oluştur</button>}
      {reply.warnings.length > 0 && <aside aria-label="Dönem ve güncellik" className="caveats">
        <Info size={18} /><div>{reply.warnings.map((warning, i) => <p key={i}>{warning}</p>)}</div>
      </aside>}
      {reply.sources.length > 0 && <section className="evidence" aria-label="Kaynaklar">
        <h4><BookOpen size={17} /> Resmî kaynaklar</h4>
        {reply.sources.map((source, i) => (
          <a href={source.url} target="_blank" rel="noopener noreferrer" key={i}>
            <span className="refNo">{i + 1}</span>
            <span>{source.section}
              <small>{source.university} · {source.document_id} · {source.ref}</small>
              <small>{source.term && source.term + ' · '}Son kontrol {date.format(new Date(source.checked))}</small>
            </span>
            <ExternalLink size={16} />
          </a>
        ))}
      </section>}
      <button type="button" onClick={copyAnswer} onBlur={() => setCopy('Cevabı kopyala')}
        className="copyReply" aria-live="polite">
        {copy === 'Kopyalandı' ? <Check size={16} /> : <Copy size={16} />}{copy}
      </button>
    </>
  )
}

export default function Advisor({ onPlan }: PlanAction) {
  const [draft, setDraft] = useState('')
  const [turns, setTurns] = useState<Turn[]>([])
  const controller = useRef<AbortController | null>(null)
  const field = useRef<HTMLTextAreaElement>(null)
  const latest = useRef<HTMLElement>(null)
  const last = turns.at(-1)
  const busy = !!last && !last.reply && !last.error

  useEffect(() => () => controller.current?.abort(), [])
  useEffect(() => {
    if (last) latest.current?.scrollIntoView({ block: 'start' })
  }, [last])

  function reset() {
    controller.current?.abort()
    controller.current = null
    setTurns([])
    setDraft('')
    window.scrollTo(0, 0)
  }

  async function submit(question: string, retry = false) {
    if (!question || controller.current) return
    const request = new AbortController()
    controller.current = request
    if (!retry) setDraft('')
    const history = retry ? turns.slice(0, -1) : turns
    setTurns([...history, { question }])
    const timeout = window.setTimeout(() => request.abort(), 120000)
    try {
      const reply = await ask(question, request.signal)
      if (controller.current === request) setTurns([...history, { question, reply }])
    } catch (error) {
      if (controller.current !== request) return
      const message = request.signal.aborted ? 'Yanıt için bekleme süresi doldu.'
        : error instanceof AdvisorError ? error.message : 'Danışmana bağlanılamadı. Bağlantını kontrol et.'
      setTurns([...history, { question, error: message }])
    } finally {
      clearTimeout(timeout)
      if (controller.current === request) controller.current = null
    }
  }

  return (
    <main className={last ? 'advisor chatting' : 'advisor'}>
      {last ? <>
        <div className="chatBar">
          <h1>Akademik Danışman</h1>
          <button type="button" onClick={reset}><Plus size={17} /> Yeni sohbet</button>
        </div>
        <section aria-label="Bu sayfadaki sorular">
          {turns.map(({ question, reply, error }, i) => (
            <article key={i} ref={i === turns.length - 1 ? latest : undefined} className="turn">
              <p className="myQuestion">{question}</p>
              <div className="reply" aria-live="polite">
                <h2><Sparkles size={18} /> Akademik Danışman</h2>
                {reply ? <Answer reply={reply} onPlan={onPlan} /> : error ? (
                  <div className="chatError" role="alert">
                    <p>{error}</p>
                    {i === turns.length - 1 && <button type="button" onClick={() => submit(question, true)}>
                      <RotateCcw size={16} /> Yeniden dene
                    </button>}
                  </div>
                ) : <p className="waiting" role="status"><LoaderCircle size={19} /> Kaynaklar inceleniyor…</p>}
              </div>
            </article>
          ))}
        </section>
      </> : (
        <section className="advisorIntro">
          <div>
            <p className="eyebrow">Yapay zekâ destekli rehberlik</p>
            <h1>Akademik <em>Danışman</em></h1>
            <p>ODTÜ ve TUM’un başvuru koşulları, bursları ve öğrenci yaşamı hakkında sorularını resmî kaynaklarla incele.</p>
          </div>
          <img src={campus} width="620" height="480" alt="" />
        </section>
      )}

      <div className="writeArea">
        <form onSubmit={event => { event.preventDefault(); void submit(draft.trim()) }}>
          <label>
            <PenLine size={20} />
            <textarea ref={field} aria-label="Danışmana sor" rows={2} maxLength={600} value={draft}
              placeholder="Üniversite, program ve dönemi belirterek sorunu yaz…"
              onChange={event => setDraft(event.target.value)}
              onKeyDown={event => {
                if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
                  event.preventDefault()
                  void submit(draft.trim())
                }
              }} />
          </label>
          <div className="composeActions">
            <span>{draft.length} / 600</span>
            <button type="submit" disabled={!draft.trim() || busy}>
              {busy ? <LoaderCircle size={17} /> : <Send size={17} />} {busy ? 'Bekleniyor' : 'Gönder'}
            </button>
          </div>
        </form>
        <p className="chatNote"><ShieldCheck size={16} /> Her soru bağımsız yanıtlanır. Önceki mesajlar modele gönderilmez.</p>
      </div>

      {!last && <section aria-labelledby="examples" className="starters">
        <h2 id="examples">Örnek sorular</h2>
        <div>
          {starters.map(({ icon: Icon, label, question }) => (
            <button type="button" key={label} onClick={() => { setDraft(question); field.current?.focus() }}>
              <span><Icon size={19} />{label}<ArrowUpRight size={17} /></span>
              {question}
            </button>
          ))}
        </div>
      </section>}
    </main>
  )
}
