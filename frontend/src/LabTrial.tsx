import { BookOpen, BrainCircuit, Clock3, Database, ExternalLink, Layers3 } from 'lucide-react'
import { fraction, methodName, number, type Source, type Trial } from './labApi'

const reasons: Record<string, string> = {
  model_abstention: 'Model çekimser kaldı', conflict: 'Çelişkili kanıt',
  insufficient_support: 'Yetersiz kanıt', scope_missing: 'Kapsama uygun kanıt yok',
  unverified_reference: 'Geçersiz referans', unsupported_guarantee: 'Desteksiz garanti',
  abstention_with_citations: 'Çekimser yanıtta atıf',
}
const yes = (v: boolean | null) => v === null ? 'Ölçülmedi' : v ? 'Evet' : 'Hayır'
const ms = (v: number | null) => v === null ? 'Ölçülmedi' : number(v) + ' ms'

function Sources({ items }: { items: Source[] }) {
  return <ul className="labSources">{items.map((s, i) => <li key={i}>
    <strong>{s.document_id} {s.ref} </strong>
    {s.url?.startsWith('https://') ?
      <a href={s.url} target="_blank" rel="noopener noreferrer">{s.section} <ExternalLink size={13} /></a> : s.section}
    {s.checked && <small>{s.term || 'Dönem belirsiz'} · Kontrol {s.checked}</small>}
  </li>)}</ul>
}

function Evidence({ t }: { t: Trial }) {
  return <details>
    <summary>Arama adayları ve bağlam ({t.hits.length})</summary>
    <p>{t.synthetic ? 'Sentetik örnek · FAISS araması yapılmadı.' : 'Kosinüs benzerliği doğruluk olasılığı değildir.'}</p>
    <p>Modele verilen sıra · {t.context.join(' → ') || 'Boş bağlam'}</p>
    {t.hits.map((h, i) => <section key={h.chunk_id} className="labHit">
      <b>{i + 1}. {h.document_id} · {h.title}</b>
      <small>{h.chunk_id}</small>
      <strong>{h.score === null ? 'Sentetik' : h.score.toFixed(5)} · {t.context.includes(h.chunk_id) ? 'Bağlamda' : 'Elenmiş'}</strong>
      <p>{h.text}</p>
      {h.checked && <small>{h.term || 'Dönem belirsiz'} · Kontrol {h.checked}</small>}
      <Sources items={h.sources} />
    </section>)}
  </details>
}

export function Prompt({ t }: { t: Trial }) {
  if (t.restricted) return <p>İlgili promptun gösterimi kapalı.</p>
  return <details className="labPrompt">
    <summary>Prompt · {methodName(t.method)}</summary>
    <b>Sistem talimatı</b><pre>{t.system || 'Gönderilmedi'}</pre>
    <b>{t.method.endsWith('rag') ? 'Kullanıcı mesajı ve eklenen bağlam' : 'Kullanıcı mesajı'}</b>
    <pre>{t.user || 'Gönderilmedi'}</pre>
    <small>Şablon SHA-256 · {t.prompt_sha256}</small>
  </details>
}

function Review({ review }: { review: NonNullable<Trial['review']> }) {
  return <details><summary>AI ön incelemesi · İnsan onayı bekliyor</summary>
    <p>{review.proper !== null ? 'Yerinde çekimserlik · ' + yes(review.proper)
      : 'Doğru · ' + yes(review.correct) + ' / Eksiksiz · ' + yes(review.complete)}</p>
    <p>Talimat uyumu · {yes(review.instruction)}</p>
    <p>İddia desteği (tam / kısmi / desteksiz / çelişkili) · {review.support.join(' / ')}</p>
    {review.raw_note && <p><b>Ham çıktı</b> · {review.raw_note}</p>}
    <p><b>Nihai yanıt</b> · {review.note}</p>
  </details>
}

export function LabTrial({ t }: { t: Trial }) {
  const rag = t.method.endsWith('rag')
  const m = t.metrics
  const total = m.prompt_eval_count !== null && m.eval_count !== null ? m.prompt_eval_count + m.eval_count : null
  const failed = !t.answer && !t.restricted
  const label = failed ? 'Teknik hata' : t.status === 'answered' ? 'Yanıtlandı' : 'Çekimser'
  const reason = t.decision && reasons[t.decision]
  return <article className={'labBox labTrial' + (rag ? ' labRag' : '')}>
    <header><span className="labSymbol">{rag ? <BookOpen /> : <BrainCircuit />}</span>
      <h3>{rag ? 'RAG' : 'Standard LLM'}</h3>
      <b className="labVersion">{methodName(t.method).replace(/ (Standard|RAG)$/, '')}</b>
      <span className={'labBadge ' + (failed ? 'labFailed' : t.status)}>{label}</span>
    </header>
    <div className="labMetrics">
      <span><Clock3 />{ms(m.total_ms)}</span>
      <span><Layers3 />{total === null ? 'Ölçülmedi' : number(total) + ' token'}</span>
      {rag && !t.restricted && <span><Database />{t.sources.length} kaynak</span>}
    </div>
    <div className="labAnswer">
      {reason && <strong>{reason}</strong>}
      <p>{t.restricted ? 'Kaynak izni nedeniyle tarihsel yanıt gizlendi.' : t.answer || (t.done_reason === 'length' ? 'Token sınırında kesildi. Geçerli nihai yanıt yok.' : 'Nihai yanıt üretilemedi · ' + t.status)}</p>
      {t.follow_up && <p>{t.follow_up}</p>}
      {t.warnings.map(w => <small key={w}>{w}</small>)}
      {t.review?.complete === false && <span className="labFlag">AI ön incelemesi · Eksik yanıt</span>}
    </div>
    {rag && !t.restricted && <details><summary>Kullanılan kaynaklar ({t.sources.length})</summary>
      {t.sources.length ? <Sources items={t.sources} /> : <p>Nihai yanıtta atıf yok.</p>}</details>}
    {!t.restricted && <details><summary>Ham model çıktısı</summary><pre>{t.raw || 'Çıktı alınamadı.'}</pre></details>}
    {rag && <Evidence t={t} />}
    <Prompt t={t} />
    <details><summary>Ölçümler ve doğrulama</summary>
      <p>Giriş / çıkış token · {m.prompt_eval_count ?? 'Ölçülmedi'} / {m.eval_count ?? 'Ölçülmedi'}</p>
      <p>Arama · {rag ? ms(m.retrieval_ms) : 'Uygulanamaz'} · Üretim · {ms(m.generation_ms)}</p>
      <p>JSON şeması geçerli · {yes(t.schema_valid)}</p>
      <p>Atıf biçimi geçerli · {yes(t.auto.citation_format_ok)}</p>
      {rag && <><p>Bağlamla eşleşen referans · {fraction(t.auto.reference_validity)}</p>
        <p>Gerekli kaynak kapsamı · {fraction(t.auto.source_coverage)}</p>
        <p>Bağlantı erişimi · Ölçülmedi</p></>}
    </details>
    {t.review && <Review review={t.review} />}
  </article>
}
