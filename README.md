# Voice Router — beginner guide

Control your Omarchy desktop with your voice.

You speak → the computer turns speech into text → known intents run as
commands. F8 is command-only; F9 is normal dictation.

Matching is a **catalog + lexicon** (no LLM): actions and probable words
are tables; the router looks words up in an in-memory index.

See [`CHANGELOG.md`](CHANGELOG.md) for engineering history.

---

## Plain-English picture

1. **Voxtype** — microphone → text  
2. **Voice Router** — text → allowlisted action (or miss / dictation on F9)

```text
F8 speak → voxtype transcript
        → lookup verbs/nouns in lexicon
        → join to actions table
        → run argv  |  ask yes/no  |  miss
```

---

## How matching works

| Table | File | Role |
|-------|------|------|
| Actions | [`catalog/actions.yaml`](catalog/actions.yaml) | What can run (`id`, `kind`, `args`) |
| Lexicon | [`catalog/lexicon.yaml`](catalog/lexicon.yaml) | Words → action ids (`verb` / `noun` / …) |

**Hot path (each utterance):** hash lookup only — no YAML reload, no
`omarchy` call, no fuzzy/`difflib`, no LLM. Catalog loads once at service start.

**Offline seed:** `python3 scripts/seed_catalog.py` writes
`catalog/omarchy_reference.yaml` from `omarchy commands --json` for browsing;
promote curated rows into the voice tables by hand.

---

## How to use it

1. Hold **F8**, say e.g. **open terminal**, release F8.  
2. Use **F9** for dictation into the focused window.

| Say something like… | What happens |
|---------------------|--------------|
| open terminal / command line | Terminal |
| open browser / chrome | Browser |
| open file manager | Files |
| open cursor / chatgpt | Those apps |
| open ollama / ollama webui / ollama ui | Open WebUI at localhost:3000 |
| lock screen | Lock |
| night light | Toggle night light |
| workspace three | Workspace 3 |
| close window | Close focused window |
| voice status | Health check |
| stop / never mind | No-op |

Negation (“don’t open…”) and compound (“close X and open Y”) are **refused**.

---

## Service / files

```bash
systemctl --user status voxtype voice-router ydotool
systemctl --user restart voice-router
```

| Path | Role |
|------|------|
| `catalog/actions.yaml` | Voice actions |
| `catalog/lexicon.yaml` | Word → action index |
| `voice_router/matcher.py` | Load-once index + lookup |
| `scripts/seed_catalog.py` | Offline Omarchy import |
| `~/.config/hypr/bindings.lua` | F8/F9 |
| `~/.local/state/voice-router/transcripts.log` | Transcripts |

```bash
python3 -m voice_router list
python3 -m voice_router status
python3 -m voice_router once --command-only "open terminal"
```

Env: `VOICE_ROUTER_CATALOG` → catalog directory (default: project `catalog/`).

---

## Adding a command

1. Add a row to `catalog/actions.yaml`.  
2. Add verb/noun rows in `catalog/lexicon.yaml` pointing at that `id`.  
3. `systemctl --user restart voice-router`  
4. Add a case in `tests/test_matcher.py`.

---

## Dev tests

```bash
python3 -m pytest tests/test_matcher.py -v
```

---

## Safety

Only actions in `catalog/actions.yaml` can run. Speech never becomes a free shell command.
