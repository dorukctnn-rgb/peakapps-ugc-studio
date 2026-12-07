// The talking character: a pose skeleton (the figure a body-tracking game draws of its player) with a round head, eyes that
// blink and a mouth driven by Rhubarb mouth shapes. Gestures blend into each other; the head bobs a little while it talks.
import React from 'react';
import {interpolate, useCurrentFrame, useVideoConfig} from 'remotion';

type P = [number, number];
type Pose = Record<'head' | 'neck' | 'shL' | 'shR' | 'elL' | 'elR' | 'haL' | 'haR' | 'hip' | 'hpL' | 'hpR' | 'knL' | 'knR' | 'ftL' | 'ftR', P>;
export type Gesture = 'idle' | 'wave' | 'squat' | 'point' | 'shrug' | 'cheer';

const STAND: Pose = {
  head: [300, 150], neck: [300, 252], shL: [222, 288], shR: [378, 288], elL: [192, 402], elR: [408, 402],
  haL: [188, 508], haR: [412, 508], hip: [300, 500], hpL: [256, 506], hpR: [344, 506], knL: [246, 618], knR: [354, 618],
  ftL: [236, 732], ftR: [364, 732],
};

const move = (p: Pose, dy: number, keepFeet = true): Pose => {
  const o = {} as Pose;
  (Object.keys(p) as (keyof Pose)[]).forEach((k) => {
    o[k] = keepFeet && (k === 'ftL' || k === 'ftR') ? p[k] : [p[k][0], p[k][1] + dy];
  });
  return o;
};

/** Joint positions of a gesture at t seconds after it started. */
function poseOf(g: Gesture, t: number): Pose {
  const breathe = Math.sin(t * 2.2) * 3;
  const sway = Math.sin(t * 1.7) * 6;
  const base = move(STAND, breathe, true);
  const p: Pose = {...base, elL: [base.elL[0] - sway * 0.3, base.elL[1]], haL: [base.haL[0] - sway, base.haL[1]], haR: [base.haR[0] + sway, base.haR[1]]};
  if (g === 'wave') {
    const w = Math.sin(t * 11) * 34;
    return {...p, elR: [452, 210], haR: [478 + w, 96]};
  }
  if (g === 'point') {
    return {...p, elR: [440, 205], haR: [488, 92], head: [p.head[0] + 6, p.head[1] - 2]};
  }
  if (g === 'shrug') {
    const up = -16 + Math.sin(t * 3) * 4;
    return {...p, shL: [222, 288 + up], shR: [378, 288 + up], head: [300, 150 + up * 0.4], elL: [176, 372], elR: [424, 372], haL: [112, 300], haR: [488, 300]};
  }
  if (g === 'cheer') {
    const hop = -Math.abs(Math.sin(t * 6)) * 26;
    const q = move(STAND, hop, false);
    return {...q, elL: [168, 196 + hop], elR: [432, 196 + hop], haL: [126, 84 + hop + Math.sin(t * 12) * 8], haR: [474, 84 + hop - Math.sin(t * 12) * 8]};
  }
  if (g === 'squat') {
    const d = (1 - Math.cos(t * Math.PI * 1.6)) / 2;          // down and up, about 1.25 s a squat
    const dy = 118 * d;
    const q = move(STAND, dy, true);
    return {
      ...q,
      knL: [246 - 46 * d, 618 + dy * 0.18], knR: [354 + 46 * d, 618 + dy * 0.18],
      elL: [236, 352 + dy], elR: [364, 352 + dy], haL: [286, 330 + dy], haR: [314, 330 + dy],
    };
  }
  return p;
}

const mixPose = (a: Pose, b: Pose, k: number): Pose => {
  const o = {} as Pose;
  (Object.keys(a) as (keyof Pose)[]).forEach((n) => {
    o[n] = [a[n][0] + (b[n][0] - a[n][0]) * k, a[n][1] + (b[n][1] - a[n][1]) * k];
  });
  return o;
};

const MOUTH_FILL = '#3A0B14';
const TONGUE = '#FF5A7A';

const Mouth: React.FC<{shape: string; x: number; y: number}> = ({shape, x, y}) => {
  const lip = {stroke: '#FFFFFF', strokeWidth: 7, strokeLinecap: 'round' as const, fill: 'none'};
  switch (shape) {
    case 'A':
      return <path d={`M${x - 24} ${y} L${x + 24} ${y}`} {...lip} />;
    case 'B':
      return (
        <g>
          <ellipse cx={x} cy={y} rx={26} ry={10} fill={MOUTH_FILL} />
          <rect x={x - 20} y={y - 9} width={40} height={7} rx={3} fill="#FFFFFF" />
        </g>
      );
    case 'C':
      return <ellipse cx={x} cy={y + 2} rx={27} ry={16} fill={MOUTH_FILL} />;
    case 'D':
      return (
        <g>
          <ellipse cx={x} cy={y + 6} rx={31} ry={26} fill={MOUTH_FILL} />
          <ellipse cx={x} cy={y + 20} rx={18} ry={9} fill={TONGUE} />
        </g>
      );
    case 'E':
      return <ellipse cx={x} cy={y + 3} rx={19} ry={19} fill={MOUTH_FILL} />;
    case 'F':
      return <ellipse cx={x} cy={y + 2} rx={11} ry={12} fill={MOUTH_FILL} />;
    case 'G':
      return (
        <g>
          <ellipse cx={x} cy={y + 2} rx={24} ry={10} fill={MOUTH_FILL} />
          <rect x={x - 18} y={y - 7} width={36} height={8} rx={3} fill="#FFFFFF" />
        </g>
      );
    case 'H':
      return (
        <g>
          <ellipse cx={x} cy={y + 4} rx={26} ry={20} fill={MOUTH_FILL} />
          <ellipse cx={x} cy={y - 4} rx={13} ry={7} fill={TONGUE} />
        </g>
      );
    default:
      return <path d={`M${x - 26} ${y - 4} Q${x} ${y + 14} ${x + 26} ${y - 4}`} {...lip} />;
  }
};

export type GestureSpan = {from: number; gesture: Gesture};

const shade = (hex: string, k: number): string => {
  const n = parseInt(hex.slice(1), 16);
  const f = (c: number) => Math.max(0, Math.min(255, Math.round(k < 0 ? c * (1 + k) : c + (255 - c) * k)));
  return '#' + [f((n >> 16) & 255), f((n >> 8) & 255), f(n & 255)].map((v) => v.toString(16).padStart(2, '0')).join('');
};

// Hats and props on the head of the app mascots (drawn in head coordinates: centre hx, hy, radius 94).
const Accessory: React.FC<{kind?: string; hx: number; hy: number; color: string}> = ({kind, hx, hy, color}) => {
  const dark = shade(color, -0.45);
  const ink = '#101012';
  switch (kind) {
    case 'cap':
      return (
        <g>
          <path d={`M${hx - 92} ${hy - 30} Q${hx} ${hy - 150} ${hx + 92} ${hy - 30} Z`} fill={dark} stroke={ink} strokeWidth={8} />
          <path d={`M${hx + 40} ${hy - 40} Q${hx + 130} ${hy - 50} ${hx + 150} ${hy - 22} L${hx + 70} ${hy - 22} Z`} fill={dark} stroke={ink} strokeWidth={8} />
        </g>
      );
    case 'headphones':
      return (
        <g>
          <path d={`M${hx - 100} ${hy} Q${hx - 100} ${hy - 130} ${hx} ${hy - 132} Q${hx + 100} ${hy - 130} ${hx + 100} ${hy}`} fill="none" stroke={ink} strokeWidth={16} />
          <rect x={hx - 122} y={hy - 30} width={40} height={74} rx={18} fill={dark} stroke={ink} strokeWidth={7} />
          <rect x={hx + 82} y={hy - 30} width={40} height={74} rx={18} fill={dark} stroke={ink} strokeWidth={7} />
        </g>
      );
    case 'glasses':
      return (
        <g fill="none" stroke={ink} strokeWidth={8}>
          <rect x={hx - 66} y={hy - 44} width={58} height={50} rx={14} />
          <rect x={hx + 8} y={hy - 44} width={58} height={50} rx={14} />
          <path d={`M${hx - 8} ${hy - 22} L${hx + 8} ${hy - 22}`} />
        </g>
      );
    case 'chef-hat':
      return (
        <g stroke={ink} strokeWidth={7} fill="#FFFFFF">
          <rect x={hx - 62} y={hy - 118} width={124} height={42} rx={8} />
          <circle cx={hx - 46} cy={hy - 150} r={40} />
          <circle cx={hx + 46} cy={hy - 150} r={40} />
          <circle cx={hx} cy={hy - 176} r={46} />
        </g>
      );
    case 'owl-ears':
      return (
        <g fill={dark} stroke={ink} strokeWidth={7} strokeLinejoin="round">
          <path d={`M${hx - 80} ${hy - 50} L${hx - 96} ${hy - 150} L${hx - 34} ${hy - 86} Z`} />
          <path d={`M${hx + 80} ${hy - 50} L${hx + 96} ${hy - 150} L${hx + 34} ${hy - 86} Z`} />
        </g>
      );
    case 'bow':
      return (
        <g fill="#FF5A8C" stroke={ink} strokeWidth={7} strokeLinejoin="round">
          <path d={`M${hx + 40} ${hy - 86} L${hx + 4} ${hy - 124} L${hx + 6} ${hy - 62} Z`} />
          <path d={`M${hx + 40} ${hy - 86} L${hx + 84} ${hy - 120} L${hx + 82} ${hy - 58} Z`} />
          <circle cx={hx + 42} cy={hy - 88} r={12} />
        </g>
      );
    case 'helmet':
      return <path d={`M${hx - 100} ${hy - 6} Q${hx - 100} ${hy - 124} ${hx} ${hy - 128} Q${hx + 100} ${hy - 124} ${hx + 100} ${hy - 6} Z`} fill={dark} stroke={ink} strokeWidth={8} opacity={0.95} />;
    case 'beanie':
      return (
        <g stroke={ink} strokeWidth={7}>
          <path d={`M${hx - 90} ${hy - 44} Q${hx} ${hy - 170} ${hx + 90} ${hy - 44} Z`} fill={dark} />
          <rect x={hx - 98} y={hy - 62} width={196} height={34} rx={14} fill={shade(color, -0.25)} />
          <circle cx={hx} cy={hy - 140} r={20} fill="#FFFFFF" />
        </g>
      );
    case 'crown':
      return <path d={`M${hx - 70} ${hy - 76} L${hx - 70} ${hy - 136} L${hx - 34} ${hy - 104} L${hx} ${hy - 146} L${hx + 34} ${hy - 104} L${hx + 70} ${hy - 136} L${hx + 70} ${hy - 76} Z`} fill="#FFD54A" stroke={ink} strokeWidth={7} strokeLinejoin="round" />;
    default:
      return null;
  }
};

export const Mascot: React.FC<{kind?: string; accessory?: string; color: string; spans: GestureSpan[]; mouth: {t: number; s: string}[]; look?: number}> = ({kind = 'skeleton', accessory, color, spans, mouth, look = 0}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const t = frame / fps;
  let i = 0;
  while (i + 1 < spans.length && spans[i + 1].from <= t) i++;
  const cur = spans[i] ?? {from: 0, gesture: 'idle' as Gesture};
  const prev = spans[i - 1];
  let pose = poseOf(cur.gesture, t - cur.from);
  if (prev) {
    const k = interpolate(t - cur.from, [0, 0.28], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
    const eased = k * k * (3 - 2 * k);
    pose = mixPose(poseOf(prev.gesture, t - prev.from), pose, eased);
  }
  let shape = 'X';
  for (const c of mouth) {
    if (c.t <= t) shape = c.s;
    else break;
  }
  const talking = shape !== 'X' && shape !== 'A';
  const [hx, hy0] = pose.head;
  const hy = hy0 + (talking ? Math.sin(frame * 0.9) * 2.5 : 0);
  const blinkPhase = (t + 0.7) % 3.3;
  const blink = blinkPhase < 0.12 ? interpolate(blinkPhase, [0, 0.06, 0.12], [1, 0.1, 1]) : 1;
  const tilt = (cur.gesture === 'point' ? 6 : 0) + Math.sin(t * 1.3) * 2;
  const buddy = kind === 'buddy';
  const limb = (a: P, b: P, w = 24) =>
    buddy ? (
      <g>
        <line x1={a[0]} y1={a[1]} x2={b[0]} y2={b[1]} stroke="#101012" strokeWidth={w + 14} strokeLinecap="round" />
        <line x1={a[0]} y1={a[1]} x2={b[0]} y2={b[1]} stroke={color} strokeWidth={w} strokeLinecap="round" />
      </g>
    ) : (
      <line x1={a[0]} y1={a[1]} x2={b[0]} y2={b[1]} stroke={color} strokeWidth={w} strokeLinecap="round" />
    );
  const joint = (p: P, r = 12) => <circle cx={p[0]} cy={p[1]} r={r} fill="#050505" stroke={color} strokeWidth={7} />;
  return (
    <svg viewBox="0 0 600 760" width={600} height={760} style={{overflow: 'visible'}}>
      <ellipse cx={300} cy={748} rx={150} ry={14} fill="rgba(0,0,0,0.35)" />
      {buddy ? null : limb(pose.neck, pose.hip, 26)}
      {buddy ? null : limb(pose.shL, pose.shR)}
      {limb(pose.shL, pose.elL)}
      {limb(pose.elL, pose.haL)}
      {limb(pose.shR, pose.elR)}
      {limb(pose.elR, pose.haR)}
      {limb(pose.hpL, pose.hpR)}
      {limb(pose.hpL, pose.knL)}
      {limb(pose.knL, pose.ftL)}
      {limb(pose.hpR, pose.knR)}
      {limb(pose.knR, pose.ftR)}
      {buddy ? (
        <path
          d={`M${pose.shL[0] - 18} ${pose.shL[1] - 6} Q${pose.neck[0]} ${pose.neck[1] - 26} ${pose.shR[0] + 18} ${pose.shR[1] - 6} L${pose.hpR[0] + 30} ${pose.hip[1] + 14} Q${pose.hip[0]} ${pose.hip[1] + 48} ${pose.hpL[0] - 30} ${pose.hip[1] + 14} Z`}
          fill={shade(color, -0.12)} stroke="#101012" strokeWidth={10} strokeLinejoin="round"
        />
      ) : (
        [pose.shL, pose.shR, pose.elL, pose.elR, pose.hpL, pose.hpR, pose.knL, pose.knR].map((p, k) => <React.Fragment key={k}>{joint(p)}</React.Fragment>)
      )}
      {[pose.haL, pose.haR, pose.ftL, pose.ftR].map((p, k) => (
        <circle key={k} cx={p[0]} cy={p[1]} r={17} fill={color} />
      ))}
      <g transform={`rotate(${tilt} ${hx} ${hy + 60})`}>
        <circle cx={hx} cy={hy} r={94} fill={buddy ? color : '#101012'} stroke={buddy ? '#101012' : color} strokeWidth={12} />
        {buddy ? <ellipse cx={hx - 34} cy={hy - 46} rx={26} ry={14} fill="rgba(255,255,255,0.28)" transform={`rotate(-25 ${hx - 34} ${hy - 46})`} /> : null}
        {[-36, 36].map((dx) => (
          <g key={dx}>
            <ellipse cx={hx + dx} cy={hy - 16} rx={21} ry={27 * blink} fill="#FFFFFF" />
            <circle cx={hx + dx + 5 + look * 6} cy={hy - 12 - (cur.gesture === 'point' ? 8 : 0)} r={10 * Math.min(1, blink * 1.4)} fill="#050505" />
          </g>
        ))}
        <Mouth shape={shape} x={hx} y={hy + 46} />
        {buddy ? <Accessory kind={accessory} hx={hx} hy={hy} color={color} /> : null}
      </g>
    </svg>
  );
};
