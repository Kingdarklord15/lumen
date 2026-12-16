"""Small text helpers shared by the insight modules: key phrases, sentences, cue matching."""
from __future__ import annotations

import math
import re
from collections import Counter
from functools import lru_cache
from typing import Iterable

from ..agent.evaluator import split_sentences
from ..search.embedder import STOP, tokenize

# Words that are common in papers but say nothing about the topic
GENERIC = set("""paper study approach method methods result results propose proposed show shows present presents
based new novel use using used model models data analysis work research performance task tasks system systems
framework provide provides different various several significant significantly however also well first two three
one may can however thus therefore including include within across large small high low recent recently existing
""".split()) | STOP

# Academic filler that is never a topic on its own (single-word candidates only)
FILLER = set("""ability able according achieve achieved achieves across actual actually addition additional address
addresses addressing advance advanced advances aim aims allow allows along already alternative although among amount
analyze analyzed applied apply applying approaches appropriate area areas around aspect aspects assess available
average aware basic become becomes behavior benefit benefits best better beyond broad build building built capability
capable carry case cases central certain challenge challenges challenging change changes characteristics choose claim
clear closely common commonly compare compared comparison complete complex component components comprehensive concept
concepts conduct conducted consider considered consist consists contain contains context contexts continue contribute
contributions core correct cost could create creating critical current currently deal decision demonstrate
demonstrated demonstrates depend design designed designs despite detailed determine develop developed developing
development different difficult direct directions discuss domain domains due during each early effect effective
effectively effects efficient effort efforts either emerging enable enables enabling end engineering enhance enhanced
ensure entire environment especially establish evaluate evaluated even evidence example examples exist existing expand
experience experiment experimental experiments explore explored extend extensive extent fact factors field fields
finally find finding findings focus focused focuses following form forms found foundation four full fully function
further future gain general generally given goal goals good great greater growing guide help helps hence highly
however human humans idea ideas identify impact implement important improve improved improvement improvements improves
improving include includes including increase increased increasing increasingly independent individual information
initial insight insights instead integrate integrated integrating interest introduce introduced introduces involve
issue issues key kind knowledge known lack largely last latest lead leading leads learn less level levels leverage
leveraging like likely limited limitation limitations line literature long main mainly major make makes making manner
many mechanism mechanisms methodology might multiple namely natural nature necessary need needs number numerous obtain
offer offers often open order organize organized original others outcome outcomes overall overview part particular
particularly perform performed performing perspective phase play point possible potential power powerful practical
practice practices present presented previous primary principles problem problems process processes produce progress
promising properties property provide provided purpose quality question questions range rapid rapidly rather real
reason recently reduce related relevant remain remains report represent represents require required requires respect
respectively review reviews role scale scenario scenarios scope second section see select set setting settings shift
show showed significant similar simple since single situation solution solutions solve some specific stage standard
state static step steps strategies strategy strong structure structured studies subject success successful such
suggest support survey surveys take taken target technique techniques technology terms test testing three thus time
times tool tools topic topics toward towards traditional type types typically understand understanding unique upon
useful value values variety vast via view way ways whether whole wide widely without work works world year years https http www com org still through
dimensions dimension layer layers signals signal observations observation coordinate etc yet able ones along versus examines examine gains comprehend paradigms paradigm perspectives roadmap
""".split())

# A phrase ending in one of these was cut off before its head noun ("... large language" → models)
DANGLING = {"large", "deep", "multi", "based", "driven", "oriented", "level", "scale"}


@lru_cache(maxsize=50_000)
def good_single(w: str) -> bool:
    """A single word is only a topic candidate if it looks like a technical noun."""
    if AFFIL_RE.match(w):
        return False                      # "liu1", "zhou2": author names with affiliation markers
    if any(ch.isdigit() for ch in w) or "-" in w:
        return True                       # gpt-4, few-shot, multi-agent
    if w in FILLER or w.endswith("ly") or (w.endswith("ed") and not w.endswith("eed")):
        return False
    return len(w) >= 5

_WORD = re.compile(r"[a-z][a-z0-9\-]+")
AFFIL_RE = re.compile(r"^[a-z]{2,}\d{1,2}$")


def words(text: str) -> list[str]:
    return [w for w in _WORD.findall((text or "").lower()) if len(w) > 2]


@lru_cache(maxsize=2_000)             # trends, briefings and reviews all go through the same abstracts
def phrases(text: str, max_n: int = 3) -> tuple[str, ...]:
    """Candidate key phrases: 1–3 word runs with no stop/generic word at either end."""
    ws = words(text)
    out: list[str] = []
    for n in range(1, max_n + 1):
        for i in range(len(ws) - n + 1):
            gram = ws[i:i + n]
            if gram[0] in GENERIC or gram[-1] in GENERIC or any(g in STOP or AFFIL_RE.match(g) for g in gram):
                continue
            if n == 1 and not good_single(gram[0]):
                continue
            if n > 1 and (gram[0] in FILLER or gram[-1] in FILLER or gram[-1] in DANGLING or gram[-1] in ("llm", "llms")
                          or " ".join(gram[-2:]) == "large language"):
                continue
            out.append(" ".join(gram))
    return tuple(out)


def doc_phrases(texts: Iterable[str], min_df: int = 2) -> list[set[str]]:
    """Per-document phrase sets, keeping phrases that appear in at least `min_df` documents.
    A shorter phrase fully explained by one longer phrase is dropped."""
    docs = [set(phrases(t)) for t in texts]
    df = Counter(p for d in docs for p in d)
    keep = {p for p, c in df.items() if c >= min_df}
    longest: dict[str, int] = {}               # word → papers using the most common longer phrase that contains it
    for p in keep:
        if " " in p:
            for word in p.split():
                longest[word] = max(longest.get(word, 0), df[p])
    keep = {p for p in keep if " " in p or longest.get(p, 0) < 0.8 * df[p]}
    return [d & keep for d in docs]


def distinctive_terms(group: list[set[str]], everything: list[set[str]], k: int = 5) -> list[str]:
    """Phrases that are frequent in the group but not everywhere (TF-IDF for groups of papers).
    Both arguments are lists of phrase sets, one per paper: `set(phrases(text))`."""
    gdf = Counter(p for d in group for p in d)
    adf = Counter(p for d in everything for p in d)
    n_all = len(everything) or 1
    scored = []
    for p, c in gdf.items():
        if c < 2 and len(group) > 2:
            continue
        if n_all >= 20 and adf[p] > 0.35 * n_all:
            continue                      # in a third of all papers: describes the whole workspace, not this group
        idf = math.log(n_all / (1 + adf[p])) if n_all >= 20 else math.log(1 + n_all / (1 + adf[p]))
        scored.append((c / max(1, len(group)) * idf * (1.15 if " " in p else 1.0), p))
    scored.sort(reverse=True)
    out: list[str] = []
    for _, p in scored:
        if any(p in q or q in p for q in out):
            continue
        out.append(p)
        if len(out) >= k:
            break
    return out


def sentences(text: str) -> list[str]:
    return [s for s in split_sentences(" ".join((text or "").split())) if 30 <= len(s) <= 450]


def overlap(a: str, b: str) -> float:
    sa, sb = set(tokenize(a)), set(tokenize(b))
    return len(sa & sb) / (len(sa | sb) or 1)
