const sampleRate = 16_000
export const recordingLimitMs = 28_000

export function monitorWaveform(stream: MediaStream, surface: HTMLElement): () => void {
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) return () => {}
  const context = new AudioContext()
  const source = context.createMediaStreamSource(stream)
  const analyser = context.createAnalyser()
  analyser.fftSize = 256
  source.connect(analyser)
  const samples = new Float32Array(analyser.fftSize)
  const bars = surface.querySelectorAll<HTMLElement>('i')
  let frame = 0
  let visible = true
  const observer = new IntersectionObserver(([entry]) => { visible = entry.isIntersecting })
  observer.observe(surface)
  function update() {
    if (visible && !document.hidden) {
      analyser.getFloatTimeDomainData(samples)
      bars.forEach((bar, index) => {
        const chunk = samples.subarray(index * 32, (index + 1) * 32)
        const rms = Math.sqrt(chunk.reduce((sum, sample) => sum + sample * sample, 0) / chunk.length)
        bar.style.transform = `scaleY(${Math.min(1, .16 + rms * 8)})`
      })
    }
    frame = requestAnimationFrame(update)
  }
  frame = requestAnimationFrame(update)
  return () => {
    cancelAnimationFrame(frame)
    observer.disconnect()
    source.disconnect()
    void context.close()
    bars.forEach(bar => bar.style.removeProperty('transform'))
  }
}

export async function wavBase64(recording: Blob): Promise<string> {
  const decoder = new AudioContext()
  let source: AudioBuffer
  try {
    source = await decoder.decodeAudioData(await recording.arrayBuffer())
  } finally {
    await decoder.close()
  }

  const frames = Math.min(sampleRate * 30, Math.round(source.duration * sampleRate))
  const renderer = new OfflineAudioContext(1, frames, sampleRate)
  const player = renderer.createBufferSource()
  player.buffer = source
  player.connect(renderer.destination)
  player.start()
  const samples = (await renderer.startRendering()).getChannelData(0)

  const bytes = new Uint8Array(44 + samples.length * 2)
  const wav = new DataView(bytes.buffer)
  const label = (offset: number, name: string) => bytes.set(new TextEncoder().encode(name), offset)
  label(0, 'RIFF')
  wav.setUint32(4, bytes.length - 8, true)
  label(8, 'WAVEfmt ')
  wav.setUint32(16, 16, true)
  wav.setUint16(20, 1, true)
  wav.setUint16(22, 1, true)
  wav.setUint32(24, sampleRate, true)
  wav.setUint32(28, sampleRate * 2, true)
  wav.setUint16(32, 2, true)
  wav.setUint16(34, 16, true)
  label(36, 'data')
  wav.setUint32(40, samples.length * 2, true)
  samples.forEach((sample, index) => {
    wav.setInt16(44 + index * 2, Math.round(Math.max(-1, Math.min(1, sample)) * 32767), true)
  })
  let binary = ''
  for (let offset = 0; offset < bytes.length; offset += 8192) {
    binary += String.fromCharCode(...bytes.subarray(offset, offset + 8192))
  }
  return btoa(binary)
}
