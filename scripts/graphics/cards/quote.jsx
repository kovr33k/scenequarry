import React from 'react';
import {AbsoluteFill, Easing, interpolate, useCurrentFrame, useVideoConfig} from 'remotion';

// A quoted sentence that appears line by line as the voice says it.
// scene.data: {words: [{text, at_frame}], label, source}.
const LAND = Easing.bezier(0.16, 1, 0.3, 1);
const WIDTH = 1480;

const sizeFor = (length) => (length <= 70 ? 96 : length <= 130 ? 80 : length <= 200 ? 66 : 56);

const lines = (words, size) => {
  const room = WIDTH / (size * 0.56);
  const total = words.reduce((sum, w) => sum + w.text.length + 1, 0);
  const wanted = total / Math.ceil(total / room);
  const rows = [[]];
  let used = 0;
  for (const word of words) {
    if (used && used + word.text.length > Math.min(room, wanted + 4)) {
      rows.push([]);
      used = 0;
    }
    rows[rows.length - 1].push(word);
    used += word.text.length + 1;
  }
  return rows;
};

export const AuthorScene = ({scene, style}) => {
  const frame = useCurrentFrame();
  const {durationInFrames} = useVideoConfig();
  const colors = {background: '#16181b', accent: '#e0a030', text: '#f0efec', secondary: '#9aa0a6', shadow: '#3f464d', ...style?.colors};
  const sizes = {body: 38, source: 26, ...style?.text_sizes};
  const title = style?.fonts?.[0]?.family || 'IBM Plex Sans';
  const body = style?.fonts?.[1]?.family || title;
  const {words, label, source} = scene.data;
  const size = sizeFor(words.reduce((sum, w) => sum + w.text.length + 1, 0));
  const rows = lines(words, size);
  const reveal = (at, length = 18) =>
    interpolate(frame, [at, at + length], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: LAND});
  const drift = (frame / durationInFrames) * 90;
  return (
    <AbsoluteFill style={{backgroundColor: colors.background, fontFamily: body, color: colors.text}}>
      <svg width="1920" height="1080" style={{position: 'absolute'}}>
        <g transform={`translate(0 ${-drift})`} stroke={colors.shadow} strokeWidth={1} opacity={0.35}>
          {Array.from({length: 9}, (_, i) => <line key={i} x1={0} y1={i * 160} x2={1920} y2={i * 160} />)}
        </g>
      </svg>
      <div style={{position: 'absolute', left: 160, right: 160, top: 0, bottom: 0, display: 'flex', flexDirection: 'column', justifyContent: 'center'}}>
        <div style={{overflow: 'hidden', height: 170, marginLeft: -6}}>
          <div style={{fontFamily: title, fontWeight: 600, fontSize: 260, lineHeight: '110px', color: colors.accent, transform: `translateY(${(1 - reveal(-8, 20)) * 100}%)`}}>
            «
          </div>
        </div>
        {rows.map((row, i) => (
          <div key={i} style={{overflow: 'hidden', paddingBottom: size * 0.08}}>
            <div style={{fontWeight: 600, fontSize: size, lineHeight: 1.18, whiteSpace: 'nowrap', transform: `translateY(${(1 - reveal(Math.max(0, row[0].at_frame - 5))) * 112}%)`}}>
              {row.map((word) => word.text).join(' ')}
            </div>
          </div>
        ))}
        <div style={{overflow: 'hidden', marginTop: 40}}>
          <div style={{fontSize: sizes.body, transform: `translateY(${(1 - reveal(6)) * 112}%)`}}>{label}</div>
        </div>
      </div>
      {source && source !== label ? (
        <div style={{position: 'absolute', left: 160, bottom: 90, overflow: 'hidden', fontSize: sizes.source, color: colors.secondary}}>
          <div style={{transform: `translateY(${(1 - reveal(14)) * 110}%)`}}>{source}</div>
        </div>
      ) : null}
    </AbsoluteFill>
  );
};
