// A creator ad cut like the references Doruk picked (Muse and Nex/Sonic creator ads, measured in marketing/ugc/_work/refs):
// the presenter fills the frame and talks without pauses, the framing jumps every ~1.4 s (wide, closer, face close-up),
// every spoken word lands on screen as kinetic type with the key words huge in the brand colour, and while she walks
// through the app the frame splits: her face on top, the real app screen below. Props: tools/presenter_build.py.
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

// While she walks through the app the frame splits, as in the reference creator ads (Nex/Sonic split screen, Muse
// cut-aways): her face stays whole in the top part, the real app screen sits in the bottom part on a blurred copy of
// itself, and the words run at the seam between them. Nothing ever covers her face (Doruk, 8 Dec).
const SPLIT = 1000;                     // height of her part of the frame
const LIFT = 300;                       // the clip moved up so her face (hair ~380 to chin ~1200 in the clip) fits the top part
const PHONE_TOP = 1165;
const PHONE_H = 730;
const WORD_BAND = 95;                  // a wide clip starts below the words at the seam

const Screen: React.FC<{seg: Seg; accent: string}> = ({seg, accent}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const dur = (seg.to - seg.from) * fps;
  const s = spring({frame, fps, config: {damping: 15, stiffness: 170}});
  const a = interpolate(frame, [0, 5, dur - 5, dur], [0, 1, 1, 0], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  const w = Math.round(PHONE_H / (seg.aspect ?? 2.17));
  const from = Math.round((seg.startFrom ?? 0) * fps);
  // a wide clip (a person playing next to the real game) fills the bottom part; a phone screen stands in a phone frame
  const wide = (seg.aspect ?? 2.17) < 1.3;
  return (
    <AbsoluteFill style={{opacity: a}}>
      <div style={{position: 'absolute', left: 0, right: 0, top: SPLIT, bottom: 0, overflow: 'hidden', background: '#0b0b0b'}}>
        {wide ? null : (
          <OffthreadVideo src={staticFile(seg.src)} startFrom={from} muted style={{position: 'absolute', inset: -60, width: 'calc(100% + 120px)', height: 'calc(100% + 120px)', objectFit: 'cover', filter: 'blur(38px) brightness(0.45) saturate(1.2)'}} />
        )}
      </div>
      {wide ? (
        <div style={{position: 'absolute', left: 0, right: 0, top: SPLIT + WORD_BAND, bottom: 0, overflow: 'hidden', transform: `translateY(${(1 - s) * 300}px)`}}>
          <OffthreadVideo src={staticFile(seg.src)} startFrom={from} muted style={{width: '100%', height: '100%', objectFit: 'cover', objectPosition: '50% 25%'}} />
        </div>
      ) : (
        <div
          style={{
            position: 'absolute', top: PHONE_TOP, left: (1080 - w) / 2, width: w, height: PHONE_H,
            transform: `translateY(${(1 - s) * 420}px) scale(${0.9 + 0.1 * s})`,
            borderRadius: 38, overflow: 'hidden', border: '6px solid #111',
            boxShadow: `0 0 0 3px ${accent}, 0 30px 70px rgba(0,0,0,0.7)`, background: '#000',
          }}
        >
          <OffthreadVideo src={staticFile(seg.src)} startFrom={from} muted style={{width: '100%', height: '100%', objectFit: 'cover'}} />
        </div>
      )}
      <div style={{position: 'absolute', left: 0, right: 0, top: SPLIT - 3, height: 6, background: accent}} />
    </AbsoluteFill>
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
  const split = p.segments.some((s) => s.kind === 'card' && t >= s.from && t < s.to);
  const shot = Math.floor(t / SHOT);
  // full frame: the framing jumps every 1.4 s; split: her face in the top part, closer and wider in turn
  const zoom = split ? (shot % 2 ? 1.12 : 1.0) : ZOOMS[shot % ZOOMS.length];
  return (
    <AbsoluteFill style={{background: p.brand.bg, overflow: 'hidden'}}>
      <div style={{position: 'absolute', left: 0, right: 0, top: 0, height: split ? SPLIT : 1920, overflow: 'hidden'}}>
        <AbsoluteFill style={{height: 1920, transform: `translateY(${split ? -LIFT : 0}px) scale(${zoom})`, transformOrigin: split ? '50% 42%' : '50% 30%'}}>
          {p.clips.map((c, i) => (
            <Sequence key={`v${i}`} from={Math.round(c.from * fps)} durationInFrames={Math.max(1, Math.round((c.to - c.from) * fps))}>
              <OffthreadVideo src={staticFile(c.src)} style={{width: '100%', height: '100%', objectFit: 'cover'}} />
            </Sequence>
          ))}
          {inEnd && p.face ? <Img src={staticFile(p.face)} style={{position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'cover'}} /> : null}
        </AbsoluteFill>
      </div>
      {/* a soft shade at the bottom keeps the words readable on any background */}
      {split ? null : <AbsoluteFill style={{background: 'linear-gradient(180deg, rgba(0,0,0,0.25) 0%, rgba(0,0,0,0) 25%, rgba(0,0,0,0) 58%, rgba(0,0,0,0.5) 100%)'}} />}
      {p.segments.filter((s) => s.kind === 'card').map((s, i) => (
        <Sequence key={`c${i}`} from={Math.round(s.from * fps)} durationInFrames={Math.max(1, Math.round((s.to - s.from) * fps))}>
          <Screen seg={s} accent={p.brand.accent} />
        </Sequence>
      ))}
      {phrases(p).map((ph, i) => {
        const card = p.segments.some((s) => s.kind === 'card' && ph.from + 0.05 >= s.from && ph.from + 0.05 < s.to);
        const block = <WordBlock words={ph.words} line={{...ph.line, from: ph.from}} index={i} accent={p.brand.accent} hasCard={card} untilSec={ph.until} top={card ? 0 : 1150} />;
        return (
          <Sequence key={`w${i}`} from={Math.round(ph.from * fps)} durationInFrames={Math.max(1, Math.round((ph.until - ph.from) * fps))}>
            {card ? (
              // at the seam, smaller, centred over the line between her and the screen
              <div style={{position: 'absolute', left: 0, width: 1080, top: SPLIT - 85, height: 260, transform: 'scale(0.62)', transformOrigin: '50% 0%'}}>{block}</div>
            ) : block}
          </Sequence>
        );
      })}
      {inEnd ? (
        <Sequence from={Math.round(p.end.from * fps)}>
          <EndCard brand={p.brand} />
        </Sequence>
      ) : null}
      {p.sfx ? <Audio src={staticFile(p.sfx)} volume={0.6} /> : null}
    </AbsoluteFill>
  );
};
