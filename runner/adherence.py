"""Topic adherence for the daily Verse run.

Three pieces, all deterministic and inspectable:

  * inputs    - inputs/topics.json is the channel for subjects WE want covered.
                They are merged into the topic bank and scheduled first.
  * scheduler - picks the next subject by coverage (least covered first)
                instead of at random, so every input gets its turns.
  * gate      - checks every line against its assigned subject before the
                line may enter the saved state.

The subject is frozen by the scheduler; form, moves, lexicon and space stay
free to evolve.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from evolution import STOP

W = re.compile(r"[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ'-]{2,}")
W2 = re.compile(r"[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ'-]+")      # also two-letter tokens, for explicit keywords like "AI"
EXTRA_STOP = set("versus between with what who for the and from into about".split())

GENERIC = {   # stance bank for an input that brings no lines of its own
    "ASCI": ["On {t}: show me what can be checked.",
             "{T} needs rules before it needs opinions.",
             "I have seen little proof about {t}. Bring evidence.",
             "Measure {t} first. Argue after."],
    "ASCI2": ["They say {t} is a story still being written.",
              "I hear {t} looks different from every shore.",
              "{T} is a rumour worth repeating.",
              "Everyone has a tale about {t}. Few agree."],
    "ask": ["What do we really know about {t}?",
            "Who decides what {t} means?"],
}


def norm(w: str) -> str:
    w = w.lower().strip("'-")
    if w.endswith("ies") and len(w) > 4:
        return w[:-3] + "y"
    if w.endswith("s") and not w.endswith("ss") and len(w) > 3:
        return w[:-1]
    return w


def words(text: str) -> set[str]:
    return {norm(w) for w in W.findall(text or "")
            if w.lower() not in STOP and w.lower() not in EXTRA_STOP}


def tokens(text: str) -> set[str]:
    """Every word of a line, unfiltered. Only used to intersect with a subject's keywords."""
    return {norm(w) for w in W2.findall(text or "")}


# ------------------------------------------------------------------ inputs

def load_inputs(path: Path, topics: dict, default_min: int = 6) -> dict:
    """Merge inputs/topics.json into the topic bank (in place).

    Returns {topic: {"min_turns": n, "keywords": [...], "generic": [sides]}} for the inputs
    only; "generic" lists the sides whose lines were generated from the neutral templates.
    Accepted entries: a plain string, or an object with "topic" and optional
    "keywords", "min_turns", "ASCI", "ASCI2", "ask".
    """
    if not path.exists():
        return {}
    doc = json.loads(path.read_text(encoding="utf-8"))
    default_min = int(doc.get("min_turns", default_min))
    inputs: dict = {}
    for e in doc.get("topics", []):
        if isinstance(e, str):
            e = {"topic": e}
        name = str(e.get("topic") or "").strip()
        if not name:
            continue
        bank = dict(topics.get(name, {}))
        generic = []
        for k in ("ASCI", "ASCI2", "ask"):
            lines = [str(s) for s in (e.get(k) or []) if str(s).strip()]
            if lines:
                bank[k] = lines
            elif k not in bank:
                bank[k] = [s.format(t=name, T=name[:1].upper() + name[1:]) for s in GENERIC[k]]
                generic.append(k)
        topics[name] = bank
        inputs[name] = {"min_turns": max(1, int(e.get("min_turns", default_min))),
                        "keywords": [str(k) for k in (e.get("keywords") or [])],
                        "generic": generic}
    return inputs


def keyword_map(topics: dict, inputs: dict, nouns: set) -> dict:
    """Words that count as being on a subject: its name, its explicit
    keywords, and the curated nouns that occur in its own stance lines. Lines generated
    from the neutral templates say nothing about the subject, so they add no keywords."""
    nn = {norm(n) for n in nouns}
    out = {}
    for name, bank in topics.items():
        kw = words(name)
        for k in inputs.get(name, {}).get("keywords", []):
            kw |= words(k) or {norm(k)}
        for side in ("ASCI", "ASCI2", "ask"):
            if side in inputs.get(name, {}).get("generic", []):
                continue
            for line in bank.get(side, []):
                kw |= words(line) & nn
        out[name] = kw
    return out


# ------------------------------------------------------------------ gate

def hits(line: str, kw: set) -> list[str]:
    return sorted(tokens(line) & kw)


def score(line: str, kw: set) -> float:
    """0 = no subject word, 0.6 = one, 1.0 = two or more."""
    n = len(hits(line, kw))
    return 1.0 if n >= 2 else 0.6 if n == 1 else 0.0


def passes(line: str, kw: set, min_hits: int = 1) -> bool:
    return len(hits(line, kw)) >= min_hits


def hint(kw: set, k: int = 8) -> str:
    return ", ".join(sorted(kw, key=lambda w: (-len(w), w))[:k])


# ------------------------------------------------------------------ scheduler

class Scheduler:
    """Coverage-first subject choice.

    1. inputs still below their min_turns in this run (least covered first),
    2. otherwise the subject with the fewest turns over all runs.
    Ties resolve by declaration order, so the choice is reproducible.
    """

    def __init__(self, topics: dict, inputs: dict, alltime: dict):
        self.order = list(topics)
        self.inputs = inputs
        self.alltime = alltime          # state["topics"], updated by the runner
        self.run: dict = {}

    def count(self, topic: str):
        self.run[topic] = self.run.get(topic, 0) + 1

    def pending(self) -> list[str]:
        return [t for t in self.inputs if self.run.get(t, 0) < self.inputs[t]["min_turns"]]

    def segment(self, topic: str, default: int) -> int:
        """How many turns to stay on a subject before moving on."""
        if topic in self.inputs:
            return max(default, self.inputs[topic]["min_turns"] - self.run.get(topic, 0))
        return default

    def next(self, current: str | None = None) -> str:
        idx = self.order.index
        pend = [t for t in self.pending() if t != current]
        if pend:
            return min(pend, key=lambda t: (self.run.get(t, 0), self.alltime.get(t, 0), idx(t)))
        pool = [t for t in self.order if t != current] or self.order
        return min(pool, key=lambda t: (self.alltime.get(t, 0), self.run.get(t, 0), idx(t)))

    def coverage(self) -> dict:
        done = [t for t in self.inputs if self.run.get(t, 0) >= self.inputs[t]["min_turns"]]
        return {"inputs": len(self.inputs), "covered": len(done),
                "pending": [t for t in self.inputs if t not in done],
                "subjects_touched": len(self.run), "subjects_total": len(self.order)}
