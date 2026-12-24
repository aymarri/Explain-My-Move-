// The sounds of wooden pieces, made on the spot instead of loaded from a file.

let context;
let noise;

export function playSound(san) {
  try {
    context ??= new AudioContext();
    if (context.state === "suspended") context.resume();
    const now = context.currentTime + 0.01;
    tap(now, san.includes("x") ? 0.5 : 0.32, san.includes("x") ? 210 : 170);
    if (san.includes("x")) tap(now + 0.055, 0.28, 260);
    if (san.startsWith("O-O")) tap(now + 0.12, 0.32, 180);
    if (/[+#]$/.test(san)) ring(now + 0.05);
  } catch {
    // No sound card, or sound is not allowed. The game goes on without it.
  }
}

// Wood on wood: a very short knock with a low tone under it.
function tap(at, volume, pitch) {
  const tone = context.createOscillator();
  tone.type = "triangle";
  tone.frequency.setValueAtTime(pitch, at);
  tone.frequency.exponentialRampToValueAtTime(pitch * 0.55, at + 0.07);
  tone.connect(fade(at, volume, 0.1));
  tone.start(at);
  tone.stop(at + 0.12);

  if (!noise) {
    noise = context.createBuffer(1, context.sampleRate * 0.04, context.sampleRate);
    const data = noise.getChannelData(0);
    for (let i = 0; i < data.length; i += 1) data[i] = Math.random() * 2 - 1;
  }
  const knock = context.createBufferSource();
  knock.buffer = noise;
  const filter = context.createBiquadFilter();
  filter.type = "bandpass";
  filter.frequency.value = 1900;
  knock.connect(filter);
  filter.connect(fade(at, volume * 0.6, 0.035));
  knock.start(at);
}

function ring(at) {
  const tone = context.createOscillator();
  tone.frequency.value = 660;
  tone.connect(fade(at, 0.07, 0.22));
  tone.start(at);
  tone.stop(at + 0.25);
}

function fade(at, volume, length) {
  const gain = context.createGain();
  gain.gain.setValueAtTime(0.0001, at);
  gain.gain.exponentialRampToValueAtTime(volume, at + 0.003);
  gain.gain.exponentialRampToValueAtTime(0.0001, at + length);
  gain.connect(context.destination);
  return gain;
}
