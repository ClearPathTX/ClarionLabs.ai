/**
 * AudioWorklet processor — captures raw PCM16 audio from the mic and posts
 * Float32 buffers to the main thread for encoding and streaming to the backend.
 * Runs on the audio rendering thread (separate from the main JS thread).
 */
class PCMProcessor extends AudioWorkletProcessor {
  process(inputs) {
    const channel = inputs[0]?.[0]
    if (channel) {
      // Transfer a copy so the main thread can encode it without blocking
      this.port.postMessage(channel.slice())
    }
    return true // keep processor alive
  }
}

registerProcessor('pcm-processor', PCMProcessor)
