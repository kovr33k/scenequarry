import {cancelRender, continueRender, delayRender, staticFile} from "remotion";

const handle = delayRender("timeline-local-fonts");
const load = async () => {
  try {
    const faces = await Promise.all([400, 700].map(async (weight) => {
      const face = new FontFace("IBM Plex Sans", `url(${staticFile("fonts/ibm-plex-sans-latin-" + weight + "-normal.woff")}) format("woff")`, {weight: String(weight)});
      return face.load();
    }));
    faces.forEach((face) => document.fonts.add(face));
    // Cyrillic files are frozen only for Cyrillic screen text; their absence is not an error.
    const cyrillic = await Promise.allSettled([400, 700].map((weight) => new FontFace("IBM Plex Sans", `url(${staticFile("fonts/ibm-plex-sans-cyrillic-" + weight + "-normal.woff")}) format("woff")`, {weight: String(weight), unicodeRange: "U+0400-045F, U+0490-0491, U+04B0-04B1, U+2116"}).load()));
    cyrillic.filter((result) => result.status === "fulfilled").forEach((result) => document.fonts.add(result.value));
    continueRender(handle);
  } catch (error) {
    cancelRender(error);
  }
};
load();
