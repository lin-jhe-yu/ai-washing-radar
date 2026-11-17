"""Parsing functions shared by the local script and the Spark job (same logic as extract_ai_sentences.py)."""
import re
import lxml.etree
import lxml.html

BLOCK_END = re.compile(rb"(?i)</(?:p|div|tr|td|th|li|h[1-6]|table)>|<br\s*/?>")
DROP_TAGS = {"script", "style", "ix:header"}
HEAD = re.compile(r"^item\s*(1a|1b|1c|1|2|3|4|5|6|7a|7|8|9a|9b|9)\b", re.I)
SENT_SPLIT = re.compile(r'(?<=[.!?])\s+(?=[A-Z\u201c"(])')
AI_UPPER = re.compile(r"\bAI\b|\bA\.I\.")
AI_OTHER = re.compile(
    r"artificial intelligence|machine learning|\bgenerative\b|large language model"
    r"|\bLLMs?\b|deep learning|neural network|ChatGPT|natural language processing",
    re.I,
)
IX_HEADER = re.compile(rb"(?is)<ix:header\b.*?</ix:header>")
SRC_NEWLINES = re.compile(rb"[\r\n]+")
SECTION_NAME = {"1": "Business", "1a": "Risk Factors", "7": "MD&A"}


def env_versions() -> str:
    """Library versions that change HTML decoding, for run logs, e.g. 'lxml 6.1.3 libxml2 2.14.6'."""
    lx = ".".join(str(x) for x in lxml.etree.LXML_VERSION[:3])
    return f"lxml {lx} libxml2 " + ".".join(str(x) for x in lxml.etree.LIBXML_VERSION[:3])


def html_to_text(raw: bytes) -> str:
    raw = IX_HEADER.sub(b"", raw)  # parser-independent: drop the hidden inline-XBRL header
    if raw.lower().count(b"<pre") < 5:                 # a newline inside the source text is a space, not a paragraph break
        raw = SRC_NEWLINES.sub(b" ", raw)
    raw = BLOCK_END.sub(lambda m: m.group(0) + b"\n", raw)
    doc = lxml.html.fromstring(raw)
    for el in list(doc.iter()):
        if isinstance(el.tag, str) and el.tag.lower() in DROP_TAGS:
            el.drop_tree()
    text = doc.text_content().replace("\xa0", " ").replace("\u200b", "")
    lines = (re.sub(r"\s+", " ", ln).strip() for ln in text.split("\n"))
    return "\n".join(ln for ln in lines if ln)


def extract_sections(text: str) -> dict:
    lines = text.split("\n")
    marks = []
    for i, ln in enumerate(lines):
        m = HEAD.match(ln)
        if m:
            marks.append((i, m.group(1).lower()))
    out = {"1": "", "1a": "", "7": ""}
    for j, (i, item) in enumerate(marks):
        if item not in out:
            continue
        k = j + 1
        while k < len(marks) and marks[k][1] == item:
            k += 1
        end = marks[k][0] if k < len(marks) else len(lines)
        body = "\n".join(lines[i + 1:end])
        if len(body) > len(out[item]):
            out[item] = body
    return out


def is_ai(s: str) -> bool:
    return bool(AI_UPPER.search(s) or AI_OTHER.search(s))


def ai_sentences(body: str) -> list:
    seen, res = set(), []
    for line in body.split("\n"):
        for s in SENT_SPLIT.split(line):
            s = s.strip()
            if 30 <= len(s) <= 1500 and is_ai(s) and s not in seen:
                seen.add(s)
                res.append(s)
    return res
