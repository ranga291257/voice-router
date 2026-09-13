# Changelog

All notable changes to **voice-router** for this Omarchy voice-command setup.

## 2026-09-13 — Keyword matcher rewrite + safety hardening

### Why

Phrase-list + `difflib` matching did not anchor on the few words that matter
(*open* + *terminal*, *close* + *window*). Polite speech often failed or asked
for confirmation; some fuzzy guesses picked the **wrong** action.

Goal: fast local matching, **no LLM**, allowlisted actions only.

### Matching (new behavior)

Pipeline in `voice_router/matcher.py`:

1. **Normalize** — lowercase, strip punctuation, expand `don't` → `dont`, map
   number words (`three` → `3`), drop filler (`please`, `can you`, …).
2. **Exact phrase** — full utterance equals a listed `phrases:` entry.
3. **Type prefix** — `type hello world` → type the remainder.
4. **Tight contained** — known phrase appears inside speech **only if** leftover
   content is empty (or only that command’s extras/verbs). Blocks compound
   speech like “close window and open terminal”.
5. **Keyword score** — verb + object (+ optional extras / workspace number).
   - Auto-run when score ≥ `0.82` (or exact/contained).
   - Confirm when score ≥ `0.72` but below auto.
   - Ambiguous top-two intents → miss (no guess).

### Safety rules added

| Case | Behavior |
|------|----------|
| “don’t open terminal”, “do not lock screen” | **Refuse** (negation) |
| “unlock screen” | **Refuse** (anti-lock) |
| “close window and open terminal” | **Refuse** (compound) |
| Bare crumbs: “web”, “terminal”, “gpt” | **Miss** (no confirm spam) |
| “open web page about terminals” | **Miss** (unexplained leftovers) |

### Config (`commands.yaml`)

- Each intent has `id`, `verbs`, `objects`, optional `extras` / `phrases`.
- Workspaces are **one** intent `workspace_n` with `number_slot: true` and
  `args: ["workspace", "$n"]` (no nine copy-pasted blocks).
- `voice_status` uses built-in action `status` (no hardcoded
  `/home/…/voice-router-status` path).
- Close phrases notify **“Closing focused window”** (honest: `killactive`).

### Code / CLI

| Area | Change |
|------|--------|
| `voice_router/matcher.py` | Keyword scorer, negation, leftover rules, `$n` resolution |
| `voice_router/actions.py` | `status` action; validate workspace/direction; use `resolved_args` |
| `voice_router/watch.py` | Pending confirm stores command **id** + resolved args |
| `voice_router/__main__.py` | `status` subcommand; `once --command-only` (F8 mode) |
| `tests/test_matcher.py` | Regression suite (happy path, negation, misses) |

### Not changed (by design)

- F8 = command-only push-to-talk; F9 = dictation (Hypr bindings).
- No wake word, no Ollama/LLM router.
- Actions still come only from the allowlist in `commands.yaml`.

### Ops

After pulling or editing commands:

```bash
systemctl --user restart voice-router
```

Run matcher checks:

```bash
python3 -m pytest tests/test_matcher.py -v
```
