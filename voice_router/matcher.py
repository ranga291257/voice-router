"""Catalog + lexicon matcher: in-memory inverted index (hot path = dict lookup)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

_PUNCT_RE = re.compile(r"[^\w\s]+", re.UNICODE)
_SPACE_RE = re.compile(r"\s+")

_WORD_NUMBERS = {
    "zero": "0",
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
}

_CONTRACTIONS = (
    ("don't", "dont"),
    ("doesn't", "doesnt"),
    ("can't", "cant"),
    ("won't", "wont"),
    ("isn't", "isnt"),
    ("aren't", "arent"),
    ("wasn't", "wasnt"),
    ("weren't", "werent"),
)

_SINGULAR = {
    "windows": "window",
    "browsers": "browser",
    "terminals": "terminal",
    "workspaces": "workspace",
    "spaces": "space",
    "screens": "screen",
    "managers": "manager",
}

_DEFAULT_FILLERS = frozenset(
    {
        "a",
        "an",
        "the",
        "to",
        "me",
        "my",
        "i",
        "im",
        "you",
        "will",
        "that",
        "those",
        "these",
        "of",
        "for",
        "and",
        "or",
        "also",
        "again",
        "on",
        "in",
        "into",
        "with",
        "from",
        "there",
        "here",
        "some",
        "any",
        "really",
        "kind",
        "sort",
        "maybe",
        "now",
        "then",
        "base",
        "about",
        "this",
        "do",
        "wanna",
    }
)

AUTO_SCORE = 0.82
CONFIRM_SCORE = 0.72
AMBIGUITY_MARGIN = 0.12

VERB_W = 0.35
NOUN_W = 0.55
EXTRA_W = 0.10
ALIAS_W = 1.0
NUMBER_W = 0.15
VERB_ONLY_BONUS = 0.20


def normalize(text: str) -> str:
    text = text.strip().lower()
    for src, dst in _CONTRACTIONS:
        text = text.replace(src, dst)
    text = _PUNCT_RE.sub(" ", text)
    text = _SPACE_RE.sub(" ", text).strip()
    return text


def _with_number_words(text: str) -> str:
    return " ".join(_WORD_NUMBERS.get(tok, tok) for tok in text.split())


@dataclass(frozen=True)
class Action:
    id: str
    action: str  # kind: exec/hypr/... (name kept for run_match compatibility)
    args: tuple[str, ...] = ()
    keys: tuple[str, ...] = ()
    notify: str | None = None
    number_slot: bool = False
    require_verb: bool = True
    require_noun: bool = True
    # False for long-lived launches (apps); True for toggles/locks that should log failures
    wait: bool = False
    # Legacy fields unused by catalog matcher but kept for API stability
    phrases: tuple[str, ...] = ()
    verbs: tuple[str, ...] = ()
    objects: tuple[str, ...] = ()
    extras: tuple[str, ...] = ()
    require_object: bool = False


# Back-compat alias used by watch.py / tests
Command = Action


@dataclass(frozen=True)
class LexEntry:
    word: str
    role: str
    actions: tuple[str, ...] = ()
    weight: float = 1.0


@dataclass(frozen=True)
class MatchResult:
    command: Action
    remainder: str = ""
    phrase: str = ""
    score: float = 1.0
    kind: str = "keyword"
    resolved_args: tuple[str, ...] = ()


@dataclass
class Catalog:
    """Loaded once at process start; hot path only reads these dicts."""

    actions: dict[str, Action] = field(default_factory=dict)
    lexicon: dict[str, LexEntry] = field(default_factory=dict)
    multi_words: tuple[str, ...] = ()
    fillers: frozenset[str] = _DEFAULT_FILLERS
    negations: frozenset[str] = frozenset()

    def action_list(self) -> list[Action]:
        return list(self.actions.values())


def _as_tuple(value: object) -> tuple[str, ...]:
    if not value:
        return ()
    if isinstance(value, str):
        return (value,)
    return tuple(str(v) for v in value)  # type: ignore[union-attr]


def load_catalog(path: Path) -> Catalog:
    """Load catalog dir (actions.yaml + lexicon.yaml) or a legacy commands.yaml."""
    if path.is_dir():
        return _load_catalog_dir(path)
    if path.name == "commands.yaml" and (path.parent / "catalog").is_dir():
        return _load_catalog_dir(path.parent / "catalog")
    if path.name in {"actions.yaml", "lexicon.yaml"}:
        return _load_catalog_dir(path.parent)
    # Legacy single-file path: prefer sibling catalog/
    sibling = path.parent / "catalog"
    if sibling.is_dir():
        return _load_catalog_dir(sibling)
    raise FileNotFoundError(f"catalog not found at {path}")


def _load_catalog_dir(catalog_dir: Path) -> Catalog:
    actions_path = catalog_dir / "actions.yaml"
    lexicon_path = catalog_dir / "lexicon.yaml"
    if not actions_path.is_file() or not lexicon_path.is_file():
        raise FileNotFoundError(f"expected actions.yaml and lexicon.yaml in {catalog_dir}")

    actions_raw = yaml.safe_load(actions_path.read_text(encoding="utf-8")) or {}
    lexicon_raw = yaml.safe_load(lexicon_path.read_text(encoding="utf-8")) or {}

    actions: dict[str, Action] = {}
    for item in actions_raw.get("actions") or []:
        aid = str(item["id"])
        actions[aid] = Action(
            id=aid,
            action=str(item.get("kind") or item.get("action")),
            args=tuple(str(a) for a in item.get("args") or ()),
            keys=tuple(str(k) for k in item.get("keys") or ()),
            notify=item.get("notify"),
            number_slot=bool(item.get("number_slot", False)),
            require_verb=bool(item.get("require_verb", True)),
            require_noun=bool(item.get("require_noun", True)),
            require_object=bool(item.get("require_noun", True)),
            wait=bool(item.get("wait", False)),
        )

    lexicon: dict[str, LexEntry] = {}
    fillers = set(_DEFAULT_FILLERS)
    negations: set[str] = set()
    multi: list[str] = []

    for item in lexicon_raw.get("lexicon") or []:
        word = normalize(str(item["word"]))
        role = str(item.get("role") or "noun")
        raw_acts = _as_tuple(item.get("actions"))
        if role in {"negation", "filler"}:
            acts: tuple[str, ...] = ()
        else:
            acts = tuple(a for a in raw_acts if a in actions)
        entry = LexEntry(word=word, role=role, actions=acts, weight=float(item.get("weight", 1.0)))
        lexicon[word] = entry
        if " " in word:
            multi.append(word)
        if role == "filler":
            fillers.add(word)
        elif role == "negation":
            negations.add(word)

    multi.sort(key=len, reverse=True)
    return Catalog(
        actions=actions,
        lexicon=lexicon,
        multi_words=tuple(multi),
        fillers=frozenset(fillers),
        negations=frozenset(negations),
    )


# Deprecated name used by CLI
def load_commands(path: Path) -> Catalog:
    return load_catalog(path)


def find_command_by_id(catalog: Catalog | list[Action], cmd_id: str) -> Action | None:
    if isinstance(catalog, Catalog):
        return catalog.actions.get(cmd_id)
    for cmd in catalog:
        if cmd.id == cmd_id:
            return cmd
    return None


def _tokenize(text: str, fillers: frozenset[str]) -> list[str]:
    tokens: list[str] = []
    for tok in text.split():
        tok = _WORD_NUMBERS.get(tok, tok)
        tok = _SINGULAR.get(tok, tok)
        if tok in fillers:
            continue
        if tok.isdigit() and 1 <= int(tok) <= 9:
            tokens.append(tok)
            continue
        if len(tok) <= 1:
            continue
        tokens.append(tok)
    return tokens


def _extract_number(tokens: list[str]) -> str | None:
    for tok in tokens:
        if tok.isdigit() and 1 <= int(tok) <= 9:
            return tok
    return None


def _consume_multiwords(
    tokens: list[str],
    multi_words: tuple[str, ...],
    lexicon: dict[str, LexEntry],
) -> tuple[list[str], list[LexEntry]]:
    """Greedy longest-match multi-word lexicon hits; returns leftover tokens + hits."""
    hits: list[LexEntry] = []
    i = 0
    n = len(tokens)
    while i < n:
        matched = False
        for phrase in multi_words:
            parts = phrase.split()
            plen = len(parts)
            if plen < 2 or i + plen > n:
                continue
            if tokens[i : i + plen] == parts:
                entry = lexicon.get(phrase)
                if entry is not None:
                    hits.append(entry)
                    i += plen
                    matched = True
                    break
        if not matched:
            hits.append(LexEntry(word=tokens[i], role="pending"))
            i += 1
    # pending placeholders resolved by caller via single-word lexicon
    resolved: list[LexEntry] = []
    leftovers: list[str] = []
    for h in hits:
        if h.role == "pending":
            leftovers.append(h.word)
        else:
            resolved.append(h)
    return leftovers, resolved


def match_command(text: str, catalog: Catalog | list[Action]) -> MatchResult | None:
    if not isinstance(catalog, Catalog):
        raise TypeError("match_command expects a Catalog (load_catalog); list form is no longer supported")

    normalized = normalize(text)
    if not normalized:
        return None

    # Prefer number-expanded form for workspace digits
    candidate = _with_number_words(normalized)

    # Exact alias full-string hit (never mind, voice status, …)
    alias = catalog.lexicon.get(candidate)
    if alias is not None and alias.role == "alias" and alias.actions:
        action = catalog.actions.get(alias.actions[0])
        if action is not None:
            resolved = _resolve_args(action, candidate)
            return MatchResult(
                command=action,
                phrase=candidate,
                score=1.0,
                kind="exact",
                resolved_args=resolved,
            )

    # Negation (after alias so "never mind" works)
    tokens_all = candidate.split()
    if any(tok in catalog.negations for tok in tokens_all):
        # allow stop words alone
        if candidate in {"stop", "cancel"}:
            stop = catalog.actions.get("stop")
            if stop:
                return MatchResult(command=stop, phrase=candidate, score=1.0, kind="exact")
        return None

    tokens = _tokenize(candidate, catalog.fillers)
    if not tokens:
        return None

    leftover, multi_hits = _consume_multiwords(tokens, catalog.multi_words, catalog.lexicon)
    entries: list[LexEntry] = list(multi_hits)
    unexplained: list[str] = []
    for tok in leftover:
        if tok.isdigit() and 1 <= int(tok) <= 9:
            continue  # number slot — not lexicon noise
        entry = catalog.lexicon.get(tok)
        if entry is not None:
            entries.append(entry)
        else:
            unexplained.append(tok)

    if not entries and not unexplained:
        return None

    # type_prefix: "type hello world"
    if tokens and tokens[0] == "type":
        action = catalog.actions.get("type_text")
        if action is not None:
            rem = " ".join(tokens[1:])
            return MatchResult(
                command=action,
                remainder=rem,
                phrase="type",
                score=1.0,
                kind="prefix",
            )

    # Accumulate role hits per action id
    verb_hits: dict[str, float] = {}
    noun_hits: dict[str, float] = {}
    extra_hits: dict[str, float] = {}
    alias_hits: dict[str, float] = {}

    for entry in entries:
        if entry.role in {"filler", "negation"}:
            continue
        if not entry.actions:
            if entry.role not in {"filler", "negation"}:
                unexplained.append(entry.word)
            continue
        bucket = {
            "verb": verb_hits,
            "noun": noun_hits,
            "extra": extra_hits,
            "alias": alias_hits,
        }.get(entry.role)
        if bucket is None:
            unexplained.append(entry.word)
            continue
        for aid in entry.actions:
            bucket[aid] = bucket.get(aid, 0.0) + entry.weight

    if unexplained:
        # ASR often prepends junk ("Double night light"). If a multi-word
        # lexicon phrase already matched, treat leftover unknowns as noise.
        if not multi_hits:
            return None

    number = _extract_number(tokens)
    scored: list[MatchResult] = []
    primary_foreign = frozenset(
        {
            "close",
            "kill",
            "quit",
            "lock",
            "secure",
            "open",
            "launch",
            "start",
            "scroll",
            "click",
            "copy",
            "paste",
        }
    )
    spoken_verbs = {e.word for e in entries if e.role == "verb"}

    candidate_ids = set(verb_hits) | set(noun_hits) | set(extra_hits) | set(alias_hits)
    for aid in candidate_ids:
        action = catalog.actions.get(aid)
        if action is None:
            continue

        # e.g. "close workspace one" must not switch workspace
        blocked = False
        for vword in spoken_verbs:
            if vword not in primary_foreign:
                continue
            vent = catalog.lexicon.get(vword)
            if vent is None:
                continue
            if aid not in vent.actions:
                blocked = True
                break
        if blocked:
            continue

        v = verb_hits.get(aid, 0.0)
        n = noun_hits.get(aid, 0.0)
        e = extra_hits.get(aid, 0.0)
        a = alias_hits.get(aid, 0.0)

        # Alias hit wins even if same-action verb/noun words also appear
        # ("open ollama" alias + "web ui" noun → still open_ollama_webui).
        if a > 0:
            score = ALIAS_W
            kind = "exact"
        else:
            if action.require_verb and v <= 0:
                continue
            if action.require_noun and n <= 0:
                continue
            if action.number_slot and number is None:
                continue
            if not action.number_slot and number is not None and aid == "workspace_n":
                continue

            score = v * VERB_W + n * NOUN_W + e * EXTRA_W
            if action.number_slot and number is not None and n > 0:
                score = max(score, AUTO_SCORE)
            elif not action.require_noun and v > 0:
                # click/copy/paste/stop — refuse if another action's noun is present
                if any(other != aid for other in noun_hits):
                    continue
                score = max(score, AUTO_SCORE)
            elif not action.require_verb and n > 0:
                score = max(score, AUTO_SCORE)
            elif action.number_slot and number is not None:
                score += NUMBER_W
            kind = "keyword"

        if score <= 0:
            continue

        resolved = _resolve_args(action, candidate, number=number)
        if action.number_slot and not resolved:
            continue

        scored.append(
            MatchResult(
                command=action,
                phrase=action.id,
                score=min(1.0, score),
                kind=kind,
                resolved_args=resolved,
            )
        )

    if not scored:
        return None

    scored.sort(key=lambda r: r.score, reverse=True)
    best = scored[0]
    if best.score < CONFIRM_SCORE and best.kind != "exact":
        return None

    rivals = [r for r in scored[1:] if r.command.id != best.command.id]
    if rivals and (best.score - rivals[0].score) < AMBIGUITY_MARGIN and rivals[0].score >= CONFIRM_SCORE:
        return None

    # Compound: verb for one family + noun for another both strong
    if len(scored) >= 2 and scored[0].score >= CONFIRM_SCORE and scored[1].score >= CONFIRM_SCORE:
        ids = {scored[0].command.id, scored[1].command.id}
        if ids == {"open_terminal", "open_browser"} or (
            "close_window" in ids and any(x.startswith("open_") for x in ids)
        ):
            return None

    return best


def _resolve_args(action: Action, text: str, number: str | None = None) -> tuple[str, ...]:
    if not action.number_slot:
        return ()
    if number is None:
        number = _extract_number(_with_number_words(normalize(text)).split())
    if number is None:
        return ()
    return tuple(a.replace("$n", number) for a in action.args)


def should_auto_run(result: MatchResult) -> bool:
    if result.kind in {"exact", "prefix", "confirmed"}:
        return True
    return result.score >= AUTO_SCORE
