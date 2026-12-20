import { ChartNoAxesColumn, Sparkles } from 'lucide-react'
import { fraction, methodName, number, type Stat } from './labApi'

type Field = Exclude<keyof Stat, 'method' | 'attempts'>
const measures: [Field, string][] = [
  ['tokens', 'Toplam token'], ['latency', 'Medyan süre · ms'],
  ['coverage', 'Tam kaynak kapsamı'], ['abstention', 'Çekimser yanıt'],
]
const estimates: [Field, string][] = [
  ['correct', 'Doğru yanıt'], ['complete', 'Eksiksiz yanıt'], ['proper', 'Yerinde çekimserlik'],
]

function Chart({ rows, field, title }: { rows: Stat[], field: Field, title: string }) {
  const maximum = Math.max(1, ...rows.map(r => typeof r[field] === 'number' ? Number(r[field]) : 1))
  return <figure className="labBox">
    <figcaption>{title}</figcaption>
    {rows.map(row => {
      const value = row[field]
      const score = typeof value === 'number' ? value / maximum : value.value
      return <div className="labBar" key={row.method}>
        <span>{methodName(row.method)}</span>
        <span className="labTrack" aria-hidden="true">
          {score !== null && <i style={{ width: (score * 100) + '%' }} />}
        </span>
        <b>{typeof value === 'number' ? number(value) : fraction(value)}</b>
      </div>
    })}
  </figure>
}

export default function LabCharts({ rows }: { rows: Stat[] }) {
  const failed = rows.filter(r => r.errors)
  return <section className="labCharts">
    <h2><ChartNoAxesColumn /> Kayıtlı ölçümler</h2>
    <p>Bu aşamadaki her yöntem için {rows[0].attempts} deneme. Token ve süre teknik hataları da içerir.
      Çekimserlik oranı tamamlanan denemeler üzerinden hesaplanır. Tam kapsam, yanıt beklenen RAG sorularının kaçında gerekli kaynakların tümüne atıf yapıldığını gösterir.</p>
    <div className="labGrid">{measures.map(([field, title]) =>
      <Chart key={field} rows={rows} field={field} title={title} />)}</div>
    <p className="labNote">{failed.length ? failed.map(r => methodName(r.method) + ' · ' + r.errors + ' teknik hata').join(', ')
      : 'Kayıtlı teknik hata yok.'} Kaynak kapsamı tek başına olgusal doğruluğu göstermez.</p>
    <h2><Sparkles /> AI destekli kalite ön değerlendirmesi</h2>
    <p>İnsan onayı bekliyor. İlk iki grafik yanıt beklenen, son grafik çekimserlik beklenen soruları kapsar.
      Teknik hatalar kalite paydasına girmez.</p>
    <div className="labGrid labEstimates">{estimates.map(([field, title]) =>
      <Chart key={field} rows={rows} field={field} title={title} />)}</div>
  </section>
}
