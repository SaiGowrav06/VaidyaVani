import { useState } from 'react'

type IconName = 'voice' | 'list' | 'quote' | 'check' | 'arrow' | 'plus' | 'alert' | 'clock'

export function Icon({ name, size = 24 }: { name: IconName; size?: number }) {
  const paths: Record<IconName, string> = {
    voice: 'M3 10v4m4-8v12m5-15v18m5-15v12m4-8v4',
    list: 'M8 5h12M8 12h12M8 19h8M3 5h.01M3 12h.01M3 19h.01',
    quote: 'M4 15h5v-5H4v4c0 3 2 4 4 4m6-3h5v-5h-5v4c0 3 2 4 4 4',
    check: 'm5 12 4 4L19 6',
    arrow: 'M4 12h15m-6-6 6 6-6 6',
    plus: 'M5 12h14m-7-7v14',
    alert: 'M12 8v5m0 3h.01M10.3 4.8l-7.5 13A1.5 1.5 0 0 0 4.1 20h15.8a1.5 1.5 0 0 0 1.3-2.2l-7.5-13a2 2 0 0 0-3.4 0Z',
    clock: 'M12 7v5l3 2m6-2a9 9 0 1 1-18 0 9 9 0 0 1 18 0Z',
  }
  return <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24"
    fill="none" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round">
    <path d={paths[name]} />
  </svg>
}

const features: { title: string; description: string; icon: IconName }[] = [
  { title: 'Speak naturally', description: 'Describe your symptoms in Hindi, Kannada, or Tamil. You can mix in English words you normally use.', icon: 'voice' },
  { title: 'Clarify details', description: 'Read your transcript after submitting. If a detail came through incorrectly, you can start again or tell the doctor.', icon: 'list' },
  { title: 'See the evidence', description: 'The original transcript stays available alongside the English translation so the doctor can compare them.', icon: 'quote' },
  { title: 'Review with a doctor', description: 'A doctor reviews the draft and can reply in the language you selected.', icon: 'check' },
]

function VoiceIllustration() {
  const [replay, setReplay] = useState(0)
  return <figure className="voice-illustration">
    <svg key={replay} role="img" aria-label="Illustration of a spoken response becoming a note for review"
      viewBox="0 0 460 330" fill="none" xmlns="http://www.w3.org/2000/svg">
      <defs><pattern id="art-grid" width="32" height="32" patternUnits="userSpaceOnUse">
        <path d="M32 0H0v32" stroke="currentColor" strokeOpacity=".12" />
      </pattern></defs>
      <rect x="1" y="1" width="458" height="328" rx="21" fill="var(--sky)" />
      <rect x="1" y="1" width="458" height="328" rx="21" fill="url(#art-grid)" />
      <circle cx="225" cy="165" r="114" stroke="currentColor" strokeOpacity=".16" strokeDasharray="3 5" />
      <circle cx="225" cy="165" r="85" stroke="currentColor" strokeOpacity=".16" />
      <path d="M125 166h220" stroke="currentColor" strokeOpacity=".38" strokeDasharray="4 6" />
      <rect x="228" y="65" width="171" height="213" rx="14" fill="var(--ivy)" opacity=".12" />
      <g className="art-note">
        <rect x="216" y="51" width="171" height="213" rx="14" fill="var(--paper)" stroke="currentColor" />
        <text x="235" y="85" fill="currentColor" fontSize="12" fontWeight="700">INTAKE NOTE</text>
        <path d="M235 100h131" stroke="currentColor" strokeOpacity=".3" />
        <text x="235" y="128" fill="currentColor" fontSize="11">Reported symptoms</text>
        <path className="art-lines" d="M235 144h116m-116 13h84m-84 35h116m-116 13h66" stroke="currentColor" strokeOpacity=".4" strokeWidth="3" strokeLinecap="round" />
        <text x="235" y="178" fill="currentColor" fontSize="11">Details for the doctor</text>
      </g>
      <g className="art-wave">
        <rect x="45" y="112" width="147" height="103" rx="16" fill="var(--vanilla)" stroke="currentColor" />
        <path d="M65 165h10l6-13 8 26 8-38 8 53 10-66 10 52 8-27 8 23 7-10h23" stroke="currentColor" strokeWidth="2.25" strokeLinecap="round" strokeLinejoin="round" />
      </g>
      <g className="art-review">
        <rect x="278" y="232" width="137" height="38" rx="19" fill="var(--butter)" stroke="currentColor" />
        <path d="m293 251 4 4 8-9" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
        <text x="313" y="255" fill="currentColor" fontSize="11" fontWeight="600">Ready for review</text>
      </g>
    </svg>
    <figcaption><span>Voice to note · Illustration</span></figcaption>
  </figure>
}

export function Welcome({ onStart, demo, voice }: { onStart: () => void; demo: boolean; voice: boolean }) {
  const [active, setActive] = useState<number | null>(0)
  return <section className="welcome">
    <div className="hero editorial-grid">
      <div className="hero-copy">
        <h1>Speak in your language.<br /><em>Be understood with care.</em></h1>
        <p>Tell us what you’re feeling. We’ll help organize the details for a doctor.</p>
        <div className="actions">
          <button className="primary" onClick={onStart}>{demo ? 'Start demo intake' : voice ? 'Start voice intake' : 'Start intake'} <Icon name="arrow" size={19} /></button>
          <a className="secondary-action" href="/doctor">View doctor workspace</a>
        </div>
      </div>
      <VoiceIllustration />
    </div>
    <section className="features" aria-labelledby="features-title">
      <h2 id="features-title">From your words to the doctor’s desk</h2>
      <div className="feature-grid">
        {features.map((feature, index) => <article className={active === index ? 'feature open' : 'feature'} key={feature.title}>
          <h3><button aria-expanded={active === index} aria-controls={`feature-${index}`}
            onClick={() => setActive(value => value === index ? null : index)}>
            <Icon name={feature.icon} /><span>{feature.title}</span><span className="feature-toggle" aria-hidden="true">{active === index ? '−' : '+'}</span>
          </button></h3>
          <div id={`feature-${index}`} className="feature-body" aria-hidden={active !== index}>
            <div><div className="feature-detail">
              <span className="feature-preview" aria-hidden="true"><Icon name={feature.icon} size={23} /><i /><i /></span>
              <p>{demo && index === 0 ? 'Try a scripted fictional response in the demo. Local intake supports microphone recording.'
                : !voice && index === 0 ? 'Choose Hindi, Kannada, or Tamil and type your response. Voice input is available when the local speech model is ready.'
                : feature.description}</p>
            </div></div>
          </div>
        </article>)}
      </div>
    </section>
  </section>
}
