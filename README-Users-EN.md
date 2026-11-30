# MarkFolder · User Guide (Users · English)

A five-minute read. Follow along and you're set. No technical details here.

## What it is

A document workstation that runs **only on your computer**. You open a folder and it:

- Lists your documents as a tree — click one to read it;
- When you edit and save, **the original never changes** — it creates a new version (`doc-01.md`, `doc-02.md`, …). Every edit leaves a copy, so you can look back anytime;
- Sends deleted files to a "recycle bin" you can restore from with one click. Only when *you* empty it does it go to the OS recycle bin (still recoverable).

In short: **it catches the two mistakes — "I broke it" and "I deleted it."**

## Getting started

1. Double-click **`Start-MarkFolder.vbs`** — no console window, just a clean minimal app window.
   (If nothing happens, open a terminal in this folder, run `python server.py`, then open a browser manually.)
2. Your browser opens `http://127.0.0.1:8620`. If not, type that address yourself.
3. Click **"📂 Load folder"** at the top right and pick a folder with your documents. The tree appears on the left.

> Each launch plays a 2.6-second logo animation first. On your very first run, the built-in "User Guide" opens as the first document.

## Everyday use

| I want to… | Do this |
|---|---|
| Read a document | Click it in the left tree — it renders in the center (headings, tables, code, images all work) |
| Find a document | Type a keyword in the top bar (e.g. "meeting") — the tree filters instantly |
| Edit a document | Click "Edit", make changes, click "Save version" — original stays, a new `-01` appears |
| See what changed | Click "🕘 Versions" for the timeline; pick two and "Diff" for line-by-line changes |
| Delete a document | Click "🗑 Delete" — it goes to the program bin, not gone for good |
| Undo a deletion | Open "Recycle bin", find the file, click "Restore" |
| Too many versions | Click "Compact" in the version panel — keeps the original + latest 10, moves older ones to the bin (restorable) |
| Messed up the UI | Open the "Texture" panel and click "Reset" — back to the initial look |
| Change the look | Top bar "Theme ▼" (14 themes); "Texture" for patterns and intensity; "中/EN" switches language |

## Keyboard shortcuts

- `Enter`: confirm in an input field
- `Delete`: delete the open file (to the bin)
- `Ctrl+Z`: undo the last deletion (restore from bin)
- `Esc`: exit editing / immersive mode

## What it doesn't do

- **No network, no uploads** — nothing leaves your computer except reading the folder you opened.
- **Never overwrites originals** — saving always creates a new file. Use another tool if you truly need to overwrite.
- **No accounts, no online service.**

## Security boundary (important)

MarkFolder protects **operations done through its interface**. If an AI already has terminal access to your machine and can touch files directly, that's outside its protection. It guards against *mistakes*, not against viruses, administrators, or disk failure.

## Five-minute checklist

1. Double-click `Start-MarkFolder.vbs`, browser opens — ✅ 1 min
2. Load a folder, the tree appears — ✅ 1 min
3. Open a document and read it — ✅ 30 sec
4. Edit and save once, see a `-01` appear while the original stays — ✅ 1 min
5. Delete a file, then restore it from the bin — ✅ 1 min
6. Switch a theme, see if you like it — ✅ 30 sec

All six pass? You're good to go.
