import React from 'react';
import {AbsoluteFill, Easing, OffthreadVideo, interpolate, staticFile, useCurrentFrame, useVideoConfig} from 'remotion';

// Words said on camera: the real recording with its date, the speaker, a small link and the main thought as it is said.
// scene.data: {video, seconds, covered, labels, keys: [{from, to, lines: [{text, at, main}]}]}. The voice of the recording is a sound of the scene.
const LAND = Easing.bezier(0.16, 1, 0.3, 1);
const LEAVE = Easing.bezier(0.6, 0, 0.9, 0.35);

const ramp = (t, a, b, easing = LAND) => interpolate(t, [a, b], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing});

const Rising = ({t, at, height, style, children}) => (
  <div style={{overflow: 'hidden', height}}>
    <div style={{transform: `translateY(${(1 - ramp(t, at, at + 0.6)) * height}px)`, whiteSpace: 'nowrap', ...style}}>{children}</div>
  </div>
);

const Key = ({group, t, title, colors}) => {
  if (t < group.from - 0.1 || t > group.to + 0.3) return null;
  const out = ramp(t, group.to, group.to + 0.25, LEAVE);
  const size = Math.max(...group.lines.map((line) => line.text.length)) > 30 ? 62 : 76;
  return (
    <div style={{position: 'absolute', right: 96, bottom: 92, textAlign: 'right'}}>
      {group.lines.map((line, i) => (
        <div key={i} style={{overflow: 'hidden', height: size * 1.48}}>
          <div style={{whiteSpace: 'nowrap', font: `600 ${size}px/${size * 1.37}px "${title}"`, color: colors.text, transform: `translateY(${(1 - ramp(t, line.at - 0.1, line.at + 0.45)) * 130 - out * 130}px)`}}>
            <span style={line.main ? {background: colors.accent, color: '#101012', padding: '2px 18px 6px'} : null}>{line.text}</span>
          </div>
        </div>
      ))}
    </div>
  );
};

export const AuthorScene = ({scene, style}) => {
  const {fps} = useVideoConfig();
  const t = useCurrentFrame() / fps;
  const colors = {background: '#16181b', accent: '#e0a030', text: '#f0efec', secondary: '#b9bec3', ...style?.colors};
  const title = style?.fonts?.[0]?.family || 'IBM Plex Sans';
  const body = style?.fonts?.[1]?.family || title;
  const {video, seconds, labels, keys, covered} = scene.data;
  const apart = labels.name.length + labels.role.length > 36;
  return (
    <AbsoluteFill style={{background: colors.background}}>
      <OffthreadVideo muted src={staticFile(video)} style={{width: '100%', height: '100%', objectFit: 'cover', transformOrigin: '55% 24%', transform: `scale(${1.02 + (0.03 * t) / seconds})`}} />
      {/* Captions of another channel at the foot of the picture must not be read through the shade. */}
      <AbsoluteFill style={{background: `linear-gradient(to top, ${colors.background}${covered ? 'ff' : 'f2'} ${covered ? 24 : 0}%, ${colors.background}${covered ? 'f2 32' : 'd9 20'}%, ${colors.background}${covered ? '99 42' : '66 38'}%, ${colors.background}00 ${covered ? 56 : 52}%)`}} />
      <div style={{position: 'absolute', left: 96, bottom: 84, color: colors.text, fontFamily: body}}>
        <Rising t={t} at={0.15} height={100} style={{font: `600 72px/88px "${title}"`}}>{labels.date.join(' ')}</Rising>
        {apart ? (
          <>
            <Rising t={t} at={0.3} height={50} style={{fontSize: 38, lineHeight: '48px', fontWeight: 600}}>{labels.name}</Rising>
            <Rising t={t} at={0.36} height={44} style={{fontSize: 30, lineHeight: '42px', color: '#B9BEC3'}}>{labels.role}</Rising>
          </>
        ) : (
          <Rising t={t} at={0.3} height={50} style={{fontSize: 38, lineHeight: '48px', fontWeight: 600}}>
            {labels.name}
            <span style={{fontWeight: 400, color: '#B9BEC3'}}>{`  ${labels.role}`}</span>
          </Rising>
        )}
        <Rising t={t} at={0.45} height={40} style={{fontSize: 26, lineHeight: '38px', color: '#B9BEC3'}}>{labels.link}</Rising>
      </div>
      {keys.map((group, i) => <Key key={i} group={group} t={t} title={title} colors={colors} />)}
    </AbsoluteFill>
  );
};
