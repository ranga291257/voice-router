# Voice Router — beginner guide

Control your Omarchy desktop with your voice.

You speak → the computer turns speech into text → known phrases run as
commands (open apps, switch workspaces, etc.). F8 is command-only, while
F9 remains normal dictation.

You do **not** need to know Linux deeply to use this. Start with the
“How to use it” section.

For a dated list of engineering changes, see [`CHANGELOG.md`](CHANGELOG.md).

---

## Plain-English picture

Two helpers work together:

1. **Voxtype** (already on Omarchy) — listens to your microphone and
   turns speech into written words.
2. **Voice Router** (this project) — reads those words and decides:
   - “That sounds like a command I know” → do the action
   - “That’s just text” → type it where your cursor is (F9 only)

Think of voxtype as the ears, and voice-router as the brain that only
runs a short allowlist of safe commands.

Matching is **keyword-first**, not an LLM: it looks for a verb + object
(e.g. *open* + *terminal*, *close* + *window*). Exact phrases still win
when you say them cleanly; near misses auto-run when confidence is high.
Negation and compound requests are refused rather than guessed.

```text
You hold F8 and speak
        ↓
Voxtype turns speech into text
        ↓
Voice Router checks the phrase
   ├─ clear verb+object / exact phrase → run it
   ├─ medium-confidence guess         → ask “Did you mean…?” then wait for yes/no
   └─ unknown / negated / compound    → do not type; say no command matched
```

For free dictation/text entry, use **F9** instead.

---

## How matching works (design)

Order of checks in `voice_router/matcher.py`:

| Step | What it does |
|------|----------------|
| Normalize | Lowercase, strip punctuation, `don't`→`dont`, `three`→`3`, drop fillers |
| Exact | Whole utterance equals a `phrases:` entry |
| Type prefix | `type …` → type the rest of the words |
| Contained | Phrase appears inside speech only if nothing important is left over |
| Keywords | Score verb + object (+ extras / workspace number) |

**Auto-run** if exact/contained, or keyword score ≥ ~0.82.  
**Ask yes/no** if score is medium (~0.72–0.82).  
**Miss** if negated, compound, ambiguous, or too weak.

Examples:

| You say | Result |
|---------|--------|
| “open terminal” / “I want you to open a new browser” | Runs |
| “don’t open terminal” / “do not lock screen” | Refused |
| “close window and open terminal” | Refused |
| “web” or “terminal” alone | Miss (no confirm spam) |

Intents live in [`commands.yaml`](commands.yaml):

```yaml
- id: open_terminal
  verbs: [open, launch, start, bring, show]
  objects: [terminal, shell, console, "command line"]
  extras: [new]
  phrases: ["open terminal", "new terminal", ...]
  action: exec
  args: ["omarchy", "launch", "terminal"]
```

Workspaces use one entry (`workspace_n`) with `number_slot: true` and
`args: ["workspace", "$n"]` so “workspace three” becomes workspace `3`.

---

## What was set up for you

| Piece | What it means for you |
|-------|------------------------|
| Project folder | `~/Projects/voice-router` — the router code and command list |
| F8 | Command-only push-to-talk |
| F9 | Normal dictation push-to-talk |
| Voxtype config | Saves transcripts to a file the router watches |
| Voice-router service | Runs quietly in the background after login |
| Ydotool | Scroll / click when needed |
| `input` group | Permission so scroll/click can work (re-login once if those fail) |

**Note:** Super+V is left alone for Omarchy Universal Paste. Voice commands use F8.

---

## How to use it (day to day)

1. Hold **F8**.
2. Speak clearly: e.g. **open terminal**.
3. Release **F8**.
4. Wait for a **Heard: …** notification and spoken confirmation.

Tips:

- F8 is command-only. Unknown speech is **not** typed into the focused window.
- F9 is for dictation/text entry.
- Keep the mic unmuted (AirPods mute themselves sometimes).
- Short command phrases work best: “open terminal”, “workspace three”.
- You can speak naturally (“can you open a new terminal please”) when the
  verb and object are clear.

Built-in Omarchy voxtype keys:

- **F8** — hold for command-only voice control
- **F9** — hold for normal dictation
- **Super+Ctrl+X** — Voxtype toggle mode

---

## Commands you can say

| Say something like… | What happens |
|---------------------|--------------|
| open cursor | Opens Cursor |
| open chatgpt | Opens ChatGPT as an app window |
| open terminal / bring up terminal / command line | Opens a terminal |
| open browser / open chrome / bring up the web | Opens your browser |
| open file manager / open files | Opens Files (Nautilus) |
| lock screen | Locks the screen |
| night light / blue light | Toggles night light |
| power menu | Opens the Omarchy power menu |
| close window / close browser / close terminal | Closes the **focused** window |
| maximize / fullscreen | Toggles fullscreen |
| workspace one … workspace nine | Switches workspace |
| move left / move right | Moves the focused window |
| scroll up / scroll down | Scrolls |
| click | Left click |
| copy / paste | Ctrl+C / Ctrl+V |
| type hello world | Types “hello world” |
| voice status / check voice | Reports if voxtype + router are active |
| stop / cancel / never mind | Cancels / no-op notification |

With **F8**, unlisted speech is **not typed**. Clear keyword matches run
immediately. Only medium-confidence guesses ask for confirmation — say
**yes** or **no**. Use **F9** for dictation.

---

## What you should do now (checklist)

1. **Basic loop** — F8 → “open terminal” → terminal opens (words not typed).
2. **Workspace** — F8 → “workspace three”.
3. **Natural phrasing** — F8 → “I want you to open a new browser”.
4. **Negation** — F8 → “don’t open terminal” → should **not** open anything.
5. **Dictation** — F9 in an editor → speak freely → text appears.
6. **Scroll/click fail?** — Log out/in once so the `input` group applies.
7. **Browse intents** — open `commands.yaml` and skim `verbs` / `objects`.

The router starts with your desktop session; you should not need to launch it by hand.

---

## If something isn’t working

Notifications to look for:

- **Heard: …** — what speech-to-text produced  
- **Opening terminal** / **Typing: …** — what ran  
- **No command matched** — F8 mode, nothing allowlisted  

```bash
systemctl --user status voxtype voice-router ydotool
```

| Problem | What to try |
|---------|-------------|
| Waves show, then silence | Empty “Heard:” → speak closer/louder |
| Heard the wrong words | Shorter phrase; try once more |
| F8 does nothing | `omarchy menu keybindings --print` for F8 bindings |
| Scroll/click fail | Log out/in; confirm `ydotool` is active |

```bash
systemctl --user restart voice-router
```

---

## Adding or changing a voice command

1. Open [`commands.yaml`](commands.yaml).
2. Copy an existing block.
3. Set `id`, `verbs:`, and `objects:` (what you say).
4. Optionally add exact `phrases:` for common wordings.
5. Keep `action:` / `args:` like a similar command unless you know the Omarchy/Hypr API.
6. Save, then: `systemctl --user restart voice-router`
7. Prefer adding a line to `tests/test_matcher.py` for the new phrasing.

Only intents listed there can run system actions. Speech never becomes a free shell command.

---

## Project layout

| Path | Role |
|------|------|
| `commands.yaml` | Allowlisted intents (verbs/objects/phrases → actions) |
| `voice_router/matcher.py` | Normalize + match (no LLM) |
| `voice_router/watch.py` | Tail transcripts; confirmation yes/no |
| `voice_router/actions.py` | Run hypr / exec / wtype / ydotool / status |
| `voice_router/__main__.py` | CLI: `watch`, `once`, `list`, `status` |
| `tests/test_matcher.py` | Regression tests |
| `systemd/voice-router.service` | Example user unit (installed copy under `~/.config/systemd/user/`) |
| `CHANGELOG.md` | What changed and why |
| `~/.config/voxtype/config.toml` | Voxtype / mic settings |
| `~/.config/hypr/bindings.lua` | F8/F9 bindings |
| `~/.local/state/voice-router/transcripts.log` | Spoken lines |

CLI examples:

```bash
python3 -m voice_router list
python3 -m voice_router status
python3 -m voice_router once --command-only "open terminal"
python3 -m voice_router watch
```

---

## What’s *not* included yet (on purpose)

- No always-listening wake word (“Computer…”)
- No ChatGPT / local LLM deciding what to do
- Negation and compound commands are refused, not interpreted as multi-step plans
- No “find the file I worked on yesterday” style requests

Current design: **F8 command-only + keyword allowlist + confirmation for uncertain matches + F9 dictation**.

---

## Dev tests

```bash
python3 -m pytest tests/test_matcher.py -v
```

Without pytest installed, you can still import and call `match_command` from a short script; the assertions live in `tests/test_matcher.py`.

---

## Safety in one sentence

Voice can only run the short list of actions in `commands.yaml`; everything
else is ignored in F8 mode, or typed as text in F9 mode.
