# calibre

A Claude Code skill that keeps a calibre library tidy and gives every book one shelf on a Kobo.

Claude does the judgement and you confirm.
The writes go through calibre's own API, after a backup.

## Modes

- **shelve** (the default): finds books with no shelf yet.
  Claude proposes tags from a fixed vocabulary and one shelf each, and shows you a table.
  Nothing is written until you say yes.
- **koreader**: a one-time setup that makes [KOReader](https://koreader.rocks) on the Kobo follow the shelves.
  It places a small patch that reads the shelves calibre writes to the Kobo at each USB sync.
  After that, Send to device is the only step, and both readers get the same shelves.
- **tidy**: finds duplicate authors, odd names and duplicate books.
  Fixes are proposed, never deleted automatically.
- **suggest**: reading picks from the gaps in your own shelves.

## Install

```bash
git clone https://github.com/therealshakil/skill-calibre ~/Projects/skill-calibre
ln -s ~/Projects/skill-calibre ~/.claude/skills/calibre
mkdir -p ~/.config/calibre-skill
cp ~/Projects/skill-calibre/config.example.json ~/.config/calibre-skill/config.json
```

Then edit `~/.config/calibre-skill/config.json`:

- `library`: where your library lives.
- `vocabulary`: your tags.
- `themed_shelves`: hand-picked shelves, each with a one-line description so Claude can place new books on it.
- `shelf_rules`: broad shelves matched by tag, in order, with the last one as the catch-all.
- `region_authors`: optional author patterns per region.

Run `init` once to create the reading column:

```bash
calibre-debug -e ~/.claude/skills/calibre/calibre_tool.py -- init
```

In calibre's KoboTouch driver settings, set the collections column to `#collection`.
To add Reading List as a shelf too, set the collections template to `{#reading}`.

## Requirements

- calibre, which provides `calibre-debug` for the writes.
- Python 3 for the reads, standard library only.
- Linux, because the "is calibre open" check reads `/proc`.

## Safety

- Writes are refused while calibre has the library open.
- Each write backs up `metadata.db` to `Calibre Library backups/`, beside the library, keeping the last 20 copies.
- `--library=<dir>` points any command at a copy, so you can rehearse first.
