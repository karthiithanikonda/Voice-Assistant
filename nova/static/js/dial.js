// The ring that shows what the assistant is doing. Its marks follow the student's voice.
import { voice } from './voice.js';

const COLOURS = { idle: '--idle', listening: '--listen', thinking: '--think', speaking: '--speak' };
const still = matchMedia('(prefers-reduced-motion: reduce)');

export function dial(canvas) {
  const paint = canvas.getContext('2d');
  const size = canvas.width, middle = size / 2, marks = size > 300 ? 72 : 30;
  const levels = new Float32Array(marks);
  let frame, drawn = '';

  function target(index, now) {
    const angle = index / marks * Math.PI * 2;
    if (voice.state === 'listening') {
      if (voice.levels) {
        const half = Math.abs(((index + marks / 2) % marks) - marks / 2) / (marks / 2); // the same on both sides
        return .08 + voice.levels[Math.floor(2 + half * 46)] / 255 * 1.05;
      }
      return .2 + .25 * Math.abs(Math.sin(now / 300 + index));
    }
    if (voice.state === 'thinking') return .1 + .75 * Math.max(0, Math.cos(angle - now / 260)) ** 4;
    if (voice.state === 'speaking') return .18 + .5 * Math.abs(Math.sin(now / 210 + Math.sin(index * 1.7) * 3)) * (.6 + .4 * Math.sin(now / 90));
    return .13 + .05 * Math.sin(now / 1100 + angle * 3);
  }

  function draw(now) {
    frame = requestAnimationFrame(draw);
    if (still.matches) {
      if (drawn === voice.state + document.documentElement.dataset.theme) return;
      drawn = voice.state + document.documentElement.dataset.theme;
      now = 0;
    }
    const colour = getComputedStyle(document.documentElement).getPropertyValue(COLOURS[voice.state]).trim();
    paint.clearRect(0, 0, size, size);
    paint.strokeStyle = paint.fillStyle = colour;
    paint.lineCap = 'round';
    paint.lineWidth = size / (marks > 40 ? 110 : 42);
    const inner = size * .27;
    for (let index = 0; index < marks; index++) {
      levels[index] = still.matches ? target(index, 0) : levels[index] + (target(index, now) - levels[index]) * .28;
      const angle = index / marks * Math.PI * 2 - Math.PI / 2, outer = inner + size * .02 + levels[index] * size * .19;
      paint.globalAlpha = .45 + Math.min(.55, levels[index]);
      paint.beginPath();
      paint.moveTo(middle + Math.cos(angle) * inner, middle + Math.sin(angle) * inner);
      paint.lineTo(middle + Math.cos(angle) * outer, middle + Math.sin(angle) * outer);
      paint.stroke();
    }
    paint.globalAlpha = 1;
    paint.beginPath();
    paint.arc(middle, middle, size * .19, 0, Math.PI * 2);
    paint.fill();
    microphone(paint, middle, size * .085, getComputedStyle(document.documentElement).getPropertyValue('--bg').trim(), voice.state === 'listening');
  }

  frame = requestAnimationFrame(draw);
  return () => cancelAnimationFrame(frame);
}

function microphone(paint, middle, unit, colour, stop) {
  paint.strokeStyle = paint.fillStyle = colour;
  paint.lineWidth = unit * .2;
  paint.beginPath();
  if (stop) {
    paint.roundRect(middle - unit * .55, middle - unit * .55, unit * 1.1, unit * 1.1, unit * .2);
    paint.fill();
    return;
  }
  paint.roundRect(middle - unit * .33, middle - unit, unit * .66, unit * 1.15, unit * .33);
  paint.fill();
  paint.beginPath();
  paint.arc(middle, middle - unit * .12, unit * .62, 0, Math.PI);
  paint.moveTo(middle, middle + unit * .5);
  paint.lineTo(middle, middle + unit * .9);
  paint.stroke();
}
