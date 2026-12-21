import {useState} from "react";
import {cancelRender, continueRender, delayRender, staticFile} from "remotion";

export function loadFaces(fonts) {
  if (!fonts?.length) return;
  const handle = delayRender("local-fonts");
  Promise.all(fonts.map(async ({family, src, weight, style}) =>
    new FontFace(family, `url("${staticFile(src)}")`, {weight: String(weight), style}).load()
  )).then(faces => {
    faces.forEach(face => document.fonts.add(face));
    continueRender(handle);
  }).catch(cancelRender);
}

export function StyleFonts({fonts}) {
  useState(() => loadFaces(fonts));
  return null;
}

loadFaces([400, 700].map(weight => ({
  family: "IBM Plex Sans", weight, style: "normal",
  src: "fonts/ibm-plex-sans-latin-" + weight + "-normal.woff",
})));
