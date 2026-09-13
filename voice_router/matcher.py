"""Normalize transcripts and match allowlisted voice commands by keywords."""

from __future__ import annotations

import re
from dataclasses import dataclass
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

# Polite / filler words that should not drive matching.
_FILLERS = frozenset(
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
        "can",
        "could",
        "would",
        "will",
        "please",
        "just",
        "that",
        "those",
        "these",
        "of",
        "for",
        "and",
        "or",
        "want",
        "wanna",
        "need",
        "like",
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
        "page",
        "about",
        "this",
        "do",
    }
)

_PRIMARY_VERBS = frozenset(
    {
        "open",
        "launch",
        "start",
        "bring",
        "show",
        "close",
        "kill",
        "quit",
        "lock",
        "secure",
        "toggle",
        "scroll",
        "click",
        "copy",
        "paste",
        "stop",
        "cancel",
        "go",
        "switch",
        "move",
        "create",
        "make",
    }
)

# Negation / anti-intent. Matching an action while these are present is refused.
_NEGATIONS = frozenset(
    {
        "dont",
        "not",
        "never",
        "no",
        "stop",  # "stop opening…" — handled carefully with stop command
        "unlock",
        "without",
    }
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

AUTO_SCORE = 0.82
CONFIRM_SCORE = 0.72
AMBIGUITY_MARGIN = 0.12


def normalize(text: str) -> str:
    text = text.strip().lower()
    for src, dst in _CONTRACTIONS:
        text = text.replace(src, dst)
    text = _PUNCT_RE.sub(" ", text)
    text = _SPACE_RE.sub(" ", text).strip()
    return text


def _with_number_words(text: str) -> str:
    return " ".join(_WORD_NUMBERS.get(tok, tok) for tok in text.split())


def _singularize(token: str) -> str:
    return _SINGULAR.get(token, token)


def _content_tokens(text: str, *, keep_negation: bool = False) -> list[str]:
    tokens: list[str] = []
    for tok in text.split():
        tok = _WORD_NUMBERS.get(tok, tok)
        tok = _singularize(tok)
        if tok in _FILLERS and not (keep_negation and tok in _NEGATIONS):
            continue
        if tok in _NEGATIONS and not keep_negation:
            # Still record negation via separate helper; drop from content
            # unless caller asked to keep it.
            continue
        if len(tok) <= 1:
            continue
        tokens.append(tok)
    return tokens


def _negation_tokens(text: str) -> set[str]:
    found: set[str] = set()
    for tok in text.split():
        tok = _WORD_NUMBERS.get(tok, tok)
        tok = _singularize(tok)
        if tok in _NEGATIONS:
            found.add(tok)
    return found


@dataclass(frozen=True)
class Command:
    phrases: tuple[str, ...]
    action: str
    args: tuple[str, ...] = ()
    keys: tuple[str, ...] = ()
    notify: str | None = None
    id: str = ""
    verbs: tuple[str, ...] = ()
    objects: tuple[str, ...] = ()
    extras: tuple[str, ...] = ()
    require_object: bool = False
    require_verb: bool = False
    number_slot: bool = False


@dataclass(frozen=True)
class MatchResult:
    command: Command
    remainder: str = ""
    phrase: str = ""
    score: float = 1.0
    kind: str = "exact"
    resolved_args: tuple[str, ...] = ()


def _as_str_tuple(value: object) -> tuple[str, ...]:
    if not value:
        return ()
    if isinstance(value, str):
        return (normalize(value),)
    return tuple(normalize(str(v)) for v in value)  # type: ignore[union-attr]


def load_commands(path: Path) -> list[Command]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    raw = data.get("commands") or []
    commands: list[Command] = []
    for item in raw:
        phrases = _as_str_tuple(item.get("phrases") or ())
        verbs = _as_str_tuple(item.get("verbs") or ())
        objects = _as_str_tuple(item.get("objects") or ())
        extras = _as_str_tuple(item.get("extras") or ())
        cmd_id = str(item.get("id") or (phrases[0] if phrases else item.get("action", "")))
        require_object = bool(item.get("require_object", bool(objects)))
        require_verb = bool(item.get("require_verb", bool(verbs)))
        commands.append(
            Command(
                phrases=phrases,
                action=str(item["action"]),
                args=tuple(str(a) for a in item.get("args") or ()),
                keys=tuple(str(k) for k in item.get("keys") or ()),
                notify=item.get("notify"),
                id=cmd_id,
                verbs=verbs,
                objects=objects,
                extras=extras,
                require_object=require_object,
                require_verb=require_verb,
                number_slot=bool(item.get("number_slot", False)),
            )
        )
    return commands


def _all_verbs(commands: list[Command]) -> set[str]:
    verbs: set[str] = set()
    for cmd in commands:
        verbs.update(cmd.verbs)
    return verbs


def _phrase_in_text(phrase: str, text: str) -> bool:
    if not phrase:
        return False
    if " " in phrase:
        return f" {phrase} " in f" {text} "
    return phrase in text.split()


def _remove_phrase(text: str, phrase: str) -> str:
    padded = f" {text} "
    target = f" {phrase} "
    if target not in padded:
        return text
    return _SPACE_RE.sub(" ", padded.replace(target, " ", 1)).strip()


def _extract_number(tokens: list[str]) -> str | None:
    for tok in tokens:
        if tok.isdigit() and 1 <= int(tok) <= 9:
            return tok
    return None


def _hits(needles: tuple[str, ...], token_set: set[str], text: str) -> list[str]:
    found: list[str] = []
    for needle in needles:
        if " " in needle:
            if _phrase_in_text(needle, text):
                found.append(needle)
        elif needle in token_set:
            found.append(needle)
    return found


def _is_negated(normalized: str, cmd: Command) -> bool:
    neg = _negation_tokens(normalized)
    if not neg:
        return False
    # "never mind" / stop command is intentional, not negation of another action.
    if cmd.action == "notify" and cmd.id == "stop":
        return False
    if "unlock" in neg and "lock" in cmd.verbs:
        return True
    # "dont" / "not" / "never" near any actionable command
    if neg & {"dont", "not", "never", "without"}:
        return True
    return False


def _keyword_score(
    tokens: list[str],
    cmd: Command,
    known_verbs: set[str],
) -> tuple[float, tuple[str, ...]]:
    """Return (score, resolved_args)."""
    if cmd.action == "type_prefix":
        return 0.0, ()
    if not cmd.verbs and not cmd.objects and not cmd.number_slot:
        return 0.0, ()

    token_set = set(tokens)
    text = " ".join(tokens)
    resolved: tuple[str, ...] = ()

    verb_hits = _hits(cmd.verbs, token_set, text)
    object_hits = _hits(cmd.objects, token_set, text)
    extra_hits = _hits(cmd.extras, token_set, text)

    number: str | None = None
    if cmd.number_slot:
        number = _extract_number(tokens)
        if number is None:
            return 0.0, ()
        # Numbered workspace/space must mention workspace/space (or verb go/switch/move)
        place = bool(object_hits) or bool({"workspace", "space"} & token_set)
        if not place and not verb_hits:
            return 0.0, ()
        if not object_hits and place:
            object_hits = ["workspace"]
        resolved = tuple(a.replace("$n", number) for a in cmd.args)

    if cmd.require_object and not object_hits and not (cmd.number_slot and number):
        return 0.0, ()
    if cmd.require_verb and not verb_hits:
        return 0.0, ()

    speech_verbs = token_set & known_verbs
    foreign_verbs = speech_verbs - set(cmd.verbs)
    foreign_primary = foreign_verbs & _PRIMARY_VERBS
    if foreign_primary and not (set(verb_hits) & _PRIMARY_VERBS):
        return 0.0, ()
    if foreign_verbs and not verb_hits:
        return 0.0, ()

    score = 0.0
    if object_hits:
        score += 0.55
        score += min(0.10, 0.02 * max(len(o.split()) for o in object_hits))
    if verb_hits:
        score += 0.35
        if not cmd.require_object:
            score += 0.20
    if cmd.number_slot and number:
        score += 0.15
    if extra_hits:
        score += min(0.10, 0.05 * len(extra_hits))

    used: set[str] = set()
    for group in (verb_hits, object_hits, extra_hits):
        for item in group:
            used.update(item.split())
    if number:
        used.add(number)
    leftovers = [t for t in tokens if t not in used and t not in set(cmd.verbs)]
    # Competing primary verbs left over → compound command
    leftover_primary = set(leftovers) & _PRIMARY_VERBS
    if leftover_primary:
        return 0.0, ()
    # Unexplained content nouns ("open web page about terminals") → refuse
    if leftovers:
        return 0.0, ()

    return max(0.0, min(1.0, score)), resolved


def _best_keyword_match(
    candidates: list[str],
    commands: list[Command],
    *,
    min_score: float,
) -> MatchResult | None:
    known_verbs = _all_verbs(commands)
    scored: list[MatchResult] = []

    for candidate in candidates:
        if any(_is_negated(candidate, cmd) for cmd in commands if cmd.id != "stop"):
            # If negation present, only allow explicit stop phrases via exact/contained path.
            neg = _negation_tokens(candidate)
            if neg & {"dont", "not", "never", "unlock", "without"}:
                return None

        tokens = _content_tokens(candidate)
        if not tokens:
            continue
        for cmd in commands:
            if _is_negated(candidate, cmd):
                continue
            score, resolved = _keyword_score(tokens, cmd, known_verbs)
            if score <= 0:
                continue
            label = cmd.phrases[0] if cmd.phrases else cmd.id
            scored.append(
                MatchResult(
                    command=cmd,
                    remainder="",
                    phrase=label,
                    score=score,
                    kind="keyword",
                    resolved_args=resolved,
                )
            )

    if not scored:
        return None

    scored.sort(key=lambda r: r.score, reverse=True)
    best = scored[0]
    if best.score < min_score:
        return None
    # Ambiguous: two different intents close in score
    rivals = [r for r in scored[1:] if r.command.id != best.command.id]
    if rivals and (best.score - rivals[0].score) < AMBIGUITY_MARGIN and rivals[0].score >= min_score:
        return None
    return best


def _resolve_args(cmd: Command, text: str) -> tuple[str, ...]:
    if not cmd.number_slot:
        return ()
    number = _extract_number(_with_number_words(normalize(text)).split())
    if number is None:
        return ()
    return tuple(a.replace("$n", number) for a in cmd.args)


def match_command(text: str, commands: list[Command]) -> MatchResult | None:
    """Return best match: exact → prefix → tight contained → keyword score."""
    normalized = normalize(text)
    if not normalized:
        return None

    candidates = [normalized]
    alt = _with_number_words(normalized)
    if alt != normalized:
        candidates.append(alt)

    # Exact phrase
    best: MatchResult | None = None
    best_len = -1
    for candidate in candidates:
        for cmd in commands:
            if _is_negated(candidate, cmd):
                continue
            for phrase in cmd.phrases:
                if candidate == phrase and len(phrase) > best_len:
                    resolved = _resolve_args(cmd, candidate)
                    if cmd.number_slot and not resolved:
                        continue
                    best = MatchResult(
                        command=cmd,
                        phrase=phrase,
                        score=1.0,
                        kind="exact",
                        resolved_args=resolved,
                    )
                    best_len = len(phrase)
    if best is not None:
        return best

    # type_prefix
    for candidate in candidates:
        for cmd in commands:
            if cmd.action != "type_prefix":
                continue
            for phrase in cmd.phrases:
                if candidate.startswith(phrase + " ") and len(phrase) > best_len:
                    rem = candidate[len(phrase) :].strip()
                    best = MatchResult(
                        command=cmd,
                        remainder=rem,
                        phrase=phrase,
                        score=1.0,
                        kind="prefix",
                    )
                    best_len = len(phrase)
    if best is not None:
        return best

    # Contained phrase only when leftovers are empty (no compound / extra nouns)
    contained: list[MatchResult] = []
    for candidate in candidates:
        neg = _negation_tokens(candidate)
        if neg & {"dont", "not", "never", "unlock", "without"}:
            continue
        for cmd in commands:
            if cmd.action == "type_prefix" or _is_negated(candidate, cmd):
                continue
            for phrase in cmd.phrases:
                if len(phrase) < 4:
                    continue
                if not _phrase_in_text(phrase, candidate):
                    continue
                leftover = _content_tokens(_remove_phrase(candidate, phrase))
                # Verbs that belong to this command are fine leftovers ("move to space 3")
                leftover = [t for t in leftover if t not in cmd.verbs]
                leftover_primary = set(leftover) & _PRIMARY_VERBS
                if leftover_primary:
                    continue
                allowed = set()
                for item in cmd.extras:
                    allowed.update(item.split())
                leftover = [t for t in leftover if t not in allowed]
                if leftover:
                    continue
                resolved = _resolve_args(cmd, candidate if not cmd.number_slot else phrase)
                if cmd.number_slot:
                    resolved = _resolve_args(cmd, phrase) or _resolve_args(cmd, candidate)
                    if not resolved:
                        continue
                contained.append(
                    MatchResult(
                        command=cmd,
                        phrase=phrase,
                        score=0.95,
                        kind="contained",
                        resolved_args=resolved,
                    )
                )

    if contained:
        contained.sort(key=lambda r: (len(r.phrase), r.score), reverse=True)
        top = contained[0]
        rivals = [r for r in contained[1:] if r.command.id != top.command.id]
        if rivals and len(rivals[0].phrase) == len(top.phrase):
            return None
        return top

    return _best_keyword_match(candidates, commands, min_score=CONFIRM_SCORE)


def should_auto_run(result: MatchResult) -> bool:
    if result.kind in {"exact", "contained", "prefix", "confirmed"}:
        return True
    return result.score >= AUTO_SCORE


def find_command_by_id(commands: list[Command], cmd_id: str) -> Command | None:
    for cmd in commands:
        if cmd.id == cmd_id:
            return cmd
    return None
