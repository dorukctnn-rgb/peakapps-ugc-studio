// A creator-style presenter video: the presenter talks to the camera (one clip per line, jump cuts between them),
// every spoken word lands on screen, and when a line shows the app the store screenshot slides in at the top while the
// presenter shrinks to the lower part of the frame, like a creator in front of a green screen. Props: tools/presenter_build.py.
import React from 'react';
import {AbsoluteFill, Audio, Img, OffthreadVideo, Sequence, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig} from 'remotion';
import {EndCard, WordBlock, type Line, type Seg, type TalkProps, type Word} from './Talk';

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

const ease = (k: number) => k * k * (3 - 2 * k);

const ScreenCard: React.FC<{seg: Seg; accent: string}> = ({seg, accent}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const dur = (seg.to - seg.from) * fps;
  const s = spring({frame, fps, config: {damping: 15, stiffness: 170}});
  const leave = interpolate(frame, [dur - 7, dur], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  const h = 900;
  const w = Math.round(h / (seg.aspect ?? 2.17));
  return (
    <div
      style={{
        position: 'absolute', left: '50%', top: 110, width: w, height: h,
        transform: `translateX(-50%) translateY(${(1 - s) * -700 + leave * -80}px) rotate(${(1 - s) * -6 + Math.sin(frame / 30) * 1.2}deg) scale(${1 - leave * 0.08})`,
        opacity: 1 - leave, borderRadius: 34, overflow: 'hidden', border: `6px solid ${accent}`, boxShadow: '0 30px 80px rgba(0,0,0,0.55)', background: '#000',
      }}
    >
      <OffthreadVideo src={staticFile(seg.src)} muted style={{width: '100%', height: '100%', objectFit: 'cover'}} />
    </div>
  );
};

export const Presenter: React.FC<PresenterProps> = (p) => {
  const {fps} = useVideoConfig();
  const frame = useCurrentFrame();
  const t = frame / fps;
  const card = p.segments.find((s) => s.kind === 'card' && t >= s.from && t < s.to);
  // 0: presenter fills the frame, 1: presenter small at the bottom while a screenshot is up
  const k = card ? ease(Math.min(1, Math.min((t - card.from) / 0.28, (card.to - t) / 0.28))) : 0;
  const inEnd = t >= p.end.from;
  return (
    <AbsoluteFill style={{background: p.brand.bg, overflow: 'hidden'}}>
      <AbsoluteFill style={{background: `radial-gradient(900px 700px at 50% 30%, ${p.brand.accent}33, transparent 70%)`}} />
      {p.segments.filter((s) => s.kind === 'card').map((s, i) => (
        <Sequence key={`c${i}`} from={Math.round(s.from * fps)} durationInFrames={Math.max(1, Math.round((s.to - s.from) * fps))}>
          <ScreenCard seg={s} accent={p.brand.accent} />
        </Sequence>
      ))}
      <AbsoluteFill
        style={{
          transform: `translateY(${-36 * k}px) scale(${1 - 0.5 * k})`, transformOrigin: '50% 100%',
          borderRadius: 60 * k, overflow: 'hidden', boxShadow: k > 0 ? `0 0 0 ${6 * k}px ${p.brand.accent}, 0 30px 80px rgba(0,0,0,0.5)` : 'none',
        }}
      >
        {p.clips.map((c, i) => (
          <Sequence key={`v${i}`} from={Math.round(c.from * fps)} durationInFrames={Math.max(1, Math.round((c.to - c.from) * fps))}>
            <AbsoluteFill style={{transform: `scale(${i % 2 === 1 ? 1.08 : 1.0})`, transformOrigin: '50% 35%'}}>
              <OffthreadVideo src={staticFile(c.src)} style={{width: '100%', height: '100%', objectFit: 'cover'}} />
            </AbsoluteFill>
          </Sequence>
        ))}
        {inEnd && p.face ? <Img src={staticFile(p.face)} style={{position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'cover'}} /> : null}
      </AbsoluteFill>
      {p.lines.map((l, i) => {
        const ws = p.words.filter((w) => w.line === i);
        const next = p.lines[i + 1];
        const until = next ? next.from : p.end.from;
        const hasCard = !!l.card;
        return (
          <Sequence key={`w${i}`} from={Math.round(l.from * fps)} durationInFrames={Math.max(1, Math.round((until - l.from) * fps))}>
            <WordBlock words={ws} line={l} index={i} accent={p.brand.accent} hasCard={hasCard} untilSec={until} top={hasCard ? 1040 : 1170} />
          </Sequence>
        );
      })}
      {inEnd ? (
        <Sequence from={Math.round(p.end.from * fps)}>
          <EndCard brand={p.brand} />
        </Sequence>
      ) : null}
      {p.sfx ? <Audio src={staticFile(p.sfx)} /> : null}
    </AbsoluteFill>
  );
};
