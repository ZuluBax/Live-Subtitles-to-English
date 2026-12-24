// Cuts the live audio into chunks at natural pauses so words are rarely split.
// Input: Float32 blocks at 16 kHz. Output: Int16Array chunks (or null).

// Speed vs accuracy for the FINAL line of each sentence. The live preview already shows words within
// about a second, so finals can afford to wait for a whole phrase. Real-stream samples showed 2-second
// fragments were often mistranslated, while the same audio joined into longer chunks came out right.
export const PRESETS = {
  fast: { minSec: 2, pauseSec: 0.3, maxSec: 6 },
  balanced: { minSec: 3.5, pauseSec: 0.4, maxSec: 9 },
  accurate: { minSec: 5, pauseSec: 0.5, maxSec: 12 },
};

export class Chunker {
  constructor(opts = {}) {
    this.cfg = { sampleRate: 16000, quietRms: 0.012, prerollSec: 0.25, searchSec: 1.5, partialEverySec: 1, minPartialSec: 0.8, ...PRESETS.balanced };
    this.utterance = 0; // id of the sentence being collected; goes up each time a chunk is sent for good
    this.lastFlushedId = -1;
    this.configure(opts);
    this.reset();
  }

  configure(opts) {
    Object.assign(this.cfg, opts); // keeps any audio already buffered
  }

  reset() {
    this.entries = []; // { block, quiet, rms }
    this.samples = 0;
    this.quietSamples = 0;
    this.hadVoice = false;
    this.lastSnapSamples = 0;
  }

  // A copy of everything collected so far for the current sentence, for a quick rough translation
  // while she is still talking. Does not remove anything from the buffer.
  snapshot() {
    const { sampleRate, partialEverySec, minPartialSec } = this.cfg;
    if (!partialEverySec || !this.hadVoice) return null;
    if (this.samples < minPartialSec * sampleRate) return null;
    if (this.samples - this.lastSnapSamples < partialEverySec * sampleRate) return null;
    this.lastSnapSamples = this.samples;
    return { id: this.utterance, pcm: Chunker.#toInt16(this.entries, this.entries.length) };
  }

  static #toInt16(entries, count) {
    let total = 0;
    for (let i = 0; i < count; i++) total += entries[i].block.length;
    const out = new Int16Array(total);
    let o = 0;
    for (let i = 0; i < count; i++) {
      const { block } = entries[i];
      for (let j = 0; j < block.length; j++) out[o++] = Math.max(-1, Math.min(1, block[j])) * 32767;
    }
    return out;
  }

  static rms(block) {
    let sum = 0;
    for (let i = 0; i < block.length; i++) sum += block[i] * block[i];
    return Math.sqrt(sum / (block.length || 1));
  }

  push(block) {
    const { sampleRate, quietRms, minSec, maxSec, pauseSec, prerollSec } = this.cfg;
    const rms = Chunker.rms(block);
    const quiet = rms < quietRms;
    this.entries.push({ block, quiet, rms });
    this.samples += block.length;
    if (quiet) this.quietSamples += block.length;
    else {
      this.quietSamples = 0;
      this.hadVoice = true;
    }

    if (!this.hadVoice) {
      // Only silence so far: keep a short lead-in so the first word isn't clipped.
      this.#trimTo(prerollSec);
      return null;
    }
    const seconds = this.samples / sampleRate;
    if (seconds >= maxSec) return this.#flushForced();
    if (seconds >= minSec && this.quietSamples / sampleRate >= pauseSec) return this.#flush(this.entries.length);
    return null;
  }

  #trimTo(sec) {
    const keep = Math.floor(sec * this.cfg.sampleRate);
    while (this.entries.length > 1 && this.samples - this.entries[0].block.length >= keep) {
      this.samples -= this.entries.shift().block.length;
    }
    this.quietSamples = this.samples;
  }

  // Still talking at the maximum length: cut at the quietest moment of the last second or so,
  // and keep the rest for the next chunk.
  #flushForced() {
    const searchBlocks = Math.max(1, Math.floor((this.cfg.searchSec * this.cfg.sampleRate) / this.entries[0].block.length));
    let cut = this.entries.length - 1;
    for (let i = this.entries.length - 1; i >= Math.max(0, this.entries.length - searchBlocks); i--) {
      if (this.entries[i].rms < this.entries[cut].rms) cut = i;
    }
    return this.#flush(cut + 1);
  }

  #flush(count) {
    const out = Chunker.#toInt16(this.entries, count);
    const rest = this.entries.slice(count);
    this.lastFlushedId = this.utterance;
    this.utterance += 1;
    this.reset();
    for (const e of rest) {
      this.entries.push(e);
      this.samples += e.block.length;
      if (e.quiet) this.quietSamples += e.block.length;
      else { this.quietSamples = 0; this.hadVoice = true; }
    }
    return out;
  }
}
