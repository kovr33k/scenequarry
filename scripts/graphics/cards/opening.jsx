import {geoInterpolate, geoMercator, geoPath} from 'd3';
import React from 'react';
import {AbsoluteFill, Easing, Img, OffthreadVideo, continueRender, delayRender, interpolate, random, staticFile, useCurrentFrame, useVideoConfig} from 'remotion';
import {feature, mesh} from 'topojson-client';
import atlas10 from 'world-atlas/countries-10m.json';
import atlas50 from 'world-atlas/countries-50m.json';

// The opening of a chapter. It begins with the last picture of the old chapter as it stands on the screen and ends with
// the first picture of the new one, full and still: there the voice begins and the picture goes on.
// scene.data: {seconds, number, label, title, last: {src, zoom, focus}, next: {src, zoom, focus}} and either {before,
// after}, the loudness of the voice on both sides of the silence with PER_S values for a second, or {map}. `zoom` and
// `focus` hide captions of others while the picture is small. Without `map` the last picture is a frame of a film, which
// runs on to the splice with the title. With `map` it shrinks into its place and a dot flies to the next country:
// {from, to, low, go_s, land_s, looks: [{at, size, from_s}], lit: [{ids, from_s, until_s}], outline: {id, from_s,
// until_s}, names: [{rows, at, size, light, from_s, until_s}], chapter: {bottom, from_s, until_s}}. Places are
// [longitude, latitude], sizes of `looks` and `low` are pixels for a degree at the equator.
const LAND = Easing.bezier(0.16, 1, 0.3, 1), LEAVE = Easing.bezier(0.6, 0, 0.9, 0.35);
const TRAVEL = Easing.bezier(0.65, 0, 0.35, 1), ROLL = Easing.bezier(0.55, 0, 0.14, 1);
const [WIDE, HIGH] = [1920, 1080];
// The film: its picture, the distance from one to the next, its holes, and how many pictures run past.
const PIC = {w: 1200, h: 675, x: 372}, PITCH = 1040, HOLE = {w: 124, h: 88, r: 22, x: [92, 1704]}, RUN = 8;
const NEAR = WIDE / PIC.w, MIDDLE = PIC.x + PIC.w / 2, PER_S = 1000, PICTURE_S = 0.5;
// Wear of a real print: hairlines that stay in place while the film runs, and specks that travel with it.
const SCRATCHES = [[431, 1.2, 0.2], [1288, 1, 0.16], [1297, 1, 0.1], [1589, 1.4, 0.14]];
const SPECKS = Array.from({length: 70}, (_, i) => [random(`k${i}`) * (RUN + 3) - 1, 230 + random(`x${i}`) * 1450, 1.6 + random(`r${i}`) * 2, 1 + random(`l${i}`) * 15, random(`a${i}`) * 6.28]);

const ramp = (t, a, b, easing = Easing.linear) =>
  interpolate(t, [a, Math.max(b, a + 0.01)], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing});
const mix = (from, to, share) => from + (to - from) * share;
const zoomed = (from, to, share) => Math.exp(mix(Math.log(from), Math.log(to), share));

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

// Words as a picture twice as large, because type that moves by parts of a pixel trembles. A line longer than `widest`
// becomes smaller.
const Words = ({text, size, family, color, widest = 1e4, spacing = 0}) => {
  const {src, w, h} = React.useMemo(() => {
    const canvas = document.createElement('canvas'), pen = canvas.getContext('2d');
    const face = (px) => {
      pen.font = `600 ${px}px "${family}"`;
      pen.letterSpacing = `${spacing * px}px`;
    };
    face(200);
    const long = pen.measureText(text).width / 200 - spacing, fits = Math.min(size, widest / long);
    canvas.width = Math.ceil(long * fits * 2) + 8;
    canvas.height = Math.ceil(fits * 2.8);
    face(fits * 2);
    pen.fillStyle = color;
    pen.fillText(text, 4, fits * 2.12);
    return {src: canvas.toDataURL(), w: canvas.width / 2, h: canvas.height / 2};
  }, [text, size, family, color, widest, spacing]);
  return <Img src={src} style={{display: 'block', width: w, height: h, maxWidth: 'none'}} />;
};

// A picture on the full screen, enlarged around the point that matters.
const Picture = ({of: {src, focus = [0.5, 0.5]}, zoom}) => {
  const style = {position: 'absolute', left: 0, top: 0, width: WIDE, height: HIGH, maxWidth: 'none', transform: `scale(${zoom})`, transformOrigin: `${focus[0] * 100}% ${focus[1] * 100}%`};
  return /\.mp4$/.test(src) ? <OffthreadVideo muted src={staticFile(src)} style={style} /> : <Img src={staticFile(src)} style={style} />;
};

const Film = ({t, end, data, colors, title: family, body}) => {
  const {number, label, title, last, next, before, after} = data;
  const GO = 0.12, STOP = 1.45, ON = end - 0.82;
  const place = (at) => mix((RUN + 0.5) * ramp(at, GO, STOP, ROLL) + 0.011 * Math.max(0, at - STOP + 0.2), RUN + 1, ramp(at, ON, end, TRAVEL));
  const back = ramp(t, 0, 0.6, TRAVEL), enter = ramp(t, ON, end, TRAVEL), zoom = zoomed(zoomed(NEAR, 1, back), NEAR, enter), pos = place(t);
  const smear = (Math.abs(place(t + 1 / 60) - place(t - 1 / 60)) * PITCH * 0.55) / 3.46, held = ramp(t, STOP - 0.45, STOP + 0.1);
  const near = Math.min(1, Math.max(0, (zoom - 1) / (NEAR - 1))), y = (k) => HIGH / 2 + (k - pos) * PITCH;
  const inOld = zoomed(1, last.zoom || 1, back), inNew = zoomed(next.zoom || 1, 1, enter) * (1 + 0.05 * (1 - ramp(t, STOP - 0.5, end)));
  const pictures = [], holes = [], wave = [];
  for (let k = Math.max(0, Math.floor(pos - 1.6)); k <= Math.ceil(pos + 1.6); k += 1) pictures.push(k);
  for (let j = Math.floor((pos - 1.7) * 4); j <= (pos + 1.7) * 4; j += 1) holes.push(y(j / 4 + 0.125));
  // The sound track beside the pictures is the voice itself: the old chapter ends before the splice, the new one begins after it.
  const loud = (k) => {
    const s = (k < RUN + 0.5 ? k - RUN - 0.3 : k - RUN - 0.64) * PICTURE_S;
    return (k < RUN + 0.5 ? before[before.length + Math.round(s * PER_S)] : after[Math.round(s * PER_S)]) || 0;
  };
  for (let i = Math.floor((pos - 0.85) * 640); i <= (pos + 0.85) * 640; i += 1) wave.push([y(i / 640), 1.5 + 34 * loud(i / 640)]);
  const track = `M${wave.map(([at, w]) => `${294 - w},${at}`).join('L')}L${[...wave].reverse().map(([at, w]) => `${294 + w},${at}`).join('L')}Z`;
  return (
    <AbsoluteFill style={{background: colors.black, overflow: 'hidden'}}>
      <svg width={0} height={0} style={{position: 'absolute'}}><filter id="smear" x="0" y="-80%" width="100%" height="260%" colorInterpolationFilters="sRGB"><feGaussianBlur stdDeviation={`0 ${smear}`} /></filter></svg>
      <div style={{position: 'absolute', inset: 0, filter: smear > 0.7 ? 'url(#smear)' : undefined}}>
        <div style={{position: 'absolute', inset: 0, transform: `scale(${zoom}) translateX(${WIDE / 2 - MIDDLE}px)`, transformOrigin: '50% 50%'}}>
          <svg width={WIDE} height={HIGH} style={{position: 'absolute', overflow: 'visible'}}>
            {holes.map((at, i) => HOLE.x.map((x) => <rect key={`${i}${x}`} x={x} y={at - HOLE.h / 2} width={HOLE.w} height={HOLE.h} rx={HOLE.r} fill={colors.paper} />))}
            <path d={track} fill={colors.secondary} />
          </svg>
          {pictures.map((k) => {
            const old = k <= RUN, light = old ? mix(1, 0.34, held) : mix(0.8, 1, enter);
            return (
              <div key={k} style={{position: 'absolute', left: PIC.x, top: y(k) - PIC.h / 2, width: PIC.w, height: PIC.h, overflow: 'hidden', borderRadius: mix(16, 0, near), filter: light < 1 ? `grayscale(${old ? 0.5 * held : 0}) brightness(${light})` : undefined}}>
                <div style={{position: 'absolute', left: 0, top: 0, width: WIDE, height: HIGH, transform: `scale(${1 / NEAR})`, transformOrigin: '0 0'}}>
                  <Picture of={old ? last : next} zoom={old ? inOld : inNew} />
                </div>
              </div>
            );
          })}
          <svg width={WIDE} height={HIGH} style={{position: 'absolute', overflow: 'visible', opacity: 1 - enter}}>
            {SCRATCHES.map(([x, w, o], i) => <path key={i} d={`M${x},-700C${x + 3},-200 ${x - 2},400 ${x + 2},1800`} stroke={colors.text} strokeWidth={w} strokeOpacity={o * back} fill="none" />)}
            {SPECKS.map(([k, x, r, l, a], i) => (Math.abs(k - pos) < 1 ? <path key={i} d={`M${x},${y(k)}l${l * Math.cos(a)},${l * Math.sin(a)}`} stroke={colors.text} strokeWidth={r} strokeOpacity={0.3 * back} strokeLinecap="round" /> : null))}
          </svg>
          {pictures.map((k) => (
            <div key={`n${k}`} style={{position: 'absolute', left: 1588, width: 100, top: y(k) + (k <= RUN ? PIC.h / 2 - 162 : 78 - PIC.h / 2), display: 'flex', justifyContent: 'center'}}>
              <Words text={String(k <= RUN ? number - 1 : number)} size={60} family={family} color={k <= RUN ? colors.secondary : colors.accent} />
            </div>
          ))}
          <div style={{position: 'absolute', left: PIC.x, top: y(RUN + 0.5) - 180, width: PIC.w, height: 360, display: 'flex', flexDirection: 'column', justifyContent: 'center', alignItems: 'center'}}>
            <Words text={`${label} ${number}`.trim()} size={36} family={body} color={colors.accent} spacing={0.25} />
            <Words text={title} size={168} widest={PIC.w} family={family} color={colors.text} />
          </div>
        </div>
      </div>
    </AbsoluteFill>
  );
};

// ---------- The map ----------

// Natural Earth draws Crimea as Russia: here it goes back to Ukraine, and the line across its isthmus disappears.
const inCrimea = ([x, y]) => x > 32.3 && x < 36.75 && y > 44.2 && y < 46.25;
const middleOf = (ring) => ring.reduce(([x, y], p) => [x + p[0] / ring.length, y + p[1] / ring.length], [0, 0]);
const parts = (f) => (f.geometry.type === 'Polygon' ? [f.geometry.coordinates] : f.geometry.coordinates);
const prepared = (atlas) => {
  const list = feature(atlas, atlas.objects.countries).features, by = (id) => list.find((f) => f.id === id);
  const russia = parts(by('643')), crimea = russia.filter((p) => inCrimea(middleOf(p[0])));
  if (!crimea.length) throw new Error('Crimea is not found in the atlas');
  by('643').geometry = {type: 'MultiPolygon', coordinates: russia.filter((p) => !crimea.includes(p))};
  by('804').geometry = {type: 'MultiPolygon', coordinates: [...parts(by('804')), ...crimea]};
  const lines = mesh(atlas, atlas.objects.countries, (a, b) => a !== b);
  return {list, by, borders: {type: 'MultiLineString', coordinates: lines.coordinates.filter((line) => !line.every(inCrimea))}};
};
const known = {};
const atlasOf = (fine) => (known[fine] ??= prepared(fine ? atlas10 : atlas50));

// The world is drawn once with UNIT pixels for a degree; the camera moves over it. Near the landing the coast is finer.
const UNIT = 20, REACH = [24 * UNIT, 14.5 * UNIT];
const inside = (f, [x0, y0, x1, y1]) => {
  const near = parts(f).filter((p) => p[0].some(([x, y]) => x > x0 && x < x1 && y > y0 && y < y1));
  return near.length ? {type: 'MultiPolygon', coordinates: near} : null;
};
const useLand = (map) =>
  React.useMemo(() => {
    const flat = () => geoMercator().center([(map.from[0] + map.to[0]) / 2, 45]).scale((UNIT * 180) / Math.PI).translate([0, 0]).precision(0.2);
    const world = flat(), [x, y] = world(map.looks[1].at), rect = [[x - REACH[0], y - REACH[1]], [x + REACH[0], y + REACH[1]]];
    const [west, north] = world.invert(rect[0]), [east, south] = world.invert(rect[1]), sides = [map.from[0], map.to[0]];
    const draw = (fine, box, path) => {
      const {list, borders} = atlasOf(fine);
      return {shapes: list.map((f) => [f.id, inside(f, box)]).filter(([, land]) => land).map(([id, land]) => [id, path(land)]), borders: path(borders)};
    };
    return {
      world, rect,
      far: draw(false, [Math.min(...sides) - 75, -40, Math.max(...sides) + 75, 82], geoPath(world)),
      near: draw(true, [west, south, east, north], geoPath(flat().clipExtent(rect))),
    };
  }, [map]);

const thin = (points, gap) => points.reduce((out, p) => (!out.length || Math.hypot(p[0] - out[out.length - 1][0], p[1] - out[out.length - 1][1]) > gap ? [...out, p] : out), []);
const coastOf = (id, world) => thin(parts(atlasOf(true).by(id)).map((p) => p[0]).sort((a, b) => b.length - a.length)[0].map((p) => world(p)), 0.25);
// The first `share` of a line.
const begun = (points, share) => {
  const steps = points.slice(1).map((p, i) => Math.hypot(p[0] - points[i][0], p[1] - points[i][1])), out = [points[0]];
  let left = steps.reduce((sum, s) => sum + s, 0) * share;
  for (let i = 0; i < steps.length && left > 0; i += 1) {
    const k = Math.min(1, left / (steps[i] || 1e-6));
    out.push([mix(points[i][0], points[i + 1][0], k), mix(points[i][1], points[i + 1][1], k)]);
    left -= steps[i];
  }
  return out;
};
const line = (points) => `M${points.map((p) => `${p[0].toFixed(1)},${p[1].toFixed(1)}`).join('L')}`;
const tone = (k) => `rgb(${[[75, 207], [78, 195], [77, 170]].map(([dark, lit]) => Math.round(mix(dark, lit, k))).join(',')})`;

// One line that rises from under its lower edge and leaves through the upper one.
const Rise = ({t, from, until, high, children}) => (
  <div style={{overflow: 'hidden', height: high}}>
    <div style={{transform: `translateY(${((1 - ramp(t, from, from + 0.65, LAND)) - ramp(t, until, until + 0.26, LEAVE)) * high}px)`, display: 'flex', justifyContent: 'center'}}>{children}</div>
  </div>
);
const Name = ({t, name, at, family, colors}) => {
  const {rows, size, light, from_s: from, until_s: until} = name, high = size * 1.4, step = size * 1.14;
  if (t < from || t > until + 0.3) return null;
  return (
    <div style={{position: 'absolute', left: at[0] - 700, top: at[1] - (high + step * (rows.length - 1)) / 2, width: 1400}}>
      {rows.map((row, i) => (
        <div key={row} style={{marginTop: i ? step - high : 0}}>
          <Rise t={t} from={from + i * 0.08} until={until} high={high}><Words text={row} size={size} family={family} color={light ? colors.text : colors.black} /></Rise>
        </div>
      ))}
    </div>
  );
};

const Flight = ({t, end, data, colors, title: family, body}) => {
  const {number, label, last, next, map} = data, land = useLand(map), {world} = land;
  const arc = React.useMemo(() => geoInterpolate(map.from, map.to), [map]);
  const coast = React.useMemo(() => (map.outline ? coastOf(map.outline.id, world) : []), [map, world]);
  const [first, over, aside = over] = map.looks, {go_s: GO, land_s: DOWN} = map, half = (GO + DOWN) / 2, OPEN = end - 0.35;
  const s = ramp(t, GO, DOWN, TRAVEL), glide = aside === over ? 0 : ramp(t, aside.from_s, aside.from_s + 1, TRAVEL), near = ramp(t, OPEN - 0.9, end, TRAVEL);
  const [a, b, here] = [world(map.from), world(map.to), world(arc(s))], [l0, l1, l2] = [first, over, aside].map((look) => world(look.at));
  const out = ramp(t, 0, half + 0.25, TRAVEL), back = ramp(t, half - 0.2, DOWN + 0.4, TRAVEL), size = zoomed(over.size, aside.size, glide);
  // The camera goes up and down again on its way; the arc of the flight pulls it along.
  const zoom = (Math.exp(Math.log(first.size) + out * Math.log(map.low / first.size) + back * Math.log(size / map.low)) * (1 + 0.006 * t) * zoomed(1, 2.4, near)) / UNIT;
  const [cx, cy] = [0, 1].map((i) => mix(mix(l0[i], mix(l1[i], l2[i], glide), s) + 0.5 * (here[i] - mix(a[i], b[i], s)), b[i], near));
  const put = ([x, y]) => [WIDE / 2 + (x - cx) * zoom, HIGH / 2 + (y - cy) * zoom], dot = put(here), home = put(a);
  const [[x0, y0], [x1, y1]] = land.rect, whole = cx - WIDE / 2 / zoom > x0 && cx + WIDE / 2 / zoom < x1 && cy - HIGH / 2 / zoom > y0 && cy + HIGH / 2 / zoom < y1, shown = whole ? land.near : land.far;
  const shrink = ramp(t, 0, 0.85, TRAVEL), open = ramp(t, OPEN - 0.55, end, TRAVEL);
  const lit = (id) => Math.max(0, ...map.lit.filter((row) => row.ids.includes(id)).map((row) => (row.from_s === undefined ? 1 : ramp(t, row.from_s, row.from_s + 0.6, TRAVEL)) * (row.until_s === undefined ? 1 : 1 - ramp(t, row.until_s, row.until_s + 0.7, TRAVEL))));
  // A picture between the dot and the full screen.
  const opened = (k, picture, zoom) => {
    const w = zoomed(24, WIDE, k), h = zoomed(24, HIGH, k), x = mix(dot[0], WIDE / 2, k), y = mix(dot[1], HIGH / 2, k), scale = Math.max(w / WIDE, h / HIGH);
    return (
      <div style={{position: 'absolute', left: x - w / 2, top: y - h / 2, width: w, height: h, overflow: 'hidden', borderRadius: mix(12, 0, k), boxShadow: `0 0 0 ${mix(5, 0, ramp(k, 0.55, 0.95))}px ${colors.accent}`}}>
        <div style={{position: 'absolute', left: (w - WIDE * scale) / 2, top: (h - HIGH * scale) / 2, width: WIDE, height: HIGH, transform: `scale(${scale})`, transformOrigin: '0 0'}}><Picture of={picture} zoom={zoom} /></div>
      </div>
    );
  };
  const tail = ramp(t, DOWN - 0.35, DOWN + 0.4, TRAVEL), flies = s > 0 && tail < 1, {outline, chapter} = map;
  const drawn = outline ? ramp(t, outline.from_s, outline.from_s + 0.7, TRAVEL) : 0;
  return (
    <AbsoluteFill style={{background: colors.background, overflow: 'hidden'}}>
      <svg width={WIDE} height={HIGH} style={{position: 'absolute'}}>
        <g transform={`translate(${WIDE / 2 - cx * zoom} ${HIGH / 2 - cy * zoom}) scale(${zoom})`}>
          {shown.shapes.map(([id, path], i) => <path key={i} d={path} fill={tone(lit(id))} />)}
          <path d={shown.borders} fill="none" stroke={colors.background} strokeWidth={2.4} vectorEffect="non-scaling-stroke" />
        </g>
        {drawn > 0 ? <path d={line(begun(coast.map(put), drawn))} fill="none" stroke={colors.accent} strokeWidth={9} strokeLinejoin="round" strokeLinecap="round" strokeOpacity={1 - ramp(t, outline.until_s, outline.until_s + 0.35)} /> : null}
        {flies ? <circle cx={home[0]} cy={home[1]} r={9} fill={colors.background} stroke={colors.accent} strokeWidth={4} /> : null}
        {flies ? <path d={line(Array.from({length: 73}, (_, i) => put(world(arc(mix(tail, s, i / 72))))))} fill="none" stroke={colors.accent} strokeWidth={5} strokeLinecap="round" /> : null}
      </svg>
      {map.names.map((name) => <Name key={name.rows.join()} {...{t, name, family, colors}} at={put(world(name.at))} />)}
      <div style={{position: 'absolute', left: 96, bottom: chapter.bottom ?? 58}}>
        {t < chapter.from_s ? null : <Rise t={t} from={chapter.from_s} until={chapter.until_s} high={60}><Words text={`${label} ${number}`.trim()} size={40} family={body} color={colors.accent} spacing={0.25} /></Rise>}
      </div>
      {shrink >= 1 && open <= 0 ? <div style={{position: 'absolute', left: dot[0] - 14, top: dot[1] - 14, width: 28, height: 28, borderRadius: 14, background: colors.accent, boxShadow: `0 0 0 5px ${colors.black}`}} /> : null}
      {shrink < 1 ? opened(1 - shrink, last, zoomed(1, last.zoom || 1, shrink)) : null}
      {open > 0 ? opened(open, next, zoomed(next.zoom || 1, 1, open) * (1 + 0.05 * (1 - open))) : null}
    </AbsoluteFill>
  );
};

export const AuthorScene = ({scene, style}) => {
  const {fps} = useVideoConfig(), t = useCurrentFrame() / fps;
  const colors = {background: '#24282d', black: '#101012', text: '#f0efec', accent: '#e0a030', paper: '#cfc3aa', secondary: '#939ba2', ...style?.colors};
  const title = style?.fonts?.[0]?.family || 'IBM Plex Sans', body = style?.fonts?.[1]?.family || title, {data} = scene;
  if (!useFaces(`${title}|${body}`)) return null;
  const Opening = data.map ? Flight : Film;
  return <Opening {...{t, data, colors, title, body}} end={data.seconds - 1 / fps} />;
};
