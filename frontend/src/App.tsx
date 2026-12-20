import { useEffect, useRef, useState } from 'react'
import Advisor from './Advisor'
import Lab from './Lab'
import Student from './Student'
import Catalog from './Catalog'
import Opportunities from './Opportunities'
import { Compass, FlaskConical, Menu, Sparkles, Umbrella, X } from 'lucide-react'
import ConnectionStatus from './ConnectionStatus'
import campus from './campus.svg'

export default function App() {
  const [route, setRoute] = useState(location.hash)
  const [open, setOpen] = useState(false)
  const menuButton = useRef<HTMLButtonElement>(null)
  const advisor = route === '#danisman'
  const lab = route === '#ai-lab'
  const [section, search] = route.split('?')
  const params = new URLSearchParams(search)
  const student = ['#profil', '#eslesme', '#plan', '#yasam'].includes(section)
  const [suggestion, setSuggestion] = useState('')
  const home = route === '#baslangic'
  const offers = route.split('?')[0] === '#firsatlar'
  useEffect(() => {
    const change = () => {
      setRoute(location.hash)
      if (location.hash !== '#plan') setSuggestion('')
      setOpen(false)
      window.scrollTo(0, 0)
    }
    window.addEventListener('hashchange', change)
    return () => window.removeEventListener('hashchange', change)
  }, [])
  return (
    <div className="mx-auto w-[91%] max-w-[1160px]">
      <header className="masthead" onKeyDown={event => {
        if (event.key === 'Escape' && open) {
          setOpen(false)
          menuButton.current?.focus()
        }
      }}>
        <a href="#baslangic" className="brand font-serif" onClick={() => setOpen(false)}>
          <Umbrella aria-hidden="true" className="size-7 -rotate-12 sm:size-9" strokeWidth={1.7} />
          <span><strong>Şemsiye</strong> Academy</span>
        </a>
        <button type="button" className="menuButton" ref={menuButton} aria-expanded={open}
          aria-controls="navigation" onClick={() => setOpen(!open)}>
          {open ? <X size={19} /> : <Menu size={19} />} Menü
        </button>
        <nav id="navigation" aria-label="Ana menü" className={open ? 'isOpen' : ''} onClick={() => setOpen(false)}>
          <a href="#baslangic" aria-current={home ? 'page' : undefined}>Başlangıç</a>
          <a href="#kesif" aria-current={!home && !offers && !advisor && !lab && !student ? 'page' : undefined}><Compass size={17} /> Üniversite Keşfi</a>
          <a href="#firsatlar" aria-current={offers ? 'page' : undefined}>Eğitim Fırsatları</a>
          <a href="#danisman" aria-current={advisor ? 'page' : undefined}><Sparkles size={17} /> Akademik Danışman</a>
          <a href="#ai-lab" aria-current={lab ? 'page' : undefined}><FlaskConical size={17} /> AI Lab</a>
          <a href="#profil" aria-current={student ? 'page' : undefined}>Öğrenci alanı</a>
        </nav>
      </header>

      {home ? <main className="pb-10">
        <section className="hero" aria-labelledby="slogan">
          <div>
            <p className="eyebrow">Akıllı Eğitim ve Akademik Kariyer Danışmanlığı</p>
            <h1 id="slogan" className="font-serif">
              Geleceğin,<br />tek bir şemsiyenin<br /><em>altında.</em>
            </h1>
            <p className="max-w-[29rem] text-base leading-relaxed text-[#48594f] sm:text-lg sm:leading-relaxed">
              Şemsiye Academy, yurt içi ve yurt dışındaki üniversiteleri,
              bursları ve akademik projeleri keşfetmene, başvurularını
              tek yerden planlamana yardımcı olur.
            </p>
          </div>
          <img src={campus} alt="" width="620" height="480" className="w-full" />
        </section>
        <a className="exploreLink" href="#kesif"><Compass size={19} /> Üniversiteleri keşfet</a>
        <ConnectionStatus />
      </main> : student ? <Student key={route} route={section} suggestion={suggestion || (params.get('school') ? params.get('school')!.slice(0,240) + ' · Başvuru koşullarını incele' : '')} /> : lab ? <Lab /> : advisor ? <Advisor onPlan={text => { setSuggestion(text); location.hash = '#plan' }} /> : offers ? <Opportunities key={route} ror={new URLSearchParams(route.split('?')[1]).get('ror') ?? ''} /> : <Catalog />}
    </div>
  )
}
