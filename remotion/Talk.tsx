// A talking-character vertical video: the character speaks the lines, each spoken word lands on screen as it is said
// (big, bold, key words in the brand colour), real product footage fills the frame or floats in as a card, and the last
// seconds carry the logo, the call to action and the address. Everything comes from props.json (tools/build.py).
import React from 'react';
import {AbsoluteFill, Audio, Img, OffthreadVideo, Sequence, interpolate, random, spring, staticFile, useCurrentFrame, useVideoConfig} from 'remotion';
import {loadFont as loadInter} from '@remotion/google-fonts/Inter';
import {loadFont as loadAnton} from '@remotion/google-fonts/Anton';
import {Mascot, type Gesture} from './Mascot';

const {fontFamily: INTER} = loadInter('normal', {weights: ['800', '900'], subsets: ['latin']});
const {fontFamily: ANTON} = loadAnton('normal', {weights: ['400'], subsets: ['latin']});

export type Word = {w: string; t: number; e: number; line: number; hot: boolean};
export type Line = {from: number; to: number; gesture: Gesture; bg?: string | null; card?: string | null; text: string};
export type Seg = {kind: 'bg' | 'card'; name: string; src: string; from: number; to: number; startFrom: number; aspect?: number};

export type TalkProps = {
  id: string;
  fps: number;
  durationInFrames: number;
  audio: string;
  words: Word[];
  lines: Line[];
  mouth: {t: number; s: string}[];
  segments: Seg[];
  brand: {accent: string; bg: string; logo: string; cta: string; url: string; logoKind?: string; name?: string};
  mascot: {kind: string; color: string; accessory?: string};
  end: {from: number; gesture: Gesture};
};

const STROKE = '#050505';

// ---- the words: one block per line, each word pops in at the moment it is spoken ----
export const WordBlock: React.FC<{words: Word[]; line: Line; index: number; accent: string; hasCard: boolean; untilSec: number; top?: number}> = ({words, line, index, accent, hasCard, untilSec, top: topIn}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const t = line.from + frame / fps;                      // this Sequence starts at line.from
  // rows of about 13 characters; key words get a row to themselves when they are long
  const rows: Word[][] = [];
  let row: Word[] = [];
  let len = 0;
  for (const w of words) {
    const l = w.w.length + 1;
    if (row.length && (len + l > 13 || (w.hot && w.w.length > 7))) {
      rows.push(row);
      row = [];
      len = 0;
    }
    row.push(w);
    len += l;
    if (w.hot && w.w.length > 7) {
      rows.push(row);
      row = [];
      len = 0;
    }
  }
  if (row.length) rows.push(row);
  const out = interpolate(t, [untilSec - 0.12, untilSec], [1, 0], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  const tilt = (random(`tilt-${index}`) - 0.5) * 8;
  const side = index % 2 === 0 ? 'flex-start' : 'flex-end';
  const top = topIn ?? (hasCard ? 210 : 330);
  return (
    <div style={{position: 'absolute', left: 60, right: 60, top, opacity: out, transform: `rotate(${tilt}deg) scale(${0.96 + 0.04 * out})`, display: 'flex', flexDirection: 'column', alignItems: side, gap: 2}}>
      {rows.map((r, ri) => (
        <div key={ri} style={{display: 'flex', flexWrap: 'nowrap', alignItems: 'baseline', gap: 22, justifyContent: side}}>
          {r.map((w, wi) => {
            const s = spring({frame: Math.round((t - w.t) * fps), fps, config: {damping: 11, stiffness: 300, mass: 0.45}});
            if (t < w.t) return <span key={wi} style={{visibility: 'hidden', fontFamily: w.hot ? ANTON : INTER, fontSize: w.hot ? 176 : 104}}>{w.w}</span>;
            const rot = (random(`w-${index}-${ri}-${wi}`) - 0.5) * (w.hot ? 14 : 5);
            return (
              <span
                key={wi}
                style={{
                  display: 'inline-block',
                  fontFamily: w.hot ? ANTON : INTER,
                  fontWeight: w.hot ? 400 : 900,
                  fontSize: w.hot ? 176 : 104,
                  lineHeight: 1.02,
                  textTransform: w.hot ? 'uppercase' : 'none',
                  color: w.hot ? accent : '#FFFFFF',
                  WebkitTextStroke: `${w.hot ? 16 : 14}px ${STROKE}`,
                  paintOrder: 'stroke fill',
                  letterSpacing: w.hot ? 1 : -2,
                  textShadow: '0 10px 30px rgba(0,0,0,0.45)',
                  transform: `translateY(${(1 - s) * 40}px) scale(${0.55 + 0.45 * s}) rotate(${rot}deg)`,
                  opacity: Math.min(1, s * 1.6),
                }}
              >
                {w.w}
              </span>
            );
          })}
        </div>
      ))}
    </div>
  );
};

// ---- footage: full-frame background, or a floating card ----
const Background: React.FC<{seg: Seg}> = ({seg}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const dur = (seg.to - seg.from) * fps;
  const a = interpolate(frame, [0, 6, dur - 6, dur], [0, 1, 1, 0], {extrapolateRight: 'clamp'});
  const push = interpolate(frame, [0, dur], [1.04, 1.12]);
  return (
    <AbsoluteFill style={{opacity: a}}>
      <OffthreadVideo src={staticFile(seg.src)} startFrom={Math.round(seg.startFrom * fps)} muted style={{width: '100%', height: '100%', objectFit: 'cover', transform: `scale(${push})`}} />
      <AbsoluteFill style={{background: 'linear-gradient(180deg, rgba(5,5,5,0.55) 0%, rgba(5,5,5,0.15) 40%, rgba(5,5,5,0.65) 100%)'}} />
    </AbsoluteFill>
  );
};

export const Card: React.FC<{seg: Seg; accent: string}> = ({seg, accent}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const dur = (seg.to - seg.from) * fps;
  const s = spring({frame, fps, config: {damping: 15, stiffness: 160}});
  const leave = interpolate(frame, [dur - 7, dur], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  const floatY = Math.sin(frame / 22) * 8;
  const width = Math.round(Math.min(640, 1120 / (seg.aspect ?? 1.86)));   // tall phone screens get narrower, never past y 1270
  return (
    <div
      style={{
        position: 'absolute', left: '50%', top: 150, width,
        transform: `translateX(-50%) translateY(${(1 - s) * 900 + leave * -60 + floatY}px) perspective(1400px) rotateY(${(1 - s) * -18 + Math.sin(frame / 40) * 3}deg) rotate(${-3 + (1 - s) * 8}deg) scale(${1 - leave * 0.1})`,
        opacity: 1 - leave,
        borderRadius: 40, overflow: 'hidden', border: `6px solid ${accent}`,
        boxShadow: '0 40px 90px rgba(0,0,0,0.55)', background: '#000',
      }}
    >
      <OffthreadVideo src={staticFile(seg.src)} startFrom={Math.round(seg.startFrom * fps)} muted style={{width: '100%', display: 'block'}} />
    </div>
  );
};

// ---- the last seconds ----
export const EndCard: React.FC<{brand: TalkProps['brand']}> = ({brand}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const veil = interpolate(frame, [0, 8], [0, 0.82], {extrapolateRight: 'clamp'});
  const a = spring({frame: frame - 2, fps, config: {damping: 16, stiffness: 180}});
  const b = spring({frame: frame - 8, fps, config: {damping: 12, stiffness: 220}});
  const c = spring({frame: frame - 13, fps, config: {damping: 16, stiffness: 180}});
  return (
    <AbsoluteFill>
      <AbsoluteFill style={{background: brand.bg, opacity: veil}} />
      {brand.logoKind === 'icon' ? (
        <div style={{position: 'absolute', top: 250, left: 0, right: 0, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 26, opacity: a, transform: `translateY(${(1 - a) * 24}px)`}}>
          <Img src={staticFile(brand.logo)} style={{width: 240, height: 240, borderRadius: 54, boxShadow: '0 24px 60px rgba(0,0,0,0.5)'}} />
          <div style={{fontFamily: INTER, fontWeight: 900, fontSize: 96, color: '#FFFFFF', letterSpacing: -2}}>{brand.name}</div>
        </div>
      ) : (
        <div style={{position: 'absolute', top: 360, left: 0, right: 0, display: 'flex', justifyContent: 'center', opacity: a, transform: `translateY(${(1 - a) * 24}px)`}}>
          <Img src={staticFile(brand.logo)} style={{width: 780, height: 'auto'}} />
        </div>
      )}
      <div style={{position: 'absolute', top: brand.logoKind === 'icon' ? 720 : 620, left: 0, right: 0, display: 'flex', justifyContent: 'center'}}>
        <div style={{opacity: b, transform: `scale(${0.88 + 0.12 * b})`, background: brand.accent, color: brand.bg, borderRadius: 18, padding: '28px 66px', fontFamily: INTER, fontWeight: 900, fontSize: 70, letterSpacing: 1.5, display: 'flex', alignItems: 'center', gap: 22}}>
          <svg width="44" height="48" viewBox="0 0 40 44" aria-hidden="true"><path d="M4 3 L37 22 L4 41 Z" fill={brand.bg} /></svg>
          {brand.cta}
        </div>
      </div>
      <div style={{position: 'absolute', top: brand.logoKind === 'icon' ? 930 : 830, left: 60, right: 60, textAlign: 'center', opacity: c, transform: `translateY(${(1 - c) * 16}px)`, fontFamily: INTER, fontWeight: 900, fontSize: brand.url.length > 18 ? 58 : 84, lineHeight: 1.15, color: '#FFFFFF'}}>
        {brand.url}
      </div>
    </AbsoluteFill>
  );
};

export const Talk: React.FC<TalkProps> = (p) => {
  const {fps} = useVideoConfig();
  const frame = useCurrentFrame();
  const t = frame / fps;
  const spans = [...p.lines.map((l) => ({from: l.from, gesture: l.gesture})), {from: p.end.from, gesture: p.end.gesture}];
  const inEnd = t >= p.end.from;
  const cardNow = p.segments.some((s) => s.kind === 'card' && t >= s.from && t < s.to);
  // the character stands in the lower part of the frame; smaller and lower while a card is up, and on the end card
  const scale = inEnd ? 0.62 : cardNow ? 0.8 : 1.05;
  const k = spring({frame: Math.round((t - (inEnd ? p.end.from : 0)) * fps), fps, config: {damping: 18, stiffness: 120}});
  const sc = inEnd ? 0.95 + (scale - 0.95) * k : scale;
  return (
    <AbsoluteFill style={{background: p.brand.bg, overflow: 'hidden'}}>
      <AbsoluteFill style={{background: `radial-gradient(1100px 900px at 50% 78%, ${p.brand.accent}22, transparent 70%)`}} />
      {p.segments.filter((s) => s.kind === 'bg').map((s, i) => (
        <Sequence key={`bg${i}`} from={Math.round(s.from * fps)} durationInFrames={Math.max(1, Math.round((s.to - s.from) * fps))}>
          <Background seg={s} />
        </Sequence>
      ))}
      {p.segments.filter((s) => s.kind === 'card').map((s, i) => (
        <Sequence key={`card${i}`} from={Math.round(s.from * fps)} durationInFrames={Math.max(1, Math.round((s.to - s.from) * fps))}>
          <Card seg={s} accent={p.brand.accent} />
        </Sequence>
      ))}
      {inEnd ? (
        <Sequence from={Math.round(p.end.from * fps)}>
          <EndCard brand={p.brand} />
        </Sequence>
      ) : null}
      <div style={{position: 'absolute', left: '50%', bottom: inEnd ? 40 : 30, width: 600, height: 760, transform: `translateX(-50%) scale(${sc})`, transformOrigin: '50% 100%'}}>
        <Mascot kind={p.mascot.kind} accessory={p.mascot.accessory} color={p.mascot.color} spans={spans} mouth={p.mouth} look={cardNow ? -0.6 : 0} />
      </div>
      {p.lines.map((l, i) => {
        const ws = p.words.filter((w) => w.line === i);
        const next = p.lines[i + 1];
        const until = next ? next.from : p.end.from;
        const hasCard = p.segments.some((s) => s.kind === 'card' && l.from >= s.from - 0.01 && l.from < s.to);
        return (
          <Sequence key={`l${i}`} from={Math.round(l.from * fps)} durationInFrames={Math.max(1, Math.round((until - l.from) * fps))}>
            <WordBlock words={ws} line={l} index={i} accent={p.brand.accent} hasCard={hasCard} untilSec={until} />
          </Sequence>
        );
      })}
      {p.audio ? <Audio src={staticFile(p.audio)} /> : null}
    </AbsoluteFill>
  );
};
