import React from 'react';
import {AbsoluteFill, Easing, OffthreadVideo, interpolate, staticFile, useCurrentFrame, useVideoConfig} from 'remotion';

// Who is seen, where and when, on the footage itself. scene.data: {src, zoom, focus, lines, credit, stands, leaves_s}.
// `lines`: one to three, the place with the date, the person or the thing, the office or what happens. `stands`: the
// shot before had the same first line, which therefore stays, and only the others change. `zoom` and `focus` (shares of
// the picture) cut black edges and captions of others off. `leaves_s` is the second from which the words go away in a
// long shot.
const LAND = Easing.bezier(0.16, 1, 0.3, 1), LEAVE = Easing.bezier(0.6, 0, 0.9, 0.35);
const LEFT = 96, FOOT = 88, WIDEST = 1500, PUSH = 0.04;
// Size, height of the line in sizes, the widest usual letter in sizes, and the delay of each line.
const ROWS = [[76, 1.28, 0.46, 0], [44, 1.3, 0.58, 0.1], [38, 1.36, 0.56, 0.17]];

const ramp = (t, from, to, easing = LAND) =>
  interpolate(t, [from, Math.max(to, from + 0.01)], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing});
const held = (value, low, high) => Math.min(high, Math.max(low, value));
// How long a line is at a size, as a guess: a Latin letter takes a share of the size and a Chinese one all of it.
const long = (text, size, letter) => [...text].reduce((sum, c) => sum + (c.codePointAt(0) > 0x2e7f ? 1 : letter), 0) * size;

// One line that rises from under its lower edge and leaves through the upper one.
const Line = ({t, at, out, high, font, color, children}) => {
  const move = 1 - ramp(t, at, at + 0.55) - ramp(t, out, out + 0.26, LEAVE);
  return (
    <div style={{overflow: 'hidden', height: high}}>
      <div style={{transform: `translateY(${move * high}px)`, font, lineHeight: `${high}px`, color, whiteSpace: 'nowrap'}}>{children}</div>
    </div>
  );
};

export const AuthorScene = ({scene, style}) => {
  const {fps, durationInFrames} = useVideoConfig(), t = useCurrentFrame() / fps, seconds = durationInFrames / fps;
  const {src, zoom = 1, focus = [0.5, 0.5], lines, credit, stands, leaves_s: leaves = 1e4} = scene.data;
  const colors = {black: '#101012', accent: '#e0a030', text: '#f0efec', ...style?.colors};
  const title = style?.fonts?.[0]?.family || 'IBM Plex Sans', body = style?.fonts?.[1]?.family || title;
  const near = zoom * (1 + (PUSH * t) / seconds), wide = 1920 * near, high = 1080 * near;
  const picture = {left: held(960 - focus[0] * wide, 1920 - wide, 0), top: held(540 - focus[1] * high, 1080 - high, 0)};
  const rows = lines.map((text, n) => {
    const [size, tall, letter, later] = ROWS[n], wants = long(text, size, letter), fits = size * Math.min(1, WIDEST / wants);
    return {text, high: size * tall, later, wants: Math.min(WIDEST, wants), font: `${n < 2 ? 600 : 400} ${fits.toFixed(1)}px "${n ? body : title}"`, color: n < 2 ? colors.text : '#DCD9D3'};
  });
  const block = rows.reduce((sum, row) => sum + row.high, 0) - 10, gone = ramp(t, leaves + 0.1, leaves + 0.45, LEAVE);
  // A long last line would run into the name of the source, which then stands in a row of its own.
  const meets = LEFT + 38 + rows.at(-1).wants + 60 > 1920 - LEFT - long(credit, 26, 0.56);
  const dark = 1 - gone, rule = (stands ? 1 : ramp(t, 0.04, 0.42)) * (1 - gone);
  return (
    <AbsoluteFill style={{background: colors.black, overflow: 'hidden'}}>
      <OffthreadVideo muted src={staticFile(src)} style={{position: 'absolute', ...picture, width: wide, height: high, maxWidth: 'none'}} />
      <AbsoluteFill style={{opacity: dark, background: 'linear-gradient(0deg, rgba(16,16,18,.72) 0%, rgba(16,16,18,.5) 16%, rgba(16,16,18,0) 44%), radial-gradient(1300px 620px at 8% 100%, rgba(16,16,18,.72), rgba(16,16,18,0))'}} />
      <div style={{position: 'absolute', left: LEFT, bottom: FOOT, height: block}}>
        <div style={{position: 'absolute', left: 0, bottom: 0, width: 8, height: block * rule, background: colors.accent}} />
        <div style={{position: 'absolute', left: 38, top: -6, width: 1640}}>
          {rows.map(({text, later, wants, ...row}, n) => <Line key={n} t={t} at={stands && !n ? -9 : 0.1 + later} out={leaves + later / 2} {...row}>{text}</Line>)}
        </div>
      </div>
      <div style={{position: 'absolute', right: LEFT, bottom: meets ? FOOT - 44 : FOOT, opacity: dark, font: `400 26px/36px "${body}"`, color: '#CFCCC6'}}>{credit}</div>
    </AbsoluteFill>
  );
};
