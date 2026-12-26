"""What the models find out about a quotation: its captions, its original page and the translation.

Every answer is checked by code. The stressed words have to be words of the quotation, the passage
has to stand on the captured page, and the quotation inside the translated page has to be word for
word what the voice reads. A wrong answer is asked for once more and then left out.
"""

import json
import re
import unicodedata
from argparse import Namespace
from pathlib import Path

from . import page_capture
from .codex_agent import FLAG, INTEGER, TEXT, array, ask, obj
from .http import ProviderError
from .visuals_export import _tokens

PAGES_TRIED = 3
SOURCE_CHARS = 2500
PAGE_CHARS = 90000
DATE_LINES = 2
DATE_CHARS = 17
SHORT_QUOTE = 12
MARKED = re.compile(r"⟦(.*?)⟧", re.DOTALL)

LABELS_PROMPT = """A documentary shows every quotation at its source: the recording in which the person says it, or the original page on which it was written. For each PLACE below return the words that stand beside it, in the language of the narration, using only what the narration and its SOURCES confirm. For a place said on camera the viewer sees the named recording: date and where are those of that very recording, also when the sources quote the same words from elsewhere; its upload is not earlier than the event.
- place: its id.
- date: when it was said or published, written out in full for the screen, without abbreviations, in one or two lines of up to 16 characters, such as "17 de septiembre" and "de 2022". Month and year when the day is not confirmed.
- name: who said or wrote it, spelled as in the narration, else as its language usually writes the name. For a document its title or the body that adopted it.
- role: the office at that time, up to 60 characters.
- where: where it was said or published, up to 40 characters: the channel, the magazine, the speech and its place. Only letters of the alphabet of the narration.
- keys: the words to stress, each an exact run of consecutive words of QUOTE. First the main thought with main true: the one phrase the viewer should remember, whole but no longer than needed, such as "una amenaza para la existencia de la humanidad" and not the sentence around it; never a detail and never a lone word when the thought is a phrase. Two such phrases only when the thought has two parts, as in a threat: who is threatened, and with what. In a quotation of more than {short} words the main phrases together take at most half of it. Then at most one other word or short phrase with main false.
- pages: addresses from its SOURCES where the original wording can be read, the original publication first: the author's own channel or site, the institution, then a medium that printed it in the original language. No translation when the original is listed. For words said on camera the official transcript or the recording. Empty when nothing fits.

"""
LABELS_SCHEMA = obj(
    places=array(
        obj(
            place=TEXT,
            date=array(TEXT),
            name=TEXT,
            role=TEXT,
            where=TEXT,
            keys=array(obj(words=TEXT, main=FLAG)),
            pages=array(TEXT),
        )
    )
)
FIND_PROMPT = """PAGE is the text of a web page in its own language, one numbered paragraph per line. QUOTE is a passage of a documentary that quotes this page in translation, sometimes shortened. Find the passage of the page that it translates.
- found: false when the page does not contain it.
- begins, ends: the first four and the last four words of that passage, copied exactly from the page.
- translated: the note under the picture in the language of QUOTE, naming the language of the page, such as "Traducción del ruso". Empty when both languages are the same.

"""
FIND_SCHEMA = obj(found=FLAG, begins=TEXT, ends=TEXT, translated=TEXT)
TRANSLATE_PROMPT = """The original page of a quotation stands on screen and turns into {language} while a voice reads the quotation. Translate every paragraph of PAGE; the first and the last may be cut in the middle of a sentence, translate them as they are.
- n: the number of the paragraph.
- text: its translation, about as long as the original. The words of QUOTE must stand in it exactly as the voice reads them, in the same order, each run of them inside ⟦ and ⟧, and nothing else inside those marks. What the page says between them stays outside the marks. Write the words around them so that the whole paragraph reads as one correct text. Do not repeat the quotation without marks.

"""
WORDS_PROMPT = """A documentary shows the very recording in which a person says a quotation, with their own voice under the translator. For each PLACE compare QUOTE, the translated words of the script, with HEARD, the subtitles of the recording in its own language. A machine wrote the subtitles: they hold errors, hesitations and words of other speakers.
- said: true when the quotation translates words that are heard there, also when it shortens them, cuts between them or changes their order. False when the person only expresses a similar opinion in other words, when a wish has become a fact, when the claim is stronger or weaker, or when the words are missing. Such a quotation comes from another occasion, and the film shows its original page instead.

"""
WORDS_SCHEMA = obj(places=array(obj(place=TEXT, said=FLAG)))
CAPTIONS_PROMPT = """Each attached picture shows three frames of ONE recording side by side; the yellow band above them carries its number. Thin lines divide the height of the frames below the band into ten equal parts. Another channel may have laid captions, banners, a ticker, subtitles or its logo over the foot of the frames; the film hides them under its own lines and has to know how high they reach.
- top: where the highest of them begins, in percent of the height of a frame, counted from its upper edge below the band: 90 when they fill the last tenth. Take the highest of the three frames. 100 when nothing was laid over the lower half. Ignore anything in the upper half, and letters that stand in the filmed room, such as a plate on a lectern.

"""
CAPTIONS_SCHEMA = obj(pictures=array(obj(picture=INTEGER, top=INTEGER)))
TRANSLATE_SCHEMA = obj(paragraphs=array(obj(n=INTEGER, text=TEXT)))


def sources(beat, conclusions, index):
    """The dossier's conclusions behind a line, every cited material written as its address."""

    def address(match):
        meta = (index.meta(match.group(1)) if index else None) or {}
        url = re.sub(r"^https://web\.archive\.org/web/\w+/", "", str(meta.get("url") or ""))
        return f" <{url}>" if url.startswith("https://") else ""

    rows = []
    for ident in beat["conclusions"]:
        if ident in conclusions:
            title, body = conclusions[ident]
            rows.append(f"{title}. " + re.sub(r"\[\[material:([^\]]+)\]\]", address, re.sub(r"\s+", " ", body)))
    return "\n  ".join(rows)[:SOURCE_CHARS]


def materials(project, folder=None):
    """The research case's materials, or None when this computer does not have them."""
    from .brief import load_brief
    from .dossier_videos import CASE_RE, MaterialIndex, _research_roots, find_dossier

    source = (load_brief(project).get("source") or {}).get("beats_file")
    try:
        case = CASE_RE.search(find_dossier(None, source).read_text(encoding="utf-8"))
        return MaterialIndex(*_research_roots(Namespace(materials=folder), case and case.group(1)))
    except (ValueError, OSError):
        return None


def _alphabets(text):
    return {unicodedata.name(char, "?").split()[0].lower() for char in text if char.isalpha()} - {
        "feminine",
        "masculine",
    }


def wrong_labels(row, quote):
    """What is wrong with the captions of one quotation, in words the model can act on."""
    said, problems = " ".join(_tokens(quote)), []
    if not 1 <= len([line for line in row["date"] if line.strip()]) <= DATE_LINES:
        problems.append("date needs one or two lines")
    if any(len(line.strip()) > DATE_CHARS or "." in line for line in row["date"]):
        problems.append(f"a line of the date is abbreviated or longer than {DATE_CHARS} characters")
    if not row["name"].strip():
        problems.append("name is empty")
    foreign = _alphabets(" ".join([*row["date"], row["name"], row["role"], row["where"]])) - _alphabets(quote)
    if foreign:
        problems.append("the captions use letters of another alphabet: " + ", ".join(sorted(foreign)))
    problems += [
        f"the key {key['words']!r} is not a run of words of the quotation"
        for key in row["keys"]
        if not _tokens(key["words"]) or " ".join(_tokens(key["words"])) not in said
    ]
    if not any(key["main"] and _tokens(key["words"]) for key in row["keys"]):
        problems.append("no key carries the main thought")
    return problems


def _too_long(row, quote):
    """A thought is stressed only while the rest is not."""
    main, words = sum(len(_tokens(key["words"])) for key in row["keys"] if key["main"]), len(_tokens(quote))
    if words <= SHORT_QUOTE or main <= words / 2:
        return []
    return ["the main keys take more than half of the quotation; choose the phrase that matters most"]


def ask_labels(jobs, options):
    """{place id: captions} for [(place, beat, the recording it is said in or "", sources)]; wrong ones are asked again."""
    text = "\n".join(
        f"PLACE {place['id']} ({'said on camera in: ' + heard if heard else 'written'})\n"
        f"  narration: {beat['text']}\n  QUOTE: {place['card']['big']}\n"
        f"  noted before: {place['card']['label']} | {place['card']['source']}\n  SOURCES: {behind or 'none'}"
        for place, beat, heard, behind in jobs
    )
    quotes, found = {place["id"]: place["card"]["big"] for place, *_rest in jobs}, {}
    known = {place["id"]: behind for place, _beat, _heard, behind in jobs}
    prompt = LABELS_PROMPT.replace("{short}", str(SHORT_QUOTE)) + text + "\n"
    for step in ("quote-labels", "quote-labels-fix"):
        answer, wrong = ask(prompt, LABELS_SCHEMA, step=step, **options), []
        for row in answer["places"]:
            if row["place"] in quotes and row["place"] not in found:
                problems = wrong_labels(row, quotes[row["place"]]) + _too_long(row, quotes[row["place"]])
                if problems:
                    wrong.append(f"{row['place']}: " + "; ".join(problems))
                else:
                    pages = [url for url in row["pages"] if f"<{url}>" in known[row["place"]]]
                    found[row["place"]] = {**row, "pages": pages}
        if not wrong:
            break
        prompt += (
            f"\nYOUR ANSWER\n{json.dumps(answer, ensure_ascii=False)}\n\nCode found these mistakes:\n"
            + "\n".join(wrong)
            + "\nReturn only these places, corrected and complete.\n"
        )
    return found


def ask_words(rows, options):
    """{place id: whether the recording holds the quoted words} for [(place, heard words)]."""
    text = "\n".join(f"PLACE {p['id']}\n  QUOTE: {p['card']['big']}\n  HEARD: {heard}" for p, heard in rows)
    answer = ask(WORDS_PROMPT + text + "\n", WORDS_SCHEMA, step="quote-words", **options)
    asked = {p["id"] for p, _heard in rows}
    return {row["place"]: row["said"] for row in answer["places"] if row["place"] in asked}


def ask_captions(sheets, options):
    """How much of the height captions of others take from the foot of each picture, 0 for none."""
    prompt = CAPTIONS_PROMPT + f"There are {len(sheets)} pictures. Return each once.\n"
    answer = ask(prompt, CAPTIONS_SCHEMA, step="quote-captions", images=sheets, **options)
    tops = {row["picture"]: row["top"] for row in answer["pictures"]}
    return [round(1 - min(100, max(50, tops.get(n, 100))) / 100, 2) for n in range(1, len(sheets) + 1)]


def marked_words(text):
    """[(word, quoted)] of a translated paragraph with its marks taken out."""
    out, at = [], 0
    for match in MARKED.finditer(text):
        out += [(word, False) for word in text[at : match.start()].split()]
        out += [(word, True) for word in match.group(1).split()]
        at = match.end()
    out += [(word, False) for word in text[at:].split()]
    # A closing bracket or a full stop belongs to the word before it, an opening quotation mark to the word after it.
    joined, opening = [], ""
    for word, quote in out:
        if re.fullmatch(r"[«“„(\[¿¡]+", word):
            opening += word
        elif joined and not _tokens(word) and re.fullmatch(r"[.,;:!?…»”)\]]+", word):
            joined[-1] = (joined[-1][0] + word, joined[-1][1])
        else:
            joined.append((opening + word, quote))
            opening = ""
    return joined


def wrong_translation(texts, quote, count):
    """What is wrong with the translated paragraphs; `texts` is {number: text}."""
    problems = [f"paragraph {n} is missing" for n in range(1, count + 1) if not (texts.get(n) or "").strip()]
    said = [t for n in sorted(texts) for word, inside in marked_words(texts[n]) if inside for t in _tokens(word)]
    if said != _tokens(quote):
        problems.append(f"the words inside the marks are {' '.join(said)!r} and must be exactly {quote!r}")
    return problems


def ask_translation(area, quote, language, options):
    """The visible paragraphs in the language of the film, with the read words marked."""
    page = "\n".join(f"{n}. " + " ".join(w[0] for w in para["words"]) for n, para in enumerate(area["paras"], 1))
    prompt = TRANSLATE_PROMPT.replace("{language}", language) + f"QUOTE\n{quote}\n\nPAGE\n{page}\n"
    count, problems = len(area["paras"]), []
    for step in ("quote-translate", "quote-translate-fix"):
        answer = ask(prompt, TRANSLATE_SCHEMA, step=step, **options)
        texts = {row["n"]: row["text"].strip() for row in answer["paragraphs"]}
        problems = wrong_translation(texts, quote, count)
        if not problems:
            return [texts[n] for n in range(1, count + 1)]
        prompt += (
            f"\nYOUR ANSWER\n{json.dumps(answer, ensure_ascii=False)}\n\nCode found these mistakes:\n"
            + "\n".join(problems)
            + "\nReturn all paragraphs again, corrected.\n"
        )
    raise ProviderError("the translation stayed wrong: " + "; ".join(problems))


def saved_page(page):
    """A page that was prepared elsewhere: `page.json`, as the capture tool answers, beside its picture `page.png`."""
    return json.loads((Path(page["saved"]) / "page.json").read_text(encoding="utf-8"))


def _passage(paras, page, quote, options):
    """((first, last word), what the model said) of the quotation on one page, or (None, None)."""
    found = page
    if not page.get("begins"):
        prompt = f"{FIND_PROMPT}QUOTE\n{quote}\n\nPAGE\n{page_capture.text_of(paras)[:PAGE_CHARS]}\n"
        found = ask(prompt, FIND_SCHEMA, step="quote-find", **options)
        if not found["found"]:
            return None, None
    span = page_capture.locate(paras, found["begins"], found["ends"])
    return span, {key: found.get(key) or "" for key in ("begins", "ends", "translated")}


def _own_post(url, paras, span, found):
    """(address, page, paragraphs, span) of the very post when the quotation stood in a list of posts."""
    post = paras[span[0][0]].get("post")
    if not post or page_capture.is_post(url):
        return None
    url = f"https://t.me/{post}"
    whole = page_capture.open_page(url)
    paras = page_capture.paragraphs(whole)
    return url, whole, paras, page_capture.locate(paras, found["begins"], found["ends"])


def find_page(record, quote, options):
    """(page record, captured page, visible area, first quoted word) of the original of one quotation."""
    page, tried = record.get("page") or {}, []
    urls = [page["url"]] if page.get("url") else record["labels"].get("pages") or []
    for url in urls[:PAGES_TRIED]:
        try:
            whole = saved_page(page) if page.get("saved") else page_capture.open_page(url)
            paras = page_capture.paragraphs(whole)
            span, found = _passage(paras, page, quote, options)
            place = (url, whole, paras, span)
            if span:
                place = _own_post(url, paras, span, found) or place
        except ProviderError as exc:
            tried.append(str(exc))
            continue
        url_, whole, paras, span = place
        if span:
            (para, word), _last = span
            return (
                {**page, "url": url_, **(found or {})},
                whole,
                page_capture.region(paras, span),
                paras[para]["words"][word],
            )
        tried.append(f"{url} does not contain the quotation")
    raise ProviderError("; ".join(tried) or "no address of the original page is known")
