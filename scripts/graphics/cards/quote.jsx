import React from 'react';
import {AbsoluteFill, Easing, Img, OffthreadVideo, continueRender, delayRender, interpolate, interpolateColors, staticFile, useCurrentFrame, useVideoConfig} from 'remotion';

// A quotation at its source. First the original alone: the recording in which it is said, or its real page. Just before
// the voice reads it a light sheet opens beside the original, with the date, the person and the whole translation in
// grey; the words turn dark as they are read and the main thought is marked, on the page too.
// scene.data: {seconds, opens, words: [{t, a, b, key, main}], labels} and {video: {src, covered, above, faces}} or
// {page: {images, shapes, rows, size, column, fades_from, paper, stressed: [{a, b, rows}]}, backdrop}. `faces` are
// [{from, at: [x, y, height]}], one for every shot; captions of others take the shares `covered` at the foot of the
// picture and `above` at its top. A page is measured in its own pixels; `rows` are the boxes of the quotation in the
// original, `stressed` those of its main thoughts and `column` the edges of the text around it.
const LAND = Easing.bezier(0.16, 1, 0.3, 1);
const TRAVEL = Easing.bezier(0.65, 0, 0.35, 1);
const [WIDE, HIGH, SPLIT] = [1920, 1080, 900];
const SLIDE_S = 1.1;
const SHEET = {w: WIDE - SPLIT, left: 84, w_text: WIDE - SPLIT - 84 - 88, top: 330, tall: 565, leading: 1.34, largest: 116, smallest: 30};
const INK = '#101012', UNREAD = '#A3A8AD', SOFT = '#3F464D';
// How wide the page stands alone and beside the sheet, its edge, where the passage is held and how much of a long one is
// seen at once. Small print comes nearer until its letters have `letters` pixels or its text fills the place.
const PAGE = {alone: 1030, beside: 850, edge: 25, top: 84, middle: 500, tallest: 700, letters: 27};
// The face beside the sheet: where it stands, how much of the height a head takes, and the strongest enlargement.
const FACE = {at: [SPLIT / 2, 390], tall: 0.36, nearest: 1.7};
// Captions of another channel go out of the picture by enlarging it up to this; what still shows is hidden.
const OUT_OF_SIGHT = 1.6;

const ramp = (t, a, b, easing = LAND) =>
  interpolate(t, [a, Math.max(b, a + 0.01)], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing});
const mix = (from, to, share) => from + (to - from) * share;
const zoomed = (from, to, share) => Math.exp(mix(Math.log(from), Math.log(to), share));
const clamp = (value, low, high) => Math.min(high, Math.max(low, value));

const isLight = (colour) => {
  const [r, g, b] = (colour.match(/[\d.]+/g) || [255, 255, 255]).map(Number);
  return r * 0.3 + g * 0.59 + b * 0.11 > 127;
};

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

// A short word or a number does not stand alone at the end of a row.
const clings = (word) => /\d$/.test(word.t) || word.t.replace(/[^\p{L}]/gu, '').length <= 3;
const wide = (words, size, family) => measure(words.map((word) => word.t).join(' '), size, 600, family);
// The fewest rows that fit, broken where the rows come out most alike.
const breakRows = (words, size, family) => {
  const best = [{cost: 0, count: 0, at: 0}];
  for (let end = 1; end <= words.length; end += 1) {
    for (let at = end - 1; at >= 0; at -= 1) {
      const used = wide(words.slice(at, end), size, family);
      if (used > SHEET.w_text && end - at > 1) break;
      const slack = Math.max(0, SHEET.w_text - used) / SHEET.w_text, last = end === words.length;
      const cost = best[at].cost + (used > SHEET.w_text ? 100 : slack * slack * (last ? 0.45 : 1)) + (!last && clings(words[end - 1]) ? 0.16 : 0);
      const count = best[at].count + 1;
      if (!best[end] || count < best[end].count || (count === best[end].count && cost < best[end].cost)) best[end] = {cost, count, at};
    }
  }
  const rows = [];
  for (let end = words.length; end > 0; end = best[end].at) rows.unshift(words.slice(best[end].at, end));
  return rows;
};
// The whole quotation as large as the sheet allows, so that a short one does not leave it empty.
const setText = (words, family) => {
  for (let size = SHEET.largest; size >= SHEET.smallest; size -= 2) {
    const rows = breakRows(words, size, family);
    if (rows.length * size * SHEET.leading <= SHEET.tall && rows.every((row) => wide(row, size, family) <= SHEET.w_text + 1)) return {rows, size};
  }
  return {rows: breakRows(words, SHEET.smallest, family), size: SHEET.smallest};
};

const Word = ({row, i, t, accent}) => {
  const word = row[i], space = i < row.length - 1 ? ' ' : '';
  const joins = (n) => row[n] && word.key && row[n].key === word.key;
  const box = word.main ? {top: '3%', bottom: '3%'} : {top: '90%', bottom: '5%'};
  return (
    <span style={{position: 'relative', color: interpolateColors(t, [word.a, word.a + 0.16], [UNREAD, INK])}}>
      {word.key ? <span style={{position: 'absolute', left: joins(i - 1) ? -1 : -6, right: joins(i + 1) ? -1 : space ? '0.18em' : -6, ...box, background: accent, clipPath: `inset(0 ${(1 - ramp(t, word.a, word.b, Easing.linear)) * 100}% 0 0)`}} /> : null}
      <span style={{position: 'relative'}}>{word.t + space}</span>
    </span>
  );
};

// A line of the captions that becomes smaller when it is longer than the sheet.
const Fitted = ({text, size, weight, family, style}) => {
  const fits = Math.min(size, (size * SHEET.w_text) / Math.max(1, measure(text, size, weight, family)));
  return <div style={{fontFamily: family, fontWeight: weight, fontSize: fits, lineHeight: `${size * 1.28}px`, whiteSpace: 'nowrap', ...style}}>{text}</div>;
};

const Sheet = ({words, labels, t, colors, title, body}) => {
  const {rows, size} = React.useMemo(() => setText(words, body), [words, body]);
  const foot = [labels.link, labels.translated].filter(Boolean).join(' · ');
  return (
    <div style={{position: 'absolute', inset: 0, background: colors.text, color: INK}}>
      <div style={{position: 'absolute', left: SHEET.left, top: 76}}>
        <Fitted text={labels.date.join(' ')} size={76} weight={600} family={title} />
        <Fitted text={labels.name} size={34} weight={600} family={body} style={{marginTop: 10}} />
        <Fitted text={labels.role} size={28} weight={400} family={body} style={{color: SOFT}} />
      </div>
      <div style={{position: 'absolute', left: SHEET.left, top: 296, width: SHEET.w_text, height: 3, background: INK}} />
      <div style={{position: 'absolute', left: SHEET.left, top: SHEET.top + 14, font: `600 ${size}px/${size * SHEET.leading}px "${body}"`, whiteSpace: 'pre', letterSpacing: size > 70 ? '-0.02em' : 0}}>
        {rows.map((row, i) => <div key={i} style={{height: size * SHEET.leading}}>{row.map((_word, n) => <Word key={n} row={row} i={n} t={t} accent={colors.accent} />)}</div>)}
      </div>
      <div style={{position: 'absolute', left: SHEET.left, bottom: 62}}>
        <Fitted text={labels.place} size={26} weight={400} family={body} />
        <Fitted text={foot} size={26} weight={400} family={body} style={{color: SOFT}} />
      </div>
    </div>
  );
};

const Recording = ({video, seconds, t, k, width, colors}) => {
  const {covered, above, faces} = video, free = 1 - covered - above;
  const [x, y, tall] = faces.reduce((now, shot) => (shot.from <= t + 0.01 ? shot : now)).at;
  const alone = clamp(1 / free, 1.02, OUT_OF_SIGHT);
  const near = Math.max(alone, Math.min(FACE.tall / tall, FACE.nearest));
  const zoom = zoomed(alone, near, k) * (1 + (0.03 * t) / seconds), w = WIDE * zoom, h = HIGH * zoom;
  const left = clamp(mix(x * WIDE, FACE.at[0], k) - x * w, width - w, 0);
  const highest = -above * h, lowest = HIGH - (1 - covered) * h;
  const top = clamp(mix(y * HIGH, FACE.at[1], k) - y * h, Math.max(HIGH - h, Math.min(highest, lowest)), highest);
  const foot = Math.max(0, 1 - (top + (1 - covered) * h) / HIGH) * 100;
  return (
    <>
      <OffthreadVideo muted src={staticFile(video.src)} style={{position: 'absolute', left, top, width: w, height: h, maxWidth: 'none', objectFit: 'cover'}} />
      {foot > 0.2 ? <AbsoluteFill style={{background: `linear-gradient(to top, ${colors.background} ${foot}%, ${colors.background}d9 ${foot + 4}%, ${colors.background}00 ${foot + 20}%)`}} /> : null}
    </>
  );
};

const Page = ({page, backdrop, t, k, width, first, last, colors}) => {
  const {images, shapes, rows, column, paper, stressed} = page;
  const left = Math.min(...shapes.map((shape) => shape.x)), right = Math.max(...shapes.map((shape) => shape.x + shape.w));
  const from = rows[0].y, to = Math.max(...rows.map((row) => row.y + row.h));
  const near = Math.max(PAGE.beside / (right - left), Math.min(PAGE.letters / page.size, PAGE.beside / (column[1] - column[0])));
  const zoom = zoomed(PAGE.alone / (right - left), near, k) * (1 + 0.0012 * t);
  // A passage taller than the picture is followed down with the voice.
  const slack = Math.max(0, (to - from) * zoom - PAGE.tallest) / 2, follow = ramp(t, first + 1, last, Easing.linear);
  const held = Math.min(PAGE.top, PAGE.middle - ((from + to) / 2) * zoom + mix(slack, -slack, follow));
  const fits = (right - left) * zoom <= width - 2 * PAGE.edge;
  const x = fits ? width / 2 - ((left + right) / 2) * zoom : clamp(width / 2 - ((column[0] + column[1]) / 2) * zoom, width - PAGE.edge - right * zoom, PAGE.edge - left * zoom);
  const y = mix(PAGE.top, held, k) + (1 - ramp(t, -0.25, 0.75)) * 240;
  const holds = shapes.reduce((found, shape) => (shape.y <= from && shape.w >= right - left - 80 ? shape : found), shapes[shapes.length - 1]);
  const veil = ramp(t, first - 0.7, first, TRAVEL) * 0.68, marker = isLight(paper) ? 'multiply' : 'screen';
  return (
    <>
      {backdrop ? (
        <OffthreadVideo muted src={staticFile(backdrop.src)} style={{position: 'absolute', width: `${backdrop.zoom * 100}%`, height: `${backdrop.zoom * 100}%`, left: `${backdrop.x}%`, top: `${backdrop.y}%`, maxWidth: 'none', objectFit: 'cover', filter: 'saturate(.5)'}} />
      ) : null}
      <div style={{position: 'absolute', left: 0, top: 0, width: WIDE, height: HIGH, background: colors.background, opacity: backdrop ? mix(0.3, 0.86, ramp(t, 0, 0.9, TRAVEL)) : 1}} />
      <div style={{position: 'absolute', left: x, top: y, transform: `scale(${zoom})`, transformOrigin: '0 0', filter: 'brightness(.955)'}}>
        {shapes.map((shape, i) => {
          const image = images[shape.image];
          const picture = (dx, dy) => <Img src={staticFile(image.src)} style={{position: 'absolute', left: image.x - dx, top: image.y - dy, width: image.w, height: image.h, maxWidth: 'none'}} />;
          return (
            <div key={i} style={{position: 'absolute', left: shape.x, top: shape.y, width: shape.w, height: shape.h, borderRadius: shape.r, overflow: 'hidden', background: '#fff'}}>
              {picture(shape.x, shape.y)}
              {shape === holds ? (
                <>
                  <div style={{position: 'absolute', left: 0, right: 0, top: Math.max(0, page.fades_from - shape.y), bottom: 0, background: paper, opacity: veil}} />
                  {rows.map((row, n) => (
                    <div key={n} style={{position: 'absolute', left: row.x - 1 - shape.x, top: row.y - shape.y, width: row.w + 2, height: row.h, overflow: 'hidden'}}>{picture(row.x - 1, row.y)}</div>
                  ))}
                  {stressed.flatMap(({a, b, rows: lines}, n) => {
                    const painted = ramp(t, a, b, Easing.linear) * lines.reduce((sum, line) => sum + line.w, 0);
                    return lines.map((line, m) => {
                      const before = lines.slice(0, m).reduce((sum, one) => sum + one.w, 0);
                      return <div key={`${n}-${m}`} style={{position: 'absolute', left: line.x - 2 - shape.x, top: line.y - shape.y, width: (line.w + 4) * clamp((painted - before) / line.w, 0, 1), height: line.h, background: colors.accent, mixBlendMode: marker}} />;
                    });
                  })}
                </>
              ) : null}
            </div>
          );
        })}
      </div>
    </>
  );
};

export const AuthorScene = ({scene, style}) => {
  const {fps} = useVideoConfig();
  const t = useCurrentFrame() / fps;
  const colors = {background: '#16181b', accent: '#e0a030', text: '#f0efec', ...style?.colors};
  const title = style?.fonts?.[0]?.family || 'IBM Plex Sans';
  const body = style?.fonts?.[1]?.family || title;
  const {seconds, opens, words, labels, video, page, backdrop} = scene.data;
  if (!useFaces(`${title}|${body}`)) return null;

  const k = ramp(t, opens, opens + SLIDE_S, TRAVEL), width = mix(WIDE, SPLIT, k);
  return (
    <AbsoluteFill style={{background: colors.background}}>
      <div style={{position: 'absolute', left: 0, top: 0, width: Math.ceil(width) + 1, height: HIGH, overflow: 'hidden'}}>
        {video ? <Recording {...{video, seconds, t, k, width, colors}} /> : <Page {...{page, backdrop, t, k, width, colors}} first={words[0].a} last={words[words.length - 1].a} />}
      </div>
      {k > 0 ? <div style={{position: 'absolute', left: width, top: 0, width: SHEET.w, height: HIGH}}><Sheet {...{words, labels, t, colors, title, body}} /></div> : null}
    </AbsoluteFill>
  );
};
