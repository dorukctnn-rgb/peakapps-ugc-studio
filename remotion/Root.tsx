import React from 'react';
import {Composition} from 'remotion';
import {Talk, type TalkProps} from './Talk';
import {Presenter, type PresenterProps} from './Presenter';

const brand = {accent: '#D7FF1F', bg: '#050505', logo: '', cta: 'PLAY FREE', url: 'example.com'};
const empty: TalkProps = {
  id: 'empty', fps: 30, durationInFrames: 90, audio: '', words: [], lines: [], mouth: [], segments: [], brand,
  mascot: {kind: 'skeleton', color: '#D7FF1F'}, end: {from: 2, gesture: 'cheer'},
};
const emptyP: PresenterProps = {id: 'empty', fps: 30, durationInFrames: 90, clips: [], words: [], lines: [], segments: [], sfx: '', brand, end: {from: 2}, face: ''};

export const Root: React.FC = () => (
  <>
    <Composition id="Talk" component={Talk} width={1080} height={1920} fps={30} durationInFrames={90} defaultProps={empty}
      calculateMetadata={({props}) => ({durationInFrames: props.durationInFrames, fps: props.fps})} />
    <Composition id="Presenter" component={Presenter} width={1080} height={1920} fps={30} durationInFrames={90} defaultProps={emptyP}
      calculateMetadata={({props}) => ({durationInFrames: props.durationInFrames, fps: props.fps})} />
  </>
);
