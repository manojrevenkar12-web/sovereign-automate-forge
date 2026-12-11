"""
Memory, in three kinds.

* Short-term: the run's own messages, kept inside a budget by `guards.trim`.
* Episodic: accepted past runs of this tenant. A new task retrieves the closest one by hybrid search (BM25 over words
  plus cosine over hashed character trigrams) and shows it to the model as a worked example.
* Long-term (procedural): the workflows the compiler has learned. They live in `saf.automate`.
"""

from __future__ import annotations

import math
import re
import zlib
from collections import Counter
from dataclasses import dataclass, field

import numpy as np

WORD = re.compile(r"[a-zäöüéèàç0-9]+(?:-[a-z0-9]+)?", re.I)
DIM = 512


def words(text: str) -> list[str]:
    # identifiers (P-0412, BG-07003) are noise for "what kind of task is this"; drop digits-only tails
    return [w.lower() for w in WORD.findall(text) if not any(ch.isdigit() for ch in w)]


def embed(text: str) -> np.ndarray:
    v = np.zeros(DIM)
    t = " ".join(words(text))
    for i in range(len(t) - 2):
        v[zlib.crc32(t[i : i + 3].encode()) % DIM] += 1.0
    n = np.linalg.norm(v)
    return v / n if n else v


@dataclass
class Episode:
    task_text: str
    summary: str  # what the model is shown: the task and the steps that solved it
    label: str  # the task type the intake form gave; shown, never used for retrieval


@dataclass
class EpisodicMemory:
    capacity: int = 400
    items: list[Episode] = field(default_factory=list)
    _vecs: list[np.ndarray] = field(default_factory=list)
    _bags: list[Counter] = field(default_factory=list)
    _df: Counter = field(default_factory=Counter)

    def add(self, ep: Episode) -> None:
        if len(self.items) >= self.capacity:
            old = self._bags.pop(0)
            self._df.subtract(set(old))
            self.items.pop(0)
            self._vecs.pop(0)
        bag = Counter(words(ep.task_text))
        self.items.append(ep)
        self._vecs.append(embed(ep.task_text))
        self._bags.append(bag)
        self._df.update(set(bag))

    def search(self, text: str, k1: float = 1.2, b: float = 0.75, alpha: float = 0.5) -> tuple[Episode | None, float]:
        if not self.items:
            return None, 0.0
        q = words(text)
        n = len(self.items)
        avg = sum(sum(bg.values()) for bg in self._bags) / n
        bm = np.zeros(n)
        for i, bg in enumerate(self._bags):
            dl = sum(bg.values())
            for w in set(q):
                f = bg.get(w, 0)
                if f:
                    idf = math.log(1 + (n - self._df[w] + 0.5) / (self._df[w] + 0.5))
                    bm[i] += idf * f * (k1 + 1) / (f + k1 * (1 - b + b * dl / avg))
        bm = bm / bm.max() if bm.max() > 0 else bm
        qv = embed(text)
        cos = np.array([v @ qv for v in self._vecs])
        s = alpha * bm + (1 - alpha) * cos
        i = int(np.argmax(s))
        return self.items[i], float(s[i])
