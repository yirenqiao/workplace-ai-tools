"""BM25 search for English, Japanese and Chinese, without a dictionary and without AI.

The tokenizer and the BM25 weighting come from the author's own PaperLens project
(github.com/yirenqiao/1219, 03-ai-paperlens), reduced to what document search needs.
"""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter, defaultdict

from . import words_en

_CJK = r"\u3005\u3040-\u30ff\u31f0-\u31ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff"
_TOKEN = re.compile(rf"[{_CJK}]+|[a-z0-9]+")
_KATAKANA = re.compile(r"[\u30a1-\u30fa\u30fc]{3,}")
_PARTICLES = frozenset("のにをはがでともへやかてっ")
_STOP_EN = words_en.STOP
_STOP_CJK = frozenset("教え 下さ 方法 場合 何日 何時 必要 可能 内容 以下 以上 什么 怎么 如何 多少 可以 请问".split())
# Everyday words -> the wording that rules and manuals use
_SYNONYMS = {"ホテル": "宿泊", "泊まる": "宿泊", "泊まり": "宿泊", "飛行機": "航空", "電車": "鉄道", "テレワーク": "在宅勤務", "リモート": "在宅勤務",
             "スマホ": "スマートフォン", "なくし": "紛失", "失くし": "紛失", "落とし": "紛失", "有休": "年次有給休暇",
             "パソコン": "PC", "締め切り": "期限", "締切": "期限", "いつまで": "期限 以内", "いくらまで": "上限",
             "酒店": "宿泊", "住宿": "宿泊", "报销": "精算", "报帐": "精算", "出差": "出張", "密码": "パスワード",
             "在家": "在宅勤務", "远程": "在宅勤務", "丢": "紛失", "hotel": "宿泊", "expense": "精算 経費",
             "deadline": "期限", "limit": "上限", "travel": "出張", "trip": "出張", "password": "パスワード",
             "remote": "在宅勤務", "work from home": "在宅勤務", "lost": "紛失", "phone": "スマートフォン", "laptop": "PC"}


def tokenize(text: str) -> list[str]:
    out: list[str] = []
    for run in _TOKEN.findall(words_en.joined(unicodedata.normalize("NFKC", text)).lower()):
        if run[0] < "\u3005":
            if run not in _STOP_EN and (len(run) > 1 or run.isdigit()):
                out.append(words_en.stem(run))
            continue
        if len(run) == 1 and not "\u3041" <= run <= "\u309f":
            out.append(run)
        for a, b in zip(run, run[1:]):
            if "\u3041" <= a <= "\u309f" or b in _PARTICLES:
                continue
            if a + b not in _STOP_CJK:
                out.append(a + b)
        out.extend(_KATAKANA.findall(run))
    return out


def query_terms(query: str) -> Counter:
    """For Japanese documents. Everyday words are replaced by the wording of the documents, so they do not count as "not found"."""
    text, extra = unicodedata.normalize("NFKC", query).lower(), []
    for word in sorted(_SYNONYMS, key=len, reverse=True):
        if word in text:
            text = text.replace(word, " ")
            extra.append(_SYNONYMS[word])
    return Counter(tokenize(text) + [t for e in extra for t in tokenize(e)])


class TextIndex:
    def __init__(self, texts: list[str], titles: list[str] | None = None, k1: float = 1.4, b: float = 0.6):
        titles = titles or [""] * len(texts)
        self.k1, self.b = k1, b
        self._tf = [Counter(tokenize(t) + tokenize(h) * 2) for t, h in zip(texts, titles)]
        self._len = [sum(tf.values()) for tf in self._tf]
        self._avg = (sum(self._len) / len(self._len)) if self._len else 1.0
        self._post: dict[str, list[tuple[int, int]]] = defaultdict(list)
        for i, tf in enumerate(self._tf):
            for term, n in tf.items():
                self._post[term].append((i, n))
        total = len(texts)
        self._english = words_en.is_english("\n".join(texts))
        self._idf = {t: math.log(1 + (total - len(p) + 0.5) / (len(p) + 0.5)) for t, p in self._post.items()}

    def search(self, query: str, top_k: int = 5) -> list[dict]:
        """[{index, score, coverage}]; coverage = weighted share of the query words that were found."""
        if self._english:
            return self._search_english(query, top_k)
        terms = query_terms(query)
        scores: dict[int, float] = defaultdict(float)
        found: dict[int, float] = defaultdict(float)
        top_idf = math.log(1 + (len(self._tf) + 0.5) / 0.5) if self._tf else 1.0
        # a word that is in no document at all says less than a known word that is missing in this passage
        weight = sum(self._idf.get(t, top_idf * 0.5) for t in terms) or 1.0
        for term in terms:
            for i, n in self._post.get(term, ()):
                idf = self._idf[term]
                scores[i] += idf * n * (self.k1 + 1) / (n + self.k1 * (1 - self.b + self.b * self._len[i] / self._avg))
                found[i] += idf
        ranked = sorted(scores.items(), key=lambda x: (-x[1], x[0]))[:top_k]
        return [{"index": i, "score": round(s, 3), "coverage": round(found[i] / weight, 3)} for i, s in ranked]

    def _search_english(self, query: str, top_k: int) -> list[dict]:
        """A word counts as found when the passage has it or another word for the same thing ("hotel" / "accommodation"), which counts a little less."""
        scores: dict[int, float] = defaultdict(float)
        found: dict[int, float] = defaultdict(float)
        top_idf = math.log(1 + (len(self._tf) + 0.5) / 0.5) if self._tf else 1.0
        weight = 0.0
        for word in dict.fromkeys(tokenize(query)):
            best: dict[int, float] = {}
            group = [(word, 1.0), *((w, 0.7) for w in words_en.RELATED.get(word, ()))]
            idf = self._idf.get(word) or max((self._idf.get(w, 0) for w, _ in group), default=0) or top_idf * 0.5
            for term, share in group:
                for i, n in self._post.get(term, ()):
                    s = share * min(self._idf[term], idf) * n * (self.k1 + 1) / (n + self.k1 * (1 - self.b + self.b * self._len[i] / self._avg))
                    best[i] = max(best.get(i, 0), s)
            weight += idf
            for i, s in best.items():
                scores[i] += s
                found[i] += idf
        ranked = sorted(scores.items(), key=lambda x: (-x[1], x[0]))[:top_k]
        return [{"index": i, "score": round(s, 3), "coverage": round(found[i] / (weight or 1.0), 3)} for i, s in ranked]
