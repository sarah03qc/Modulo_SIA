"""Lexical (BM25) retrieval over the multibase catalog graph, plus rank fusion.

Selected in Paso 4.3-4.4 as the primary candidate generator for the multibase
explorer. Indices are built once from the existing graph; no embeddings are used
or regenerated. Normalization is generic (case, accents, snake/camel identifiers,
simple plurals) and contains no question-specific dictionaries.
"""
import math
import re
import unicodedata
from collections import Counter, defaultdict
from statistics import mean

RRF_K = 60

STOPWORDS = {
    "a", "al", "algo", "como", "con", "cual", "cuales", "cuanta", "cuantas", "cuanto", "cuantos", "cada",
    "de", "del", "desde", "donde", "el", "ella", "ellos", "en", "entre", "es", "esa", "ese", "esta", "este",
    "esto", "hay", "la", "las", "le", "les", "lo", "los", "mas", "mi", "muy", "no", "o", "para", "pero",
    "por", "que", "se", "segun", "sin", "sobre", "son", "su", "sus", "tiene", "tienen", "un", "una", "uno",
    "y", "ya", "han", "sido", "fue", "fueron", "dbo", "the", "of", "and", "for", "with", "in", "to", "is", "id",
}


def fold(token):
    """Simple plural folding: evaluaciones->evaluacion, menores->menor, casos->caso."""
    if len(token) > 5 and token.endswith("ones"):
        return token[:-2]
    if len(token) > 4 and token.endswith(("res", "les", "des", "nes")):
        return token[:-2]
    if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def normalize_tokens(text):
    """Lower-case, strip accents, split snake/camel case and fold simple plurals."""
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", str(text or ""))
    text = unicodedata.normalize("NFKD", text.casefold())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return [fold(t) for t in re.findall(r"[a-z0-9]+", text) if t not in STOPWORDS and len(t) >= 2]


class BM25:
    def __init__(self, documents, k1=1.2, b=0.75):
        self.docs = [Counter(doc) for doc in documents]
        self.lengths = [sum(doc.values()) for doc in self.docs]
        self.avg = mean(self.lengths) if self.lengths else 0.0
        frequency = Counter(term for doc in self.docs for term in doc)
        n = len(self.docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in frequency.items()}
        self.k1, self.b = k1, b

    def scores(self, query_tokens):
        terms = set(query_tokens)
        result = []
        for doc, length in zip(self.docs, self.lengths):
            score = 0.0
            for term in terms:
                tf = doc.get(term, 0)
                if tf:
                    score += self.idf[term] * tf * (self.k1 + 1) / (
                        tf + self.k1 * (1 - self.b + self.b * length / self.avg))
            result.append(score)
        return result


def table_document(table, node):
    """Name x3, database, description, column names x2, column descriptions, examples."""
    tokens = (normalize_tokens(table.split(".")[-1]) * 3 + normalize_tokens(node.get("database", ""))
              + normalize_tokens(node.get("description", "")))
    for column in node.get("columns", []):
        tokens += normalize_tokens(column["name"]) * 2 + normalize_tokens(column.get("description", ""))
    for question in node.get("example_questions", []):
        tokens += normalize_tokens(question)
    return tokens


def column_document(table, column):
    return (normalize_tokens(table.split(".")[-1]) + normalize_tokens(column["name"]) * 2
            + normalize_tokens(column.get("description", "")))


def ranked(scores):
    """Deterministic ranking: score descending, name ascending on ties."""
    return [name for name, _ in sorted(scores.items(), key=lambda item: (-item[1], item[0]))]


def rrf(*rankings, k=RRF_K):
    """Reciprocal Rank Fusion; returns (ranking, fused scores)."""
    fused = defaultdict(float)
    for ranking in rankings:
        for position, name in enumerate(ranking, start=1):
            fused[name] += 1.0 / (k + position)
    return ranked(fused), dict(fused)


class LexicalIndex:
    """Table and column BM25 indices built once from the graph."""

    def __init__(self, graph):
        self.tables = list(graph)
        self.table_bm25 = BM25([table_document(t, graph.nodes[t]) for t in self.tables])
        self.columns = [(t, c["name"]) for t in self.tables for c in graph.nodes[t]["columns"]]
        self.column_bm25 = BM25([column_document(t, c) for t in self.tables for c in graph.nodes[t]["columns"]])

    def table_scores(self, question):
        return dict(zip(self.tables, self.table_bm25.scores(normalize_tokens(question))))

    def column_scores(self, question):
        """{(table, column): score} for every catalog column."""
        return dict(zip(self.columns, self.column_bm25.scores(normalize_tokens(question))))

    def rank_tables(self, question):
        return ranked(self.table_scores(question))

    def rank_columns(self, question):
        return ranked({f"{t}.{c}": s for (t, c), s in self.column_scores(question).items()})
