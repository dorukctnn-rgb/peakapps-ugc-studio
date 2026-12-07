import React from 'react';
import {Composition} from 'remotion';
import {Talk, type TalkProps} from './Talk';

const empty: TalkProps = {
  id: 'empty', fps: 30, durationInFrames: 90, audio: '', words: [], lines: [], mouth: [], segments: [],
  brand: {accent: '#D7FF1F', bg: '#050505', logo: '', cta: 'PLAY FREE', url: 'example.com'},
  mascot: {kind: 'skeleton', color: '#D7FF1F'}, end: {from: 2, gesture: 'cheer'},
};

export const Root: React.FC = () => (
  <Composition
    id="Talk"
    component={Talk}
    width={1080}
    height={1920}
    fps={30}
    durationInFrames={90}
    defaultProps={empty}
    calculateMetadata={({props}) => ({durationInFrames: props.durationInFrames, fps: props.fps})}
  />
);
