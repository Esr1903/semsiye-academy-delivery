import { useState } from 'react'
import LabCharts from '../LabCharts'
import type { Stat } from '../labApi'
import observatory from '../observatory.svg'
import '../lab.css'

function ratio(numerator: number, denominator: number) {
  return { numerator, denominator, value: denominator ? numerator / denominator : null }
}

// docs/EVALUATION_RESULTS.md — yalnız 72 + 48 ana karşılaştırmalı kayıt.
const groups: Record<string, Stat[]> = {
  'Optimizasyon': [
    { method: 'v1-standard', attempts: 18, tokens: 9039, latency: 2192.5, errors: 1,
      abstention: ratio(7,17), coverage: ratio(0,0), correct: ratio(0,12), complete: ratio(0,12), proper: ratio(1,5) },
    { method: 'v2-standard', attempts: 18, tokens: 10450, latency: 2416.31, errors: 0,
      abstention: ratio(8,18), coverage: ratio(0,0), correct: ratio(0,13), complete: ratio(0,13), proper: ratio(2,5) },
    { method: 'v3-standard', attempts: 18, tokens: 13278, latency: 2046.84, errors: 0,
      abstention: ratio(8,18), coverage: ratio(0,0), correct: ratio(0,13), complete: ratio(0,13), proper: ratio(0,5) },
    { method: 'v3-rag', attempts: 18, tokens: 26877, latency: 1345.6, errors: 0,
      abstention: ratio(5,18), coverage: ratio(11,13), correct: ratio(7,13), complete: ratio(8,13), proper: ratio(3,5) },
  ],
  'Bağımsız değerlendirme': [
    { method: 'v1-standard', attempts: 12, tokens: 5836, latency: 1974.26, errors: 0,
      abstention: ratio(6,12), coverage: ratio(0,0), correct: ratio(0,10), complete: ratio(0,10), proper: ratio(0,2) },
    { method: 'v3-standard', attempts: 12, tokens: 8978, latency: 2022.17, errors: 0,
      abstention: ratio(6,12), coverage: ratio(0,0), correct: ratio(0,10), complete: ratio(0,10), proper: ratio(0,2) },
    { method: 'v3-rag', attempts: 12, tokens: 16963, latency: 1148.68, errors: 0,
      abstention: ratio(10,12), coverage: ratio(2,10), correct: ratio(1,10), complete: ratio(1,10), proper: ratio(2,2) },
    { method: 'v4r1-rag', attempts: 12, tokens: 10490, latency: 1134.38, errors: 0,
      abstention: ratio(8,12), coverage: ratio(4,10), correct: ratio(2,10), complete: ratio(2,10), proper: ratio(2,2) },
  ],
}

export default function Results() {
  const [stage, setStage] = useState('Optimizasyon')
  return <main className="lab">
    <section className="labHero">
      <div><p className="eyebrow">120 kayıtlı deney</p><h1>AI Lab</h1>
        <p>Qwen3 4B Instruct ile yapılan karşılaştırmaların toplu sonuçları.</p></div>
      <img src={observatory} alt="" />
    </section>
    <div className="regions flex flex-wrap gap-2" role="group" aria-label="Deney grubu">
      {Object.keys(groups).map(name => <button key={name} aria-pressed={stage === name}
        onClick={() => setStage(name)}>{name}</button>)}
    </div>
    <LabCharts rows={groups[stage]} />
  </main>
}
