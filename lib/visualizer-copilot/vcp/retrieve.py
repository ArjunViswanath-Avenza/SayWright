"""Retrieval: find the project forms most similar to a brief (BM25 over Form Specs)."""
import math
import re
from collections import Counter

_WORD = re.compile(r"[A-Za-z][a-z]+|[A-Z]+(?![a-z])|\d+")
STOP = {"the", "and", "for", "with", "this", "that", "from", "into", "are", "use", "has", "its",
        "flex", "label", "skin", "text", "true", "false", "unset", "preferred", "dp", "px"}


def tokens(text):
    """Lowercase words; camelCase ids split (lblUserId -> lbl, user, id)."""
    return [t.lower() for t in _WORD.findall(text) if len(t) > 1 and t.lower() not in STOP]


class Index:
    def __init__(self, docs, k1=1.5, b=0.75):
        """docs: {name: text}"""
        self.names = list(docs)
        self.tf = {n: Counter(tokens(t)) for n, t in docs.items()}
        self.len = {n: sum(c.values()) for n, c in self.tf.items()}
        self.avg = sum(self.len.values()) / max(len(self.len), 1)
        df = Counter(w for c in self.tf.values() for w in c)
        n = len(docs)
        self.idf = {w: math.log(1 + (n - d + 0.5) / (d + 0.5)) for w, d in df.items()}
        self.k1, self.b = k1, b

    def search(self, query, k=2, exclude=()):
        q = Counter(tokens(query))
        scores = []
        for name in self.names:
            if name in exclude:
                continue
            tf, dl, s = self.tf[name], self.len[name], 0.0
            for w in q:
                f = tf.get(w, 0)
                if f:
                    s += self.idf[w] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * dl / self.avg))
            scores.append((s, name))
        scores.sort(reverse=True)
        return [(name, round(s, 2)) for s, name in scores[:k]]
