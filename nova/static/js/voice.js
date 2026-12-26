// Listening and speaking. The bar does both when it runs, because a browser page stops hearing when it is not in front.
// Without the bar the page uses the browser's own voice features.
import { api, attempt, state, toast } from './core.js';

const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
const PROBLEMS = {
  'not-allowed': 'The microphone is blocked. Click the icon beside the address and allow the microphone.',
  'service-not-allowed': 'This browser does not allow speech. Please use Chrome or Edge.',
  'audio-capture': 'No microphone was found.',
  network: 'Speech needs the internet. Please check the connection.',
};

const sound = text => text.toLowerCase().replaceAll('w', 'v').replaceAll('y', '').replace(/[aeiou]+/g, 'a').replace(/[^a-z]/g, '');

/** Whether one of the first words sounds like the assistant's name. */
function soundsLike(words, name) {
  const parts = words.split(/\s+/), wanted = sound(name);
  return wanted.length > 2 && [1, 2, 3].some(count => parts.length > count && sound(parts.slice(0, count).join('')).endsWith(wanted));
}

export const voice = new class extends EventTarget {
  state = 'idle';
  levels = null; // loudness by pitch, while listening
  #recognition = null;
  #sound = null;
  #wake = false;
  #blocked = false;

  set(next) {
    if (this.state === next) return;
    this.state = next;
    this.dispatchEvent(new Event('state'));
  }

  get able() { return Boolean(Recognition); }

  /** The bar listens and speaks for the page. */
  get shared() { return Boolean(state.settings.ears); }

  /** What the bar is doing, from the live connection. */
  follow({ on, state: now }) {
    state.settings.listening = on;
    this.set(now === 'ready' ? 'listening' : now);
    this.dispatchEvent(new Event('state'));
  }

  /** Switch the assistant on or off. The page hears about the change through the live connection. */
  enable(on) {
    attempt(() => api('settings', 'PUT', { enabled: on }));
  }

  /** One click starts a conversation, the next one pauses it. */
  toggle() {
    if (!state.settings.enabled) this.enable(true);
    else if (this.shared) attempt(() => api('voice', 'POST', {}));
    else if (this.state === 'listening') this.stop();
    else if (this.state === 'speaking') this.hush();
    else this.listen();
  }

  /** Listen for one sentence. In wake mode only a sentence that starts with the assistant's name counts. */
  listen(wake = false) {
    if (this.shared) return attempt(() => api('voice', 'POST', { on: true }));
    if (!Recognition) return toast('This browser cannot listen. Please open the page in Chrome or Edge.');
    if (this.#recognition) {
      if (!this.#wake || wake) return;
      this.#recognition.abort();
      this.#recognition = null;
    }
    if (!wake) this.hush();
    const recognition = this.#recognition = new Recognition();
    this.#wake = wake;
    recognition.lang = state.settings.language || 'en-IN';
    recognition.interimResults = true;
    let words = '', problem = '';
    recognition.onresult = event => {
      words = [...event.results].map(result => result[0].transcript).join(' ').trim();
      if (!wake) this.dispatchEvent(new CustomEvent('hearing', { detail: words }));
    };
    recognition.onerror = event => { problem = event.error; };
    recognition.onend = () => {
      if (this.#recognition !== recognition) return;
      this.#recognition = null;
      this.#stopSound();
      if (this.state === 'listening') this.set('idle');
      if (PROBLEMS[problem]) {
        this.#blocked = problem.includes('allowed');
        if (!wake) toast(PROBLEMS[problem]);
      } else {
        this.#blocked = false;
        if (words) this.#heard(words, wake);
        else if (!wake) this.dispatchEvent(new CustomEvent('nothing'));
      }
      setTimeout(() => this.waitForName(), problem === 'network' ? 8000 : 400);
    };
    try {
      recognition.start();
    } catch {
      this.#recognition = null;
      return;
    }
    if (!wake) {
      this.set('listening');
      this.#startSound(recognition);
    }
  }

  #heard(words, wake) {
    if (!wake) return this.dispatchEvent(new CustomEvent('command', { detail: words }));
    const name = state.settings.assistant_name || 'Nova';
    const called = words.match(new RegExp(`^\\s*(?:(?:hey|hi|hello|ok|okay)[\\s,]+)?${name}\\b[\\s,.!?]*(.*)`, 'i'));
    // Speech recognition often writes "Hey Nova" as "Innova" or "pehnawa". The server removes such a name from the command.
    if (!called) {
      if (soundsLike(words, name)) this.dispatchEvent(new CustomEvent('command', { detail: words }));
      return;
    }
    if (called[1]) this.dispatchEvent(new CustomEvent('command', { detail: called[1] }));
    else this.listen();
  }

  /** While hands-free is on, keep waiting for the assistant's name. */
  waitForName() {
    if (!this.shared && state.settings.enabled && state.settings.hands_free && Recognition && !this.#blocked && this.state === 'idle' && !this.#recognition && document.visibilityState === 'visible') this.listen(true);
  }

  stop() {
    this.#recognition?.stop();
  }

  /** Give the microphone up at once, for example when the bar takes over. */
  release() {
    if (this.shared) return;
    const recognition = this.#recognition;
    this.#recognition = null;
    recognition?.abort();
    this.#stopSound();
    if (this.state === 'listening') this.set('idle');
  }

  async #startSound(recognition) {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (this.#recognition !== recognition) return stream.getTracks().forEach(track => track.stop());
      const context = new AudioContext(), reader = context.createAnalyser();
      reader.fftSize = 128;
      reader.smoothingTimeConstant = .7;
      context.createMediaStreamSource(stream).connect(reader);
      const levels = new Uint8Array(reader.frequencyBinCount);
      const read = () => {
        if (!this.#sound) return;
        reader.getByteFrequencyData(levels);
        requestAnimationFrame(read);
      };
      this.#sound = { stream, context };
      this.levels = levels;
      read();
    } catch { /* The ring then moves by itself. */ }
  }

  #stopSound() {
    this.#sound?.stream.getTracks().forEach(track => track.stop());
    this.#sound?.context.close();
    this.#sound = this.levels = null;
  }

  say(text, then) {
    if (this.shared) return; // the bar speaks
    speechSynthesis.cancel();
    if (!text || !state.settings.speak) {
      this.set('idle');
      then?.();
      this.waitForName();
      return;
    }
    const speech = new SpeechSynthesisUtterance(text);
    // Pick the voice by the letters of the answer, because it may be Telugu or Hindi.
    speech.lang = /[\u0C00-\u0C7F]/.test(text) ? 'te-IN' : /[\u0900-\u097F]/.test(text) ? 'hi-IN' : 'en-IN';
    const voices = speechSynthesis.getVoices();
    const near = voices.filter(one => one.lang.replace('_', '-').startsWith(speech.lang.slice(0, 2)));
    speech.voice = near.find(one => /neerja|heera/i.test(one.name)) || near.find(one => /female|zira|hazel|aria|sonia/i.test(one.name)) || near.find(one => one.lang === speech.lang) || near[0] || null;
    speech.rate = state.settings.voice_rate || 1;
    let finished = false;
    const done = () => {
      if (finished) return;
      finished = true;
      if (this.state === 'speaking') this.set('idle');
      then?.();
      this.waitForName();
    };
    speech.onend = speech.onerror = done;
    this.release();
    this.set('speaking');
    speechSynthesis.speak(speech);
    setTimeout(() => speechSynthesis.speaking || speechSynthesis.pending || done(), 1500); // no voice installed
  }

  hush() {
    if (this.shared) return void (this.state === 'speaking' && attempt(() => api('voice', 'POST', { quiet: true })));
    speechSynthesis.cancel();
    if (this.state === 'speaking') this.set('idle');
  }
};
