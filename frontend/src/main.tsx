import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { createRoot } from 'react-dom/client'
import { monitorWaveform, recordingLimitMs, wavBase64 } from './audio'
import { Icon, Welcome } from './Editorial'
import './style.css'

type Health = {
  ok: boolean
  demo_mode: boolean
  voice_available: boolean
  offline_playback?: boolean
  project_name: string
  primary_lang: string
  patient_languages?: string[]
  scenarios: Record<string, { text: string }>
}
type Turn = { role: 'patient' | 'assistant'; text: string; text_en?: string; ts?: string; kind?: string }
type Note = Record<'subjective' | 'objective' | 'assessment' | 'plan', string>
type Evidence = { quote: string; turn: number }
type Urgency = 'ROUTINE' | 'URGENT' | 'EMERGENCY'
type Session = {
  id: string
  state: string
  created_at: string
  lang: string
  doctor_reply?: { text: string; text_local: string }
  reviewed: boolean
  turns: Turn[]
  soap: (Note & { uncertainty_flags?: string[] }) | null
  doctor_edits: Partial<Note> | null
  final_urgency?: Urgency
  red_flags?: { rule_id: string; matched_terms: string[]; rationale: string }[]
  metrics?: { turn: number; stt_ms: number; server_total_ms: number }[]
  extraction: {
    chief_complaint: string | null
    symptoms: { name: string; evidence: Evidence[] }[]
    demographics?: { age_years: number | null; sex: string | null }
    uncertainty_notes?: string[]
    missing_fields?: string[]
  }
}
const noteFields = ['subjective', 'objective', 'assessment', 'plan'] as const
const scenarioLabels: Record<string, string> = { routine: 'Fever and cough', chest: 'Chest pain and sweating', obstetric: 'Pregnancy and heavy bleeding' }
const languageNames: Record<string, string> = { hinglish: 'हिन्दी · Hindi', kanglish: 'ಕನ್ನಡ · Kannada', tanglish: 'தமிழ் · Tamil' }
const doctorReplyLabels: Record<string, string> = { hinglish: 'डॉक्टर का संदेश', kanglish: 'ವೈದ್ಯರ ಸಂದೇಶ', tanglish: 'மருத்துவரின் செய்தி' }
const patientSessionKey = 'vaidyavani-patient-session'
const spokenLocale: Record<string, string> = { hinglish: 'hi-IN', kanglish: 'kn-IN', tanglish: 'ta-IN' }
const voiceLabels: Record<string, { prompt: string; start: string; stop: string; listening: string }> = {
  hinglish: { prompt: 'आपको क्या तकलीफ़ है?', start: 'बोलना शुरू करें', stop: 'रोकें और भेजें', listening: 'सुन रहे हैं…' },
  kanglish: { prompt: 'ನಿಮಗೆ ಏನು ತೊಂದರೆ?', start: 'ಮಾತನಾಡಿ', stop: 'ನಿಲ್ಲಿಸಿ ಕಳುಹಿಸಿ', listening: 'ಕೇಳುತ್ತಿದ್ದೇವೆ…' },
  tanglish: { prompt: 'உங்களுக்கு என்ன தொந்தரவு?', start: 'பேசுங்கள்', stop: 'நிறுத்தி அனுப்புங்கள்', listening: 'கேட்கிறோம்…' },
}

function connect(path: string) {
  return new WebSocket(new URL(path, window.location.href.replace(/^http/, 'ws')))
}

function Patient({ health }: { health: Health }) {
  const socket = useRef<WebSocket | null>(null)
  const capture = useRef<{ recorder: MediaRecorder; stream: MediaStream; timer: number; stopMeter: () => void } | null>(null)
  const waveform = useRef<HTMLSpanElement>(null)
  const completed = useRef(false)
  const [scenario, setScenario] = useState(Object.keys(health.scenarios)[0] ?? '')
  const [sessionId, setSessionId] = useState(() => sessionStorage.getItem(patientSessionKey) ?? '')
  const [state, setState] = useState(() => sessionId ? 'DONE' : 'WELCOME')
  const [lang, setLang] = useState(health.primary_lang)
  const [doctorReply, setDoctorReply] = useState('')
  const availableLanguages = health.patient_languages ?? [health.primary_lang]
  const [busy, setBusy] = useState(false)
  const [recording, setRecording] = useState(false)
  const [micPending, setMicPending] = useState(false)
  const [showText, setShowText] = useState(!health.voice_available)
  const [draft, setDraft] = useState('')
  const [turns, setTurns] = useState<Turn[]>([])
  const [error, setError] = useState('')
  const [prompt, setPrompt] = useState('')
  const [question, setQuestion] = useState<string | null>(null)
  const [readBack, setReadBack] = useState<string[]>([])
  const [restoredTranscript, setRestoredTranscript] = useState<string[]>([])
  const [emergency, setEmergency] = useState('')
  const [speaking, setSpeaking] = useState(false)
  const [playbackError, setPlaybackError] = useState('')
  const utterance = useRef<SpeechSynthesisUtterance | null>(null)
  const audioPlayer = useRef<HTMLAudioElement | null>(null)
  const actionPending = useRef(false)
  const [connected, setConnected] = useState(false)
  const labels = voiceLabels[lang]
  useEffect(() => () => {
    const active = capture.current
    if (active) {
      active.recorder.onstop = null
      window.clearTimeout(active.timer)
      active.stopMeter()
      active.stream.getTracks().forEach(track => track.stop())
    }
    socket.current?.close()
    socket.current = null
    if (utterance.current) window.speechSynthesis?.cancel()
    utterance.current = null
    if (audioPlayer.current) { audioPlayer.current.pause(); audioPlayer.current.removeAttribute('src'); audioPlayer.current.load() }
    audioPlayer.current = null
  }, [])

  useEffect(() => {
    if (!sessionId || state !== 'DONE') return
    const controller = new AbortController()
    async function checkReply() {
      try {
        const response = await fetch('/api/patient/' + sessionId + '/reply', {
          signal: controller.signal, cache: 'no-store',
        })
        if (response.status === 404) {
          if (!controller.signal.aborted) {
            sessionStorage.removeItem(patientSessionKey)
            setSessionId('')
            setState('CONSENT')
            setDoctorReply('')
            setTurns([])
            setEmergency('')
            setRestoredTranscript([])
          }
          return
        }
        if (!response.ok) return
        const result = await response.json()
        if (!controller.signal.aborted) {
          setDoctorReply(result.text ?? '')
          setLang(result.lang)
          setEmergency(result.emergency ?? '')
          setRestoredTranscript(result.transcript ?? [])
        }
      } catch {
        // The next poll retries a temporary connection failure.
      }
    }
    void checkReply()
    const poll = window.setInterval(() => void checkReply(), 3000)
    return () => { controller.abort(); window.clearInterval(poll) }
  }, [sessionId, state])

  function stopPlayback() {
    if (audioPlayer.current) {
      const audio = audioPlayer.current
      audioPlayer.current = null
      audio.pause()
      audio.removeAttribute('src')
      audio.load()
    }
    if (utterance.current) {
      utterance.current = null
      window.speechSynthesis?.cancel()
    }
    setSpeaking(false)
  }

  function play(text: string, language: string, automatic = false,
    source: 'prompt' | 'reply' | 'emergency' = 'prompt', id = sessionId, preferServer = true) {
    stopPlayback()
    if (preferServer && health.offline_playback && id) {
      const audio = new Audio('/api/patient/' + id + '/speech/' + source)
      audioPlayer.current = audio
      setPlaybackError('')
      audio.onplaying = () => { if (audioPlayer.current === audio) setSpeaking(true) }
      audio.onended = () => { if (audioPlayer.current === audio) stopPlayback() }
      void audio.play().catch(() => {
        if (audioPlayer.current === audio) play(text, language, automatic, source, id, false)
      })
      return
    }
    const synthesizer = window.speechSynthesis
    const locale = spokenLocale[language]
    const voice = synthesizer?.getVoices().find(candidate =>
      candidate.localService && candidate.lang.toLowerCase().split(/[-_]/)[0] === locale?.split('-')[0],
    )
    if (!voice) {
      if (!automatic) setPlaybackError('Audio playback is unavailable. You can still read the message.')
      return
    }
    setPlaybackError('')
    const line = new SpeechSynthesisUtterance(text)
    line.lang = locale
    line.voice = voice
    utterance.current = line
    line.onstart = () => { if (utterance.current === line) setSpeaking(true) }
    line.onend = () => { if (utterance.current === line) stopPlayback() }
    line.onerror = () => {
      if (utterance.current !== line) return
      stopPlayback()
      if (!automatic) setPlaybackError('Playback could not start. The message is available as text.')
    }
    synthesizer.speak(line)
  }

  function start() {
    if (actionPending.current) return
    actionPending.current = true
    window.speechSynthesis?.getVoices()
    setBusy(true)
    setError('')
    const id = crypto.randomUUID()
    const ws = connect('/ws/patient/' + id)
    setSessionId(id)
    socket.current = ws
    ws.onopen = () => ws.send(JSON.stringify({ type: 'start', lang, scenario }))
    ws.onmessage = ({ data }) => {
      if (socket.current !== ws) return
      const event = JSON.parse(data)
      if (event.type === 'state') {
        completed.current = event.state === 'DONE'
        if (completed.current) sessionStorage.setItem(patientSessionKey, id)
        setState(event.state)
        setQuestion(event.question ?? null)
        actionPending.current = false
        setConnected(true)
        setBusy(false)
        if (event.state === 'CHIEF_COMPLAINT') play(labels?.prompt || 'What is troubling you?', lang, true, 'prompt', id)
      }
      if (event.type === 'transcript') {
        setTurns(previous => [...previous, event])
        setDraft('')
      }
      if (event.type === 'assistant') {
        const responses = event.read_back ?? []
        setPrompt(event.text)
        setReadBack(responses)
        if (event.use_browser_tts) play([...responses, event.text].join('। '), lang, true, 'prompt', id)
      }
      if (event.type === 'emergency') {
        setEmergency(event.text)
        play(event.text, lang, true, 'emergency', id)
      }
      if (event.type === 'error') {
        actionPending.current = false
        setBusy(false)
        if (event.code === 'NO_SPEECH') {
          setError('Speech wasn’t clear. Please record again and speak closer to the microphone.')
        } else if (event.code === 'STT_FAIL' || event.code === 'STT_UNAVAILABLE') {
          setShowText(true)
          setError('Could not transcribe the recording. Try speaking again or use the text fallback.')
        } else {
          setError('Intake could not continue (' + event.code + ').')
        }
      }
    }
    ws.onclose = () => {
      if (socket.current !== ws) return
      actionPending.current = false
      setConnected(false)
      setBusy(false)
      const active = capture.current
      if (active) {
        capture.current = null
        active.recorder.onstop = null
        window.clearTimeout(active.timer)
        active.stopMeter()
        active.stream.getTracks().forEach(track => track.stop())
        setRecording(false)
      }
      if (!completed.current) setError('Connection closed. Refresh to begin a new intake.')
    }
  }

  async function startRecording() {
    stopPlayback()
    const ws = socket.current
    if (!ws || ws.readyState !== WebSocket.OPEN) {
      setError('The intake connection is closed. Refresh to try again.')
      return
    }
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
      setShowText(true)
      setError('Microphone recording requires localhost or HTTPS and a browser with microphone support.')
      return
    }
    setMicPending(true)
    setError('')
    let stream: MediaStream | undefined
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      if (socket.current !== ws || ws.readyState !== WebSocket.OPEN) {
        stream.getTracks().forEach(track => track.stop())
        return
      }
      const microphone = stream
      const recorder = new MediaRecorder(microphone)
      const chunks: Blob[] = []
      let failed = false
      recorder.ondataavailable = ({ data }) => { if (data.size) chunks.push(data) }
      recorder.onerror = () => { failed = true }
      recorder.onstop = async () => {
        const active = capture.current
        if (!active || active.recorder !== recorder) return
        window.clearTimeout(active.timer)
        active.stopMeter()
        microphone.getTracks().forEach(track => track.stop())
        capture.current = null
        setRecording(false)
        actionPending.current = true
        setBusy(true)
        try {
          if (failed || !chunks.length) throw new Error()
          const data = await wavBase64(new Blob(chunks, { type: recorder.mimeType }))
          if (ws.readyState !== WebSocket.OPEN) throw new Error()
          ws.send(JSON.stringify({ type: 'audio', mime: 'audio/wav', data_b64: data }))
        } catch {
          actionPending.current = false
          setBusy(false)
          setError('Could not send that recording. Try again or use the text fallback.')
          setShowText(true)
        }
      }
      recorder.start()
      const timer = window.setTimeout(() => { if (recorder.state !== 'inactive') recorder.stop() }, recordingLimitMs)
      let stopMeter = () => {}
      try {
        if (waveform.current) stopMeter = monitorWaveform(microphone, waveform.current)
      } catch {
        // Microphone capture still works if the browser cannot analyze its signal.
      }
      capture.current = { recorder, stream: microphone, timer, stopMeter }
      setRecording(true)
    } catch {
      stream?.getTracks().forEach(track => track.stop())
      setError('Could not open the microphone. Check browser and Windows microphone permissions.')
      setShowText(true)
    } finally {
      setMicPending(false)
    }
  }

  function stopRecording() {
    const active = capture.current
    if (active && active.recorder.state !== 'inactive') active.recorder.stop()
  }

  function send(event: FormEvent) {
    event.preventDefault()
    if (busy || recording || micPending || !draft.trim() || socket.current?.readyState !== WebSocket.OPEN) return
    sendAction({ type: 'text', text: draft })
  }

  function sendAction(action: { type: 'text' | 'confirm' | 'correct' | 'skip' | 'read_back'; text?: string }) {
    if (actionPending.current || socket.current?.readyState !== WebSocket.OPEN) return
    actionPending.current = true
    stopPlayback()
    setPlaybackError('')
    setBusy(true)
    setError('')
    socket.current.send(JSON.stringify(action))
  }

  if (state === 'WELCOME') return <Welcome demo={health.demo_mode} voice={health.voice_available} onStart={() => setState('CONSENT')} />

  const displayedTurns = turns.length ? turns.map(turn => turn.text) : restoredTranscript
  const promptText = prompt || labels?.prompt || 'What is troubling you?'
  const canRespond = connected && !busy && !recording && !micPending
  const playback = (text: string, source: 'prompt' | 'reply' | 'emergency' = 'prompt') => speaking
    ? <button type="button" onClick={stopPlayback}>Stop playback</button>
    : <button type="button" disabled={recording || micPending || busy} onClick={() => play(text, lang, false, source)}>Listen</button>

  return <section className="patient card">
    <div className="patient-meta">
      <span className="eyebrow">{languageNames[lang] ?? lang}</span>
      {state !== 'CONSENT' && state !== 'DONE' && <span className={`conversation-status ${recording ? 'is-listening' : ''}`} role="status">
        <Icon name={recording ? 'voice' : busy ? 'clock' : 'check'} size={16} />
        {recording ? 'Listening' : busy ? 'Understanding' : micPending ? 'Microphone permission' : speaking ? 'Speaking' : connected ? 'Ready' : 'Disconnected'}
      </span>}
    </div>
    {state === 'CONSENT' ? <>
      <h1>{health.demo_mode ? 'Start a demo intake' : 'Start your intake'}</h1>
      <p>{health.demo_mode ? 'Use a fictional example. The app saves the transcript and draft note for review.' : 'Your response is shared with the doctor as text. The recording is processed on this computer and is never saved.'}</p>
      <p className="consent-note">A clinician reviews your intake. You can choose whether to allow microphone access after you consent.</p>
      {availableLanguages.length > 1 && <label>Choose your language
        <select disabled={busy} value={lang} onChange={event => setLang(event.target.value)}>
          {availableLanguages.map(language => <option value={language} key={language}>{languageNames[language] ?? language}</option>)}
        </select>
      </label>}
      {health.demo_mode && <label>Demo scenario<select disabled={busy} value={scenario} onChange={event => setScenario(event.target.value)}>
        {Object.keys(health.scenarios).map(key => <option key={key} value={key}>{scenarioLabels[key] ?? key}</option>)}
      </select></label>}
      <div className="actions"><button className="primary" disabled={busy} onClick={start}>{busy ? 'Connecting…' : 'I agree'}</button>
        <button disabled={busy} onClick={() => setState('WELCOME')}>Back</button></div>
    </> : <>
      {emergency ? <div className="emergency-notice" role="alert">
        <h1><Icon name="alert" size={32} />{health.demo_mode ? 'Demo emergency alert' : 'Possible emergency'}</h1>
        <p>{emergency}</p>
        <div className="actions">{!health.demo_mode && <a className="emergency-call" href="tel:112">Call 112</a>}{playback(emergency, 'emergency')}</div>
      </div> : <h1>{state === 'DONE' ? 'Intake saved' : promptText}</h1>}
      {state === 'DONE' ? <>
        <p>{emergency ? 'The intake and alert are visible in the doctor workspace.' : 'Your response is ready in the doctor view.'}</p>
        <div aria-live="polite">
          {doctorReply ? <div className="turn reply"><h2>{doctorReplyLabels[lang] ?? 'Doctor’s message'}</h2><p>{doctorReply}</p>{playback(doctorReply, 'reply')}</div> :
            !emergency && <p>Waiting for a doctor’s reply…</p>}
        </div>
        <button onClick={() => { sessionStorage.removeItem(patientSessionKey); window.location.reload() }}>Start another intake</button>
      </> : state === 'CONFIRM' ? <>
        <div className="read-back" aria-label="Your read-back">{readBack.map((text, index) => <p className="turn" key={index}>{text}</p>)}</div>
        <div className="actions">
          <button className="primary" disabled={!canRespond} onClick={() => sendAction({ type: 'confirm' })}>Yes, send to doctor</button>
          <button disabled={!canRespond} onClick={() => sendAction({ type: 'correct' })}>Correct something</button>
          {playback([...readBack, promptText].join('। '))}
        </div>
      </> : <>
        <div className="actions">{playback(promptText)}
          {state === 'FOLLOWUP_LOOP' && <><button disabled={!canRespond} onClick={() => sendAction({ type: 'skip' })}>Skip question</button>
            <button disabled={!canRespond} onClick={() => sendAction({ type: 'read_back' })}>Review now</button></>}
          {state === 'CORRECTION' && <button disabled={!canRespond} onClick={() => sendAction({ type: 'read_back' })}>Back to read-back</button>}
        </div>
        {health.voice_available && <div className="voice">
          <button type="button" className={recording ? 'mic recording' : 'mic primary'} disabled={busy || micPending || (!connected && !recording)}
            onClick={recording ? stopRecording : () => void startRecording()}>
            <svg viewBox="0 0 24 24" width="26" height="26" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2">
              {recording ? <rect x="6" y="6" width="12" height="12" rx="2" /> : <><rect x="9" y="3" width="6" height="12" rx="3" /><path d="M5 11v1a7 7 0 0 0 14 0v-1M12 19v3" /></>}
            </svg>
            {recording ? labels?.stop ?? 'Stop and send' : labels?.start ?? 'Start speaking'}
            <span className="mic-wave" ref={waveform} aria-hidden="true">
              {Array.from({ length: 8 }, (_, index) => <i key={index} />)}
            </span>
          </button>
          <p>{recording ? labels?.listening ?? 'Listening…' : busy ? 'Transcribing and saving…' : micPending ? 'Waiting for microphone permission…' : 'Tap the microphone, speak, then tap again to send.'}</p>
          <button type="button" aria-expanded={showText} disabled={recording || busy || micPending} onClick={() => setShowText(value => !value)}>Type instead</button>
        </div>}
        {!health.demo_mode && !health.voice_available && <p>Voice setup is unavailable on this computer. You can still type a response.</p>}
        {showText && <form onSubmit={send}>
          <label>Type your response<textarea value={draft} onChange={event => setDraft(event.target.value)} maxLength={4000} rows={3} /></label>
          <div className="actions">
            {health.demo_mode && state !== 'CORRECTION' && <button type="button" disabled={!canRespond} onClick={() =>
              setDraft(question === 'duration' ? 'Kal se.' : question === 'severity' ? '4 out of 10.' : health.scenarios[scenario].text)}>Use scripted example</button>}
            <button className="primary" disabled={!canRespond || !draft.trim()}>{busy ? 'Sending…' : 'Send response'}</button>
          </div>
        </form>}
      </>}
      {displayedTurns.length > 0 && state !== 'CONFIRM' && <details className="disclosure" open={state === 'DONE'}>
        <summary>Your transcript</summary>
        {displayedTurns.map((text, index) => <p className="turn" key={index}>{text}</p>)}
      </details>}
    </>}
    {!health.demo_mode && !emergency && <p className="emergency-help">
      Immediate danger? <a href="tel:112">Call 112</a>.
    </p>}
    {error && <p role="alert" className="error">{error}</p>}
    {playbackError && <p role="status">{playbackError}</p>}
  </section>
}

function ReplyComposer({ session, onSent }: { session: Session; onSent: () => Promise<void> }) {
  const [text, setText] = useState('')
  const [localized, setLocalized] = useState('')
  const [error, setError] = useState('')
  const [working, setWorking] = useState<'preview' | 'send' | null>(null)
  const language = languageNames[session.lang] ?? session.lang

  async function submit(action: 'preview' | 'send') {
    setWorking(action)
    setError('')
    try {
      const response = await fetch('/api/sessions/' + session.id + '/reply' + (action === 'preview' ? '/preview' : ''), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(action === 'preview' ? { text } : { text, text_local: localized }),
      })
      const result = await response.json()
      if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : 'Could not process the doctor’s reply.')
      if (action === 'preview') setLocalized(result.text_local)
      else {
        setText('')
        setLocalized('')
        await onSent()
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not process the doctor’s reply.')
    } finally {
      setWorking(null)
    }
  }

  return <section className="reply-composer">
    <h3>Reply to patient</h3>
    {session.doctor_reply && <p className="turn"><strong>Latest reply sent</strong>{session.doctor_reply.text_local}</p>}
    <label>Message in English<textarea maxLength={4000} rows={3} disabled={!!working} value={text} onChange={event => {
      setText(event.target.value)
      setLocalized('')
    }} /></label>
    <button disabled={!!working || !text.trim()} onClick={() => void submit('preview')}>{working === 'preview' ? 'Translating…' : 'Preview translation'}</button>
    <label>Patient message in {language}<textarea maxLength={4000} rows={3} disabled={!!working} value={localized} onChange={event => setLocalized(event.target.value)} /></label>
    <p>Review the patient-language text before sending.</p>
    {error && <p role="alert" className="error">{error}</p>}
    <button className="primary" disabled={!!working || !text.trim() || !localized.trim()} onClick={() => void submit('send')}>{working === 'send' ? 'Sending…' : 'Send to patient'}</button>
  </section>
}

function UrgencyBadge({ urgency }: { urgency: Urgency }) {
  return <span className={`urgency ${urgency.toLowerCase()}`}>
    <Icon name={urgency === 'ROUTINE' ? 'clock' : 'alert'} size={15} />
    {urgency === 'ROUTINE' ? 'No escalation recorded' : urgency === 'URGENT' ? 'Urgent' : 'Emergency'}
  </span>
}

function WaitTime({ created }: { created: string }) {
  const [now, setNow] = useState(Date.now)
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 30_000)
    return () => window.clearInterval(timer)
  }, [])
  const minutes = Math.max(0, Math.floor((now - Date.parse(created)) / 60_000))
  return <time dateTime={created}>{minutes < 1 ? 'Just added' : `${minutes} min ago`}</time>
}

function NoteReview({ session, onSaved }: { session: Session; onSaved: () => Promise<void> }) {
  const [edits, setEdits] = useState<Note | null>(null)
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  if (!session.soap) return <p>Waiting for the patient’s response.</p>
  const note = session.soap
  const fields = Object.fromEntries(noteFields.map(field => [field, session.doctor_edits?.[field] ?? note[field]])) as Note

  async function confirm() {
    setSaving(true)
    setError('')
    setMessage('')
    try {
      const response = await fetch('/api/sessions/' + session.id + '/review', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ confirmed: true, edits: edits ?? {} }),
      })
      if (!response.ok) throw new Error()
      setEdits(null)
      setMessage(edits ? 'Edits saved and note confirmed.' : 'Note confirmed.')
      await onSaved()
    } catch {
      setError('Could not save the note. Try again.')
    } finally {
      setSaving(false)
    }
  }

  return <>
    <span className="status"><Icon name={session.reviewed ? 'check' : 'clock'} size={15} />
      {session.reviewed ? (session.doctor_edits ? 'Reviewed · Edited' : 'Reviewed') : 'AI-generated · Unreviewed'}
    </span>
    <div className="note-sections">{noteFields.map(field => <section className="note-section" key={field}>
      {edits ? <label>{field}<textarea rows={3} disabled={saving} value={edits[field]}
        onChange={event => setEdits({ ...edits, [field]: event.target.value })} /></label>
        : <><h3>{field}</h3><p>{fields[field]}</p></>}
    </section>)}</div>
    <div className="actions">
      {(edits || !session.reviewed) && <button className="primary" disabled={saving} onClick={() => void confirm()}>
        {saving ? 'Saving…' : edits ? 'Save and confirm' : 'Confirm note'}
      </button>}
      <button disabled={saving} onClick={() => { setEdits(edits ? null : fields); setMessage(''); setError('') }}>
        {edits ? 'Cancel edits' : 'Edit note'}
      </button>
    </div>
    {message && <p role="status">{message}</p>}
    {error && <p role="alert" className="error">{error}</p>}
  </>
}

function Doctor({ demo }: { demo: boolean }) {
  const [sessions, setSessions] = useState<Session[]>([])
  const [selected, setSelected] = useState('')
  const [error, setError] = useState('')
  const [queueError, setQueueError] = useState('')
  const [working, setWorking] = useState(false)
  const [translation, setTranslation] = useState(true)
  const [panel, setPanel] = useState('queue')
  const [alertedSession, setAlertedSession] = useState('')
  const [highlight, setHighlight] = useState<{ sessionId: string; evidence: Evidence } | null>(null)
  const refreshNumber = useRef(0)
  const newest = sessions.reduce<Session | undefined>((current, item) => {
    const lastActivity = (entry: Session) => entry.turns.at(-1)?.ts ?? entry.created_at
    return !current || lastActivity(item) > lastActivity(current) ? item : current
  }, undefined)
  const session = sessions.find(item => item.id === selected) ?? newest

  const refresh = useCallback(async (signal?: AbortSignal) => {
    const request = ++refreshNumber.current
    try {
      const response = await fetch('/api/sessions', { signal, cache: 'no-store' })
      if (!response.ok) throw new Error()
      const result = await response.json()
      if (!signal?.aborted && request === refreshNumber.current) {
        setSessions(result)
        setQueueError('')
      }
    } catch {
      if (!signal?.aborted && request === refreshNumber.current) setQueueError('Could not load the intake queue. Retrying…')
    }
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    let timer: number
    let ws: WebSocket
    function subscribe() {
      ws = connect('/ws/doctor')
      ws.onmessage = ({ data }) => {
        const event = JSON.parse(data)
        if (event.type === 'emergency_alert') setAlertedSession(event.id)
        void refresh(controller.signal)
      }
      ws.onclose = () => {
        if (!controller.signal.aborted) timer = window.setTimeout(subscribe, 2000)
      }
    }
    void refresh(controller.signal)
    subscribe()
    const poll = window.setInterval(() => void refresh(controller.signal), 3000)
    return () => { controller.abort(); clearTimeout(timer); clearInterval(poll); ws.close() }
  }, [refresh])

  async function removeSession() {
    if (!session || !window.confirm('Delete this intake and its transcript?')) return
    setWorking(true)
    setError('')
    try {
      const response = await fetch('/api/sessions/' + session.id, { method: 'DELETE' })
      if (!response.ok) throw new Error()
      setSelected('')
      setPanel('queue')
      await refresh()
    } catch {
      setError('Could not update this intake.')
    } finally {
      setWorking(false)
    }
  }

  function selectEvidence(evidence: Evidence) {
    if (!session) return
    setTranslation(false)
    setPanel('evidence')
    setHighlight({ sessionId: session.id, evidence })
    requestAnimationFrame(() => document.getElementById(`turn-${evidence.turn}`)?.scrollIntoView({ block: 'nearest' }))
  }

  return <section className="doctor-workspace">
    <div className="workspace-heading">
      <h1>Clinical intake workspace</h1>
      <span className="mode"><span />{queueError ? 'Reconnecting' : demo ? 'Demo · Connected' : 'Live · Local'}</span>
    </div>
    {queueError && <p role="alert" className="error">{queueError}</p>}
    {error && <p role="alert" className="error">{error}</p>}
    {alertedSession && sessions.some(item => item.id === alertedSession) && <div className="workspace-alert" role="alert">
      <span><Icon name="alert" size={20} />{demo ? 'Demo emergency intake' : 'Possible emergency intake'}</span>
      <button onClick={() => { setSelected(alertedSession); setPanel('note'); setAlertedSession('') }}>View intake</button>
    </div>}
    <nav className="workspace-navigation" aria-label="Workspace panels">
      {['queue', 'note', 'evidence'].map(item => <button key={item} aria-pressed={panel === item}
        aria-controls={`workspace-${item}`} disabled={item !== 'queue' && !session}
        onClick={() => setPanel(item)}>{item}</button>)}
    </nav>
    <div className="desk" data-panel={panel}>
      <aside className="queue workspace-panel" id="workspace-queue" aria-label="Sessions">
        <h2>Patient queue <span>{sessions.length}</span></h2>
        {sessions.length ? sessions.map(item => {
          const turn = item.turns.find(turn => turn.role === 'patient')
          const response = turn?.text_en ?? turn?.text
          const demographics = item.extraction.demographics
          return <button key={item.id} aria-pressed={item.id === session?.id} onClick={() => { setSelected(item.id); setPanel('note') }}>
            <div className="queue-meta">{item.final_urgency && <UrgencyBadge urgency={item.final_urgency} />}<WaitTime created={item.created_at} /></div>
            <span className="queue-label">{item.extraction.chief_complaint ?? response ?? 'New intake'}</span>
            <small>{item.reviewed ? 'Reviewed' : item.state === 'DONE' ? 'Draft ready' : 'In progress'}</small>
            {demographics && (demographics.age_years !== null || demographics.sex) && <small>
              {[demographics.age_years === null ? '' : `${demographics.age_years} years`, demographics.sex].filter(Boolean).join(' · ')}
            </small>}
          </button>
        }) : <p>Patient intakes will appear here.</p>}
      </aside>
      {session && <>
        <article className="workspace-panel note-pane" id="workspace-note">
          <div className="panel-heading"><h2>SOAP note</h2>{session.final_urgency && <UrgencyBadge urgency={session.final_urgency} />}</div>
          <NoteReview key={session.id} session={session} onSaved={refresh} />
          {session.extraction.symptoms.map(symptom => <div className="evidence" key={symptom.name}>
            <strong>{symptom.name}</strong>{symptom.evidence.map(hit => <button className="evidence-chip" key={`${hit.turn}-${hit.quote}`}
              aria-pressed={highlight?.sessionId === session.id && highlight.evidence.quote === hit.quote && highlight.evidence.turn === hit.turn}
              onClick={() => selectEvidence(hit)}><Icon name="quote" size={16} /> “{hit.quote}” · Turn {hit.turn}</button>)}
          </div>)}
          <div className="actions">
            <button className="text-button delete-session" disabled={working} onClick={() => void removeSession()}>Delete session</button>
          </div>
          {session.state === 'DONE' && <ReplyComposer key={session.id} session={session} onSent={refresh} />}
        </article>
        <article className="workspace-panel evidence-pane" id="workspace-evidence">
          <h2>Transcript</h2>
          <p>{languageNames[session.lang] ?? session.lang}</p>
          {session.turns.some(turn => turn.text_en) && <label className="toggle"><input type="checkbox" checked={translation} onChange={event => setTranslation(event.target.checked)} />English translation</label>}
          {session.turns.map((turn, index) => {
            const quote = !translation && highlight?.sessionId === session.id && highlight.evidence.turn === index + 1
              ? highlight.evidence.quote : ''
            const display = (translation && turn.text_en) || turn.text
            const offset = quote ? display.indexOf(quote) : -1
            return <p className="turn" id={`turn-${index + 1}`} key={index}>
              <strong>{turn.role} · Turn {index + 1}</strong>
              {offset < 0 ? display : <>{display.slice(0, offset)}<mark>{quote}</mark>{display.slice(offset + quote.length)}</>}
            </p>
          })}
          {!session.turns.length && <p>The transcript will appear when the patient submits their response.</p>}
          {session.red_flags?.length ? <section className="clinical-detail"><h3>Red-flag audit</h3>
            {session.red_flags.map(flag => <p key={flag.rule_id}><strong>{flag.rule_id}</strong><br />{flag.matched_terms.join(' · ')}<br />{flag.rationale}</p>)}
          </section> : null}
          <section className="clinical-detail"><h3>Missing information and uncertainty</h3>
            {session.extraction.missing_fields?.length ? <ul>{session.extraction.missing_fields.map(field => <li key={field}>{field}</li>)}</ul> : <p>No missing fields recorded.</p>}
            {[...new Set([...(session.extraction.uncertainty_notes ?? []), ...(session.soap?.uncertainty_flags ?? [])])].map(note => <p key={note}>{note}</p>)}
          </section>
          {!!session.metrics?.length && <details className="disclosure">
            <summary>Measured timing</summary>
            <ul>{session.metrics.map(metric => <li key={metric.turn}>Turn {metric.turn} · Server {metric.server_total_ms} ms
              {!demo && metric.stt_ms > 0 ? ` · Speech processing ${metric.stt_ms} ms` : ''}</li>)}</ul>
          </details>}
        </article>
      </>}
    </div>
  </section>
}

function App() {
  const [health, setHealth] = useState<Health>()
  const [failed, setFailed] = useState(false)
  const isDoctor = window.location.pathname === '/doctor'
  useEffect(() => {
    fetch('/api/health').then(response => {
      if (!response.ok) throw new Error()
      return response.json()
    }).then(value => { setHealth(value); document.title = value.project_name }).catch(() => setFailed(true))
  }, [])
  return <>
    <header className="app-header"><div className="header-inner">
      <a href="/patient" className="brand"><span className="brand-mark"><Icon name="voice" size={22} /></span>{health?.project_name ?? 'VaidyaVani'}</a>
      <nav aria-label="Workspace"><a href="/patient" aria-current={!isDoctor ? 'page' : undefined}>Patient</a><a href="/doctor" aria-current={isDoctor ? 'page' : undefined}>Doctor</a></nav>
    </div>
    </header>
    <main className={isDoctor ? 'doctor-main' : 'patient-main'}>
      {failed ? <section className="card patient"><h1>Connection unavailable</h1><p role="alert">The local backend could not be reached.</p>
        <button className="primary" onClick={() => window.location.reload()}>Retry connection</button></section> :
        !health ? <p role="status">Connecting…</p> :
        !health.ok ? <p className="card">The local backend is not ready. Restart it and refresh this page.</p> :
        isDoctor ? <Doctor demo={health.demo_mode} /> : <>
          <div className="patient-context"><span className="mode"><span />{health.demo_mode ? 'Synthetic demo' : health.voice_available ? 'Local voice intake' : 'Local intake'}</span>
            <span>{(health.patient_languages ?? [health.primary_lang]).map(lang => (languageNames[lang] ?? lang).split(' · ').at(-1)).join(' · ')}</span>
          </div>
          <Patient health={health} />
        </>}
    </main>
    <footer>Decision-support tool. Not a diagnosis. A qualified clinician must review.</footer>
  </>
}

createRoot(document.getElementById('root')!).render(<App />)
