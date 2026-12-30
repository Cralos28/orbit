import { request } from "./api.js";

const RATE = 16_000; // What the server expects.
const REFUSED = "O browser não me deixa usar o microfone. Autoriza-o ao lado do endereço da página.";
const NO_MICROPHONE = "Não encontro nenhum microfone.";
const LOST = "Perdi o microfone.";

// The microphone and the voice of Orbit. What is heard goes only to the server on this computer.
//
// `onHeard` gets what the server understood, `onSpeaking` whether Orbit is speaking, and `onEnd` the
// problem that turned the voice off.
export default class Voice {
  constructor({ isBusy, onHeard, onSpeaking, onEnd }) {
    this.isBusy = isBusy;
    this.onHeard = onHeard;
    this.onSpeaking = onSpeaking;
    this.onEnd = onEnd;
    this.on = false;
    this.speaking = false;
    this.queue = 0; // Sentences still to be spoken.
    this.round = 0; // Changes when Orbit is silenced, so that older sentences are dropped.
    this.last = Promise.resolve(); // Ends when the last sentence was spoken.
    this.sending = Promise.resolve();
  }

  async start() {
    this.on = true;
    this.player = new AudioContext();
    try {
      this.microphone = await navigator.mediaDevices.getUserMedia({
        audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      });
      if (!this.on) return this.close(); // Turned off before the browser gave the microphone.
      const { id, error } = await request("/api/voice/start", {});
      if (error) return this.end(error);
      if (!this.on) return this.close(); // Turned off while it was starting.
      this.id = id;
      this.listener = new AudioContext({ sampleRate: RATE });
      await this.listener.audioWorklet.addModule("/microphone.js");
      const blocks = new AudioWorkletNode(this.listener, "microphone", { numberOfOutputs: 0 });
      blocks.port.onmessage = ({ data }) => this.send(data, this.isBusy() || this.speaking);
      this.listener.createMediaStreamSource(this.microphone).connect(blocks);
      this.microphone.getAudioTracks()[0].onended = () => this.end(LOST);
      if (!this.on) this.close();
    } catch (error) {
      this.end(error.name === "NotFoundError" ? NO_MICROPHONE : REFUSED);
    }
  }

  end(problem = null) {
    if (!this.on) return;
    this.on = false;
    this.silence();
    this.close();
    this.onEnd(problem);
  }

  close() {
    this.microphone?.getTracks().forEach((track) => track.stop());
    for (const context of [this.listener, this.player]) {
      if (context && context.state !== "closed") context.close();
    }
  }

  // One block at a time, in order.
  send(samples, busy) {
    const audio = btoa(String.fromCharCode(...new Uint8Array(samples.buffer)));
    this.sending = this.sending.then(async () => {
      if (!this.on) return;
      const heard = await request("/api/voice/hear", { id: this.id, audio, busy });
      if (!this.on) return;
      if (heard.error) this.end(heard.error);
      else this.onHeard(heard);
    });
  }

  // Speak after what is already waiting. The sound is prepared while the previous one plays.
  say(text) {
    if (!this.on) return;
    const { round } = this;
    const sound = this.prepare(text);
    this.queue++;
    this.setSpeaking(true);
    this.last = this.last.then(async () => {
      const ready = await sound;
      if (round !== this.round) return;
      if (ready) await this.play(ready);
      if (round === this.round && --this.queue === 0) this.setSpeaking(false);
    });
  }

  async prepare(text) {
    try {
      const response = await fetch("/api/voice/say", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text }),
      });
      return response.ok ? await this.player.decodeAudioData(await response.arrayBuffer()) : null;
    } catch {
      return null; // The answer is also written on the page.
    }
  }

  play(buffer) {
    return new Promise((finished) => {
      this.source = this.player.createBufferSource();
      this.source.buffer = buffer;
      this.source.connect(this.player.destination);
      this.source.onended = finished;
      this.source.start();
    });
  }

  silence() {
    this.round++;
    this.queue = 0;
    this.source?.stop();
    this.source = null;
    this.setSpeaking(false);
  }

  // Two short notes, going up when Orbit heard its name and down when the conversation ends. The microphone
  // could take a word for an answer.
  chime(notes = [660, 880]) {
    const { currentTime, destination } = this.player;
    notes.forEach((frequency, index) => {
      const note = this.player.createOscillator();
      const volume = this.player.createGain();
      const start = currentTime + index * 0.11;
      note.frequency.value = frequency;
      volume.gain.setValueAtTime(0.12, start);
      volume.gain.exponentialRampToValueAtTime(0.001, start + 0.18);
      note.connect(volume).connect(destination);
      note.start(start);
      note.stop(start + 0.18);
    });
  }

  setSpeaking(speaking) {
    if (speaking === this.speaking) return;
    this.speaking = speaking;
    this.onSpeaking(speaking);
  }
}
