# Changelog

All notable changes to **voice-router** for this Omarchy voice-command setup.

## 2026-09-13 — Catalog + lexicon (DB-style, fast)

### Why

Phrase lists and nested scoring were hard to reason about. A clearer model:

1. **Actions table** — what the system can do  
2. **Lexicon table** — probable verbs/nouns → action ids  
3. **Hot path** — in-memory inverted-index lookup (dict), not scanning sentences  

### Performance

| Path | Behavior |
|------|----------|
| Hot (each F8) | Tokenize → `lexicon.get` → score → run. No YAML I/O, no `omarchy`, no LLM |
| Cold (service start) | Load `catalog/*.yaml` once into dicts |
| Offline | `scripts/seed_catalog.py` only |

### Layout

- `catalog/actions.yaml` — voice-enabled actions  
- `catalog/lexicon.yaml` — word inventory  
- Removed `commands.yaml`  
- Env `VOICE_ROUTER_CATALOG` (replaces `VOICE_ROUTER_COMMANDS`)

### Safety kept

Negation, compound speech, weak one-word crumbs → miss. Same regression suite.

---

## 2026-09-13 — Earlier keyword matcher + safety hardening

Negation / compound / leftover guards; workspace `$n`; built-in `status` action;
`once --command-only`; regression tests. Superseded by catalog + lexicon above.

### Ops

```bash
systemctl --user restart voice-router
python3 -m pytest tests/test_matcher.py -v
```
