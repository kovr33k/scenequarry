import React from 'react';
import {AbsoluteFill, Easing, Img, OffthreadVideo, continueRender, delayRender, interpolate, interpolateColors, staticFile, useCurrentFrame, useVideoConfig} from 'remotion';

// A written quotation on its real page. First the original; just before the voice reads it, all visible text turns
// into the language of the film, in grey, row by row from the quotation. The words that are read turn dark.
// scene.data: {images, shapes, area, paras, labels, begin, backdrop}; sizes are pixels of the captured page.
const LAND = Easing.bezier(0.16, 1, 0.3, 1);
const TRAVEL = Easing.bezier(0.65, 0, 0.35, 1);
const CARD = {left: 763, width: 1065, far: 0.833, middle: 500};
const TALLEST = 340;
const FOOT = 24;
const COLUMN = 610;

const ramp = (t, a, b, easing = LAND) =>
  interpolate(t, [a, Math.max(b, a + 0.01)], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing});
const mix = (from, to, share) => from + (to - from) * share;

const pen = typeof document === 'undefined' ? null : document.createElement('canvas').getContext('2d');
const measure = (text, size, weight, family) => {
  pen.font = `${weight} ${size}px "${family}"`;
  return pen.measureText(text).width;
};

const useFaces = (families) => {
  const [handle] = React.useState(() => delayRender('measuring faces'));
  const [ready, setReady] = React.useState(false);
  React.useEffect(() => {
    let left = 100;
    const look = () => {
      const there = families.split('|').every((family) => {
        const found = [...document.fonts].filter((face) => face.family.replace(/["']/g, '') === family);
        return found.length && found.every((face) => face.status === 'loaded');
      });
      if (there || (left -= 1) < 0) {
        setReady(true);
        continueRender(handle);
      } else setTimeout(look, 30);
    };
    look();
  }, [families, handle]);
  return ready;
};

const breakRows = ({words, w, size, weight}, family) => {
  const rows = [[]];
  let used = 0;
  for (const word of words) {
    const own = measure(word.t, size, word.a === undefined ? weight : 600, family);
    if (used && used + own > w + 1) {
      rows.push([]);
      used = 0;
    }
    rows[rows.length - 1].push(word);
    used += own + measure(' ', size, weight, family);
  }
  return rows;
};

// The translation starts where the original starts; when that is out of sight, its quotation stays in place instead.
const layOut = ({paras, area}, family) => {
  const set = paras.map((para) => ({...para, rows: breakRows(para, family)}));
  const tall = (para) => para.rows.length * para.line;
  const said = set.findIndex((para) => para.words.some((word) => word.a !== undefined));
  const tops = [];
  if (area.from_start) {
    set.forEach((para, i) => tops.push(i ? tops[i - 1] + tall(set[i - 1]) + para.gap : para.y));
  } else {
    const row = set[said].rows.findIndex((words) => words.some((word) => word.a !== undefined));
    tops[said] = area.quote - row * set[said].line;
    for (let i = said + 1; i < set.length; i += 1) tops[i] = tops[i - 1] + tall(set[i - 1]) + set[i].gap;
    for (let i = said - 1; i >= 0; i -= 1) tops[i] = tops[i + 1] - set[i + 1].gap - tall(set[i]);
  }
  const rows = set.flatMap((para, i) => para.rows.map((words, n) => ({words, para, y: Math.round(tops[i] + n * para.line)})));
  const bands = [];
  let floor = Math.min(area.top, rows[0].y);
  const fill = (to, para) => {
    for (; floor < to; floor += 24) bands.push({y: floor, h: Math.min(24, to - floor), para});
    floor = Math.max(floor, to);
  };
  for (const row of rows) {
    fill(row.y, row.para);
    bands.push({...row, h: Math.ceil(row.para.line)});
    floor = row.y + Math.ceil(row.para.line);
  }
  fill(area.bottom, set[set.length - 1]);
  const read = bands.filter((band) => band.words?.some((word) => word.a !== undefined));
  return {bands, from: read[0].y, to: read[read.length - 1].y + read[read.length - 1].h, focus: bands.indexOf(read[0]), end: Math.max(floor, area.bottom)};
};

const luma = (colour) => {
  const [r, g, b] = (colour.match(/[\d.]+/g) || [255, 255, 255]).map(Number);
  return (r * 0.3 + g * 0.59 + b * 0.11) / 255;
};
const inks = (para) => (luma(para.paper) > 0.5 ? {ink: '#101012', grey: '#A3A8AD'} : {ink: para.color, grey: '#7E858C'});

const Word = ({word, line, i, t, accent, band}) => {
  const {ink, grey} = inks(band.para);
  const space = i < line.length - 1 ? ' ' : '';
  if (word.a === undefined) return <span style={{fontWeight: band.para.weight}}>{word.t + space}</span>;
  const open = word.key && line[i - 1]?.key !== word.key;
  const end = word.key && line[i + 1]?.key !== word.key;
  const box = word.main ? {top: '3%', bottom: '3%'} : {top: '89%', bottom: '4%'};
  return (
    <span style={{position: 'relative', fontWeight: 600, color: interpolateColors(t, [word.a, word.a + 0.16], [grey, word.main ? '#101012' : ink])}}>
      {word.key ? (
        <span style={{position: 'absolute', left: open ? -2 : -1.5, right: end ? (space ? 2.4 : -2) : -1.5, ...box, background: accent, clipPath: `inset(0 ${(1 - ramp(t, word.a, word.b, Easing.linear)) * 100}% 0 0)`}} />
      ) : null}
      <span style={{position: 'relative'}}>{word.t + space}</span>
    </span>
  );
};

const Translation = ({plan, sheet, begin, t, accent, family}) =>
  plan.bands.map((band, i) => {
    const from = begin + Math.abs(i - plan.focus) * 0.028;
    const shown = ramp(t, from, from + 0.45, TRAVEL);
    if (!shown) return null;
    const {para, words, y, h} = band;
    return (
      <div key={i} style={{position: 'absolute', left: 0, top: y - sheet.y, width: sheet.w, height: h + 0.5, background: para.paper, clipPath: `inset(0 ${(1 - shown) * 100}% 0 0)`}}>
        {words ? (
          <div style={{position: 'absolute', left: para.x - sheet.x, top: 0, display: 'flex', whiteSpace: 'pre', font: `${para.weight} ${para.size}px/${h}px "${family}"`, color: inks(para).grey}}>
            {words.map((word, n) => <Word key={n} word={word} line={words} i={n} t={t} accent={accent} band={band} />)}
          </div>
        ) : null}
      </div>
    );
  });

const Rising = ({t, at, height, children}) => (
  <div style={{overflow: 'hidden', height}}>
    <div style={{transform: `translateY(${(1 - ramp(t, at, at + 0.6)) * height}px)`}}>{children}</div>
  </div>
);

const Labels = ({labels, t, begin, colors, title, body}) => {
  const date = Math.min(88, ...labels.date.map((line) => (88 * COLUMN) / measure(line, 88, 600, title)));
  return (
    <>
      <div style={{position: 'absolute', left: 96, top: 96, width: COLUMN, color: colors.text, fontFamily: body}}>
        {labels.date.map((line, i) => (
          <Rising key={i} t={t} at={0.1 + i * 0.08} height={110}><div style={{font: `600 ${date}px/104px "${title}"`, whiteSpace: 'nowrap'}}>{line}</div></Rising>
        ))}
        <div style={{height: 40}} />
        <Rising t={t} at={0.45} height={labels.name.length > 22 ? 116 : 60}><div style={{fontWeight: 600, fontSize: 44, lineHeight: '56px'}}>{labels.name}</div></Rising>
        <Rising t={t} at={0.53} height={140}><div style={{fontSize: 32, lineHeight: '44px', color: colors.secondary}}>{labels.role}</div></Rising>
      </div>
      <div style={{position: 'absolute', left: 96, bottom: 96, width: 600, fontFamily: body, fontSize: 26, lineHeight: '38px', color: colors.secondary}}>
        <Rising t={t} at={0.8} height={labels.place.length > 40 ? 80 : 42}><div style={{fontSize: 28, lineHeight: '40px', color: colors.text}}>{labels.place}</div></Rising>
        <Rising t={t} at={0.86} height={42}>{labels.link}</Rising>
        <Rising t={t} at={begin + 0.35} height={42}>{labels.translated}</Rising>
      </div>
    </>
  );
};

export const AuthorScene = ({scene, style}) => {
  const {fps} = useVideoConfig();
  const t = useCurrentFrame() / fps;
  const colors = {background: '#16181b', accent: '#e0a030', text: '#f0efec', secondary: '#9aa0a6', ...style?.colors};
  const title = style?.fonts?.[0]?.family || 'IBM Plex Sans';
  const body = style?.fonts?.[1]?.family || title;
  const {images, shapes, area, paras, labels, begin, backdrop} = scene.data;
  const ready = useFaces(`${title}|${body}`);
  const plan = React.useMemo(() => ready && layOut({paras, area}, body), [ready, paras, area, body]);
  if (!plan) return null;

  // The camera reaches the quotation when the translation begins; a long one it follows down with the voice.
  const main = shapes[shapes.length - 1];
  const near = CARD.width / main.w;
  const moves = Math.min(1.2, Math.max(0, begin - 0.1));
  const k = moves < 0.5 ? 1 : ramp(t, begin - moves, begin, TRAVEL);
  const zoom = Math.exp(mix(Math.log(near * CARD.far), Math.log(near), k)) * (1 + 0.0012 * t);
  const words = plan.bands.flatMap((band) => band.words || []).filter((word) => word.a !== undefined);
  const slack = Math.max(0, plan.to - plan.from - TALLEST) / 2;
  const follow = ramp(t, words[0].a + 1, words[words.length - 1].a, Easing.linear);
  const target = CARD.middle - ((plan.from + plan.to) / 2 + mix(-slack, slack, follow)) * zoom;
  const x = mix(831 - main.x * zoom, CARD.left - main.x * zoom, k);
  const y = Math.min(110, mix(80, target, k)) + (1 - ramp(t, -0.25, 0.75)) * 260;
  const shade = backdrop ? mix(0.3, 0.82, ramp(t, 0, 0.7, TRAVEL)) : 1;
  const holds = (shape) => shape === shapes.find((one) => area.quote >= one.y && area.quote <= one.y + one.h && one.w === main.w);
  const fade = area.from_start ? 0 : ramp(t, begin, begin + 0.6, Easing.linear) * 0.93;
  // A translation is often longer than its original: the paper grows with it.
  const grown = (shape) => (holds(shape) ? Math.max(0, plan.end + FOOT - shape.y - shape.h) * ramp(t, begin, begin + 0.6, TRAVEL) : 0);

  return (
    <AbsoluteFill style={{background: colors.background}}>
      {backdrop ? (
        <OffthreadVideo muted src={staticFile(backdrop.src)} style={{position: 'absolute', width: `${backdrop.zoom * 100}%`, height: `${backdrop.zoom * 100}%`, left: `${backdrop.x}%`, top: `${backdrop.y}%`, maxWidth: 'none', objectFit: 'cover', filter: 'saturate(.5)'}} />
      ) : null}
      <AbsoluteFill style={{background: colors.background, opacity: shade}} />
      <div style={{position: 'absolute', left: x, top: y, transform: `scale(${zoom})`, transformOrigin: '0 0'}}>
        {shapes.map((shape, i) => {
          const image = images[shape.image];
          return (
            <div key={i} style={{position: 'absolute', left: shape.x, top: shape.y, width: shape.w, height: shape.h + grown(shape), borderRadius: shape.r, overflow: 'hidden', background: grown(shape) ? paras[paras.length - 1].paper : '#fff', filter: 'brightness(.955)'}}>
              <Img src={staticFile(image.src)} style={{position: 'absolute', left: image.x - shape.x, top: image.y - shape.y, width: image.w, height: image.h, maxWidth: 'none'}} />
              {holds(shape) ? (
                <>
                  <div style={{position: 'absolute', left: 0, right: 0, top: 0, height: Math.max(0, area.top - shape.y - 2), background: paras[0].paper, opacity: fade}} />
                  <div style={{position: 'absolute', left: 0, right: 0, top: plan.end - shape.y, bottom: 0, background: paras[0].paper, opacity: fade}} />
                  <Translation plan={plan} sheet={shape} begin={begin} t={t} accent={colors.accent} family={body} />
                </>
              ) : null}
            </div>
          );
        })}
      </div>
      <Labels labels={labels} t={t} begin={begin} colors={colors} title={title} body={body} />
    </AbsoluteFill>
  );
};
