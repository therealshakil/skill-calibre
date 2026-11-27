---
name: calibre
description: Look after a calibre ebook library and the shelves on a Kobo that syncs from it. Modes are shelve (tag new books and give each one a shelf), koreader (mirror the shelves into KOReader's collections on the Kobo), tidy (find duplicate authors and books) and suggest (books to add, from the gaps in the library's own shelves). Use when the person mentions calibre, their ebooks, Kobo shelves, KOReader collections, adding books, /calibre or /shelve, or asks for reading suggestions from their library.
---

# calibre

Every book sits on exactly one shelf: the `shelf_column`, usually `#collection`.
The Kobo driver turns that column into shelves.
Tags come from a fixed vocabulary.

All rules live in the config.
It's at `~/.config/calibre-skill/config.json`, or `config.example.json` beside this file if that doesn't exist.
Read the config first, including its `notes`, which hold this library's own rules.

The helper is `~/.claude/skills/calibre/calibre_tool.py`.
Reads run as `python3 -I <helper> <cmd>`.
Writes run as `calibre-debug -e <helper> -- <cmd>`, and the `--` is needed.
Writes go through calibre's own API, never raw SQL.
They're refused while calibre has the library open, and each one backs up `metadata.db` to a `Calibre Library backups` folder beside the library, keeping the last 20 copies.
Use one command per call, with no `cd`, chaining, `$vars` or command substitution.

## Mode: shelve (the default)

1. Run `python3 -I ~/.claude/skills/calibre/calibre_tool.py pending`.
   It lists the books with no shelf, along with their old tags, blurb and a rule-based suggestion.
   It also lists shelved books whose tags drifted outside the vocabulary, usually after calibre's "Download metadata", marked `drift`.
   For those, the suggestion keeps the book's own vocabulary tags and shelf and drops the strays.
   Don't table them one by one: say how many drifted, and fold the cleanup into the same yes.
   If the list is empty, say so in one line and stop.
2. Decide each book, starting from the suggestion.
   The rules only know the authors in `region_authors`, so use what you know about each book and its author too.
   Check the `themed_shelves` descriptions first, then fall back to the `shelf_rules` shelves.
   Only use tags from the vocabulary.
   News books go to `news_shelf` with no tag changes.
3. Show one compact table: title, author, shelf and tags, with anything uncertain marked.
   Ask one plain question and wait.
   The person may change rows, approve everything, or come back later.
4. Write the agreed decisions to `~/.claude/skills/calibre/runs/decisions.json`,
   in the format `{"<id>": {"tags": [...], "shelf": "...", "reading": false}}`.
   Leave out any key you're not changing.
5. Run `python3 -I ~/.claude/skills/calibre/calibre_tool.py running`.
   If calibre is open, say once that it needs closing for the write.
   Then wait, with no timer and no reminders.
6. Run `calibre-debug -e ~/.claude/skills/calibre/calibre_tool.py -- apply ~/.claude/skills/calibre/runs/decisions.json`.
   Report the counts and the backup path in a line or two.
7. Run `python3 -I ~/.claude/skills/calibre/calibre_tool.py koreader`, so KOReader's collections move with the shelves.
   Pass on its one line.
   If the Kobo isn't connected, say once that `/calibre koreader` catches KOReader up next time it is.
   The Kobo's own shelves follow when calibre next connects to the Kobo.
8. If you placed a new author by your own judgement, add them to `region_authors` in the user config so the rules learn.
   If that config lives in a git repo, commit and push it.

A new shelf goes in `themed_shelves`, which Claude places by judgement, or in `shelf_rules`, which are matched by tags.
Rules are checked in order, first match wins, and the last rule is the catch-all.

## Mode: koreader

KOReader keeps its own collections and can't see the Kobo's shelves.
This mode mirrors them: one KOReader collection per shelf, plus the reading list, for the books on the Kobo.

Run `python3 -I ~/.claude/skills/calibre/calibre_tool.py koreader` and pass on its one line.
It only reads calibre, so calibre can stay open.
It writes a shelf list to the Kobo and a small KOReader patch that applies it when KOReader next opens.
The patch replaces only collections named after a shelf; favourites and the person's own collections stay.
Books calibre sent since its last sync with the Kobo join on the next run.

## Mode: tidy

Run `python3 -I ~/.claude/skills/calibre/calibre_tool.py survey`.
Report possible duplicate authors, odd names, possible duplicate books and stray tags, then propose fixes as a short list.
An author merge is a rename to the existing name through calibre's API (`rename_items`), done with a small `calibre-debug` script, and only after a yes.
Never delete a book without a yes. Agreed removals go to calibre's trash bin (`remove_books(..., permanent=False)`); to keep both formats of a duplicate, move one onto the other first with `add_format`.
Books the person confirms are not duplicates go in `not_duplicates` in the config (lists of book ids), so tidy stops showing them.
Show the duplicates, and the person decides which copy stays.

## Mode: suggest

Run `pending --all` to get the shape of the library.
Find the gaps in its own threads: a shelf's canon missing a key book, or an author with only one title on a shelf.
Give one or two picks per shelf, each with a reason of half a line.
Check that each title isn't already in the library.
If you're unsure a book exists under that title, say so.

## Voice

Calm and plain.
State what's true, then stop.
No urgency, no `!`, and no "want me to…" closers.
An empty pending list is good news.
