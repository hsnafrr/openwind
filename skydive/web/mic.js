// Turns microphone audio into 16 kHz mono blocks.
class Mic extends AudioWorkletProcessor {
  constructor() { super(); this.pos = 0; this.sum = 0; this.n = 0; this.out = []; }
  process([input]) {
    const ch = input[0];
    if (ch) for (const s of ch) {
      this.sum += s; this.n++; this.pos += 16000 / sampleRate;
      if (this.pos >= 1) {
        this.pos -= 1; this.out.push(this.sum / this.n); this.sum = this.n = 0;
        if (this.out.length === 512) { this.port.postMessage(new Float32Array(this.out)); this.out = []; }
      }
    }
    return true;
  }
}
registerProcessor("mic", Mic);
