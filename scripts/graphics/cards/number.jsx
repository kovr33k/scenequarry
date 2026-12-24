import React from 'react';
import {AbsoluteFill, Easing, interpolate, useCurrentFrame, useVideoConfig} from 'remotion';

// One number with what it counts. scene.data: {big, label, source}; the first beat is the second the number is spoken.
// A percentage or a range of percentages also fills a scale of one hundred marks. A year or a date stands still.
const LAND = Easing.bezier(0.16, 1, 0.3, 1);
const COUNT = Easing.out(Easing.cubic);
const COUNT_FRAMES = 30;
const LEFT = 160;
const WIDTH = 1600;
const NUMBER = '\\d[\\d.,\\s\\u00a0]*\\d|\\d';

const amount = (text) => Number(text.replace(/[.\s\u00a0]/g, '').replace(',', '.'));

const YEAR = /^(1[5-9]|20)\d\d$/;

const parse = (big) => {
  const range = new RegExp(`(${NUMBER})\\s*(?:%\\s*)?(?:al|a|to|–|-)\\s*(${NUMBER})(.*)$`, 's').exec(big);
  if (range) {
    const after = range[3].trim();
    return {before: '', parts: [range[1], '–', range[2]], after, from: amount(range[1]), to: amount(range[2]), percent: after.startsWith('%')};
  }
  if (YEAR.test(big.trim()) || /\d[^\d]*[a-z][^\d]*\d/i.test(big)) return {before: '', parts: [], date: big, after: ''};
  const one = new RegExp(`^(.*?)(${NUMBER})(.*)$`, 's').exec(big) || ['', '', big, ''];
  const after = one[3].trim();
  return {before: one[1].trim(), parts: [one[2]], after, from: 0, to: amount(one[2]), percent: after.startsWith('%')};
};

// Digits appear exactly as the script writes them; counting only changes which digits are shown on the way.
const counted = (digits, progress) => {
  const plain = digits.replace(/\D/g, '');
  const now = String(Math.round(Number(plain) * progress)).padStart(plain.length, ' ');
  let index = 0;
  let started = false;
  return [...digits].map((char) => {
    if (!/\d/.test(char)) return started ? char : ' ';
    const digit = progress === 1 ? plain[index] : now[index];
    index += 1;
    started = started || digit !== ' ';
    return digit;
  });
};

export const AuthorScene = ({scene, style}) => {
  const frame = useCurrentFrame();
  const {durationInFrames} = useVideoConfig();
  const colors = {background: '#16181b', accent: '#e0a030', text: '#f0efec', secondary: '#9aa0a6', shadow: '#3f464d', ...style?.colors};
  const sizes = {big_number: 230, number_label: 50, source: 26, ...style?.text_sizes};
  const title = style?.fonts?.[0]?.family || 'IBM Plex Sans';
  const body = style?.fonts?.[1]?.family || title;
  const {before, parts, date, after, from: low, to: high, percent} = parse(scene.data.big);
  const scale = percent && high <= 100;
  const still = parts.length !== 1 || parts[0].replace(/\D/g, '').length < 2;
  const landed = Math.max(14, Math.min(scene.beats[0].at_frame + 8, durationInFrames - 12));
  const start = Math.max(0, landed - COUNT_FRAMES);
  const at = (from, length, easing = LAND) =>
    interpolate(frame, [from, from + length], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing});
  const count = still ? 1 : at(start, landed - start, COUNT);
  const fill = at(start, landed - start, COUNT);
  const enter = at(start, 16);
  const drift = (frame / durationInFrames) * 90;
  const words = {fontFamily: title, fontWeight: 600, fontSize: sizes.big_number * 0.42, color: colors.text, lineHeight: 1};
  const top = scale ? 230 : 330;
  return (
    <AbsoluteFill style={{backgroundColor: colors.background, fontFamily: body, color: colors.text}}>
      <svg width="1920" height="1080" style={{position: 'absolute'}}>
        <g transform={`translate(${-drift} 0)`} stroke={colors.shadow} strokeWidth={1} opacity={0.3}>
          {Array.from({length: 15}, (_, i) => <line key={i} x1={i * 160} y1={0} x2={i * 160} y2={1080} />)}
        </g>
        {scale
          ? Array.from({length: 100}, (_, i) => {
              const on = i + 1 > low && i < low + (high - low) * fill && fill > 0;
              const tall = 130 * at(-8 + i * 0.12, 16);
              return <rect key={i} x={LEFT + (i * WIDTH) / 100} y={790 - tall} width={9} height={tall} fill={on ? colors.accent : colors.shadow} />;
            })
          : null}
      </svg>
      <div style={{position: 'absolute', left: LEFT, width: WIDTH, top}}>
        <div style={{overflow: 'hidden', paddingBottom: 12}}>
          <div style={{transform: `translateY(${(1 - at(-8, 18)) * 110}%)`, fontSize: sizes.number_label, lineHeight: 1.25}}>{scene.data.label}</div>
        </div>
        {scale ? null : <div style={{height: 6, width: `${at(start, landed - start + 15) * 100}%`, backgroundColor: colors.shadow, marginTop: 24}} />}
        <div style={{overflow: 'hidden', marginTop: 24}}>
          <div style={{display: 'flex', alignItems: 'baseline', gap: 32, transform: `translateY(${(1 - enter) * 105}%)`}}>
            {before ? <span style={words}>{before}</span> : null}
            {date ? (
              <span style={{...words, whiteSpace: 'nowrap', color: colors.accent, fontSize: Math.min(sizes.big_number, WIDTH / (date.length * 0.48)), lineHeight: 1.12}}>{date}</span>
            ) : null}
            <span style={{display: 'flex', fontFamily: title, fontWeight: 600, fontSize: sizes.big_number, lineHeight: 1.12, color: colors.accent}}>
              {parts.flatMap((part, p) =>
                counted(part, part === '–' ? 1 : count).map((char, i) => (
                  <span key={`${p}-${i}`} style={{width: /[.,]/.test(part[i]) ? '0.26em' : '0.5em', textAlign: 'center', whiteSpace: 'pre'}}>
                    {part === '–' ? '–' : char}
                  </span>
                )),
              )}
            </span>
            {after ? <span style={words}>{after}</span> : null}
          </div>
        </div>
      </div>
      {scene.data.source ? (
        <div style={{position: 'absolute', left: LEFT, bottom: 90, overflow: 'hidden', fontSize: sizes.source, color: colors.secondary}}>
          <div style={{transform: `translateY(${(1 - at(landed, 18)) * 110}%)`}}>{scene.data.source}</div>
        </div>
      ) : null}
    </AbsoluteFill>
  );
};
