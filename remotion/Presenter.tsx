// A creator ad cut like the reference Doruk picked (the Muse creator ad, measured in marketing/ugc/_work/refs):
// the presenter fills the frame and talks without pauses, the framing jumps every ~1.4 s (wide, closer, face close-up),
// every spoken word lands on screen as kinetic type with the key words huge in the brand colour, and while she walks
// through the app its real screen floats next to her as a panel. Props: tools/presenter_build.py.
import React from 'react';
import {AbsoluteFill, Audio, Img, OffthreadVideo, Sequence, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig} from 'remotion';
import {EndCard, WordBlock, type Seg, type TalkProps, type Line, type Word} from './Talk';

export type PresenterProps = {
  id: string;
  fps: number;
  durationInFrames: number;
  clips: {src: string; from: number; to: number}[];
  words: Word[];
  lines: Line[];
  segments: Seg[];
  sfx: string;
  brand: TalkProps['brand'];
  end: {from: number};
  face: string;
};

const SHOT = 1.4;                       // seconds per framing, as in the reference
const ZOOMS = [1.0, 1.22, 1.0, 1.42, 1.12, 1.3];

// the app screen as a floating panel at the right; the presenter stays full frame behind it
const Panel: React.FC<{seg: Seg; accent: string}> = ({seg, accent}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const dur = (seg.to - seg.from) * fps;
  const s = spring({frame, fps, config: {damping: 16, stiffness: 190}});
  const leave = interpolate(frame, [dur - 5, dur], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  const h = 900;
  const w = Math.round(h / (seg.aspect ?? 2.17));
  return (
    <div
      style={{
        position: 'absolute', top: 300, right: 46, width: w, height: h,
        transform: `translateX(${(1 - s) * 560 + leave * 560}px) rotate(${3 + Math.sin(frame / 26) * 0.8}deg)`,
        borderRadius: 40, overflow: 'hidden', border: `5px solid ${accent}`,
        boxShadow: '0 0 0 2px rgba(255,255,255,0.25), 0 30px 80px rgba(0,0,0,0.6)', background: '#000',
      }}
    >
      <OffthreadVideo src={staticFile(seg.src)} muted style={{width: '100%', height: '100%', objectFit: 'cover'}} />
    </div>
  );
};

// the words in groups of up to 4 (a new group after a comma or a full stop), one group on screen at a time
type Phrase = {words: Word[]; line: Line; from: number; until: number};
const phrases = (p: PresenterProps): Phrase[] => {
  const out: Phrase[] = [];
  p.lines.forEach((line, li) => {
    let cur: Word[] = [];
    const flush = () => {
      if (cur.length) out.push({words: cur, line, from: cur[0].t - 0.03, until: 0});
      cur = [];
    };
    for (const w of p.words.filter((x) => x.line === li)) {
      if (cur.length >= 4 || (w.hot && cur.length >= 2)) flush();
      cur.push(w);
      if (/[.,!?:;]$/.test(w.w)) flush();
    }
    flush();
  });
  out.forEach((ph, i) => (ph.until = i + 1 < out.length ? out[i + 1].from : p.end.from));
  return out;
};

export const Presenter: React.FC<PresenterProps> = (p) => {
  const {fps} = useVideoConfig();
  const frame = useCurrentFrame();
  const t = frame / fps;
  const inEnd = t >= p.end.from;
  const panelUp = p.segments.some((s) => s.kind === 'card' && t >= s.from && t < s.to);
  // with a panel up she is framed wide and moved left, so the panel never covers her face
  const zoom = panelUp ? 1.25 : ZOOMS[Math.floor(t / SHOT) % ZOOMS.length];
  const shiftX = panelUp ? -120 : 0;     // (1.25 - 1) * 540 = 135 > 120: no edge shows
  return (
    <AbsoluteFill style={{background: p.brand.bg, overflow: 'hidden'}}>
      <AbsoluteFill style={{transform: `translateX(${shiftX}px) scale(${zoom})`, transformOrigin: '50% 30%'}}>
        {p.clips.map((c, i) => (
          <Sequence key={`v${i}`} from={Math.round(c.from * fps)} durationInFrames={Math.max(1, Math.round((c.to - c.from) * fps))}>
            <OffthreadVideo src={staticFile(c.src)} style={{width: '100%', height: '100%', objectFit: 'cover'}} />
          </Sequence>
        ))}
        {inEnd && p.face ? <Img src={staticFile(p.face)} style={{position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'cover'}} /> : null}
      </AbsoluteFill>
      {/* a soft shade at the bottom keeps the words readable on any background */}
      <AbsoluteFill style={{background: 'linear-gradient(180deg, rgba(0,0,0,0.25) 0%, rgba(0,0,0,0) 25%, rgba(0,0,0,0) 58%, rgba(0,0,0,0.5) 100%)'}} />
      {p.segments.filter((s) => s.kind === 'card').map((s, i) => (
        <Sequence key={`c${i}`} from={Math.round(s.from * fps)} durationInFrames={Math.max(1, Math.round((s.to - s.from) * fps))}>
          <Panel seg={s} accent={p.brand.accent} />
        </Sequence>
      ))}
      {phrases(p).map((ph, i) => (
        <Sequence key={`w${i}`} from={Math.round(ph.from * fps)} durationInFrames={Math.max(1, Math.round((ph.until - ph.from) * fps))}>
          <WordBlock words={ph.words} line={{...ph.line, from: ph.from}} index={i} accent={p.brand.accent} hasCard={!!ph.line.card} untilSec={ph.until}
            top={ph.line.card ? 1330 : 1150} />
        </Sequence>
      ))}
      {inEnd ? (
        <Sequence from={Math.round(p.end.from * fps)}>
          <EndCard brand={p.brand} />
        </Sequence>
      ) : null}
      {p.sfx ? <Audio src={staticFile(p.sfx)} volume={0.6} /> : null}
    </AbsoluteFill>
  );
};
