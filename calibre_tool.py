"""calibre skill helper. Reads with plain Python; writes only through calibre's own API.

Config: ~/.config/calibre-skill/config.json if present, else config.example.json beside this file.

Read-only (python3 -I calibre_tool.py <cmd>):
  pending [--all]        books with no shelf, plus shelved books whose tags drifted outside the
                         vocabulary (marked "drift"), as JSON with a suggestion each; --all lists every book
  survey                 possible duplicate authors and books
  running                print "open" if the calibre app or server is running
  koreader               mirror the shelves (and reading list) into KOReader on a connected Kobo:
                         writes .adds/koreader/settings/calibre-shelves.json and the patch that
                         applies it when KOReader next opens; never touches metadata.db

Writes (calibre-debug -e calibre_tool.py -- <cmd> ...), refused while calibre has the library open:
  apply <decisions.json> set tags / shelf / reading list; backs up metadata.db first
  views                  (re)write the virtual libraries from config
  init                   one-time: create the reading column if missing

Any command takes --library=<dir> to point at another library (e.g. a test copy).
decisions.json: {"<book id>": {"tags": [...], "shelf": "Name", "reading": true|false}}
Keys left out of a book's entry are left as they are.
"""
import json, os, re, sys, sqlite3, shutil, unicodedata, datetime
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
_user_cfg = os.path.expanduser("~/.config/calibre-skill/config.json")
CFG_PATH = _user_cfg if os.path.exists(_user_cfg) else os.path.join(HERE, "config.example.json")
CFG = json.load(open(CFG_PATH))
LIB = os.path.expanduser(next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--library=")),
                              CFG["library"]))
sys.argv = [a for a in sys.argv if not a.startswith("--library=")]

AX = CFG["vocabulary"]
VOCAB = [t for axis in AX.values() for t in axis]
SHELVES = list(CFG["themed_shelves"]) + [r["shelf"] for r in CFG["shelf_rules"]]
FICTION_TAGS = set(AX["form"][:2]) | set(AX["mode"])  # novel, stories + every mode


# ---------- shared ----------
def calibre_open():
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            argv = open(f"/proc/{pid}/cmdline", "rb").read().split(b"\0")
        except OSError:
            continue
        if argv and os.path.basename(argv[0].decode(errors="ignore")) in ("calibre", "calibre-server"):
            return True
    return False


def ro():
    return sqlite3.connect(f"file:{LIB}/metadata.db?mode=ro", uri=True)


def col_table(c, lookup):
    row = c.execute("select id from custom_columns where label=?", (lookup.lstrip("#"),)).fetchone()
    return f"custom_column_{row[0]}" if row else None


# ---------- rules ----------
def is_fiction(t):
    return bool(set(t) & FICTION_TAGS) and "memoir" not in t


def rule_shelf(t):
    """First matching rule in config.shelf_rules wins."""
    t, fic = set(t), is_fiction(t)
    for r in CFG["shelf_rules"]:
        if "fiction" in r and r["fiction"] != fic: continue
        if r.get("any") and not t & set(r["any"]): continue
        if r.get("all") and not set(r["all"]) <= t: continue
        if r.get("none") and t & set(r["none"]): continue
        return r["shelf"]
    return CFG["shelf_rules"][-1]["shelf"]


def suggest(title, authors, old_tags, fmts):
    blob = " | ".join(old_tags + [title]).lower()
    t = set()
    for tag, pat in CFG["keyword_rules"]:
        if re.search(pat, blob, re.I): t.add(tag)
    for region, pat in CFG.get("region_authors", {}).items():
        if pat and re.search(pat, authors, re.I): t.add(region)
    if CFG.get("religious_authors") and re.search(CFG["religious_authors"], authors, re.I):
        t.add("religion")
    if fmts and re.search(r"CBZ|CBR", fmts): t.add("graphic")
    fic = bool(re.search(r"fiction|novel|literary(?! criticism)|classics", " | ".join(old_tags), re.I)) \
        and "nonfiction" not in blob
    if fic and not t & set(AX["form"]): t.add("novel")
    if fic and not t & set(AX["mode"]): t.add("literary")
    if fic: t.discard("history")
    return sorted(t), rule_shelf(t)


# ---------- read commands ----------
def cmd_pending(show_all):
    c = ro()
    st = col_table(c, CFG["shelf_column"])
    q = f"""select b.id, b.title,
      (select group_concat(a.name, ' & ') from books_authors_link l join authors a on a.id=l.author where l.book=b.id),
      (select group_concat(t.name, ' || ') from books_tags_link l join tags t on t.id=l.tag where l.book=b.id),
      (select v.value from books_{st}_link l join {st} v on v.id=l.value where l.book=b.id),
      (select group_concat(format) from data where book=b.id),
      (select substr(text, 1, 400) from comments where book=b.id)
      from books b order by b.id"""
    out = {}
    for i, title, authors, tags, shelf, fmts, blurb in c.execute(q):
        old = [x for x in (tags or "").split(" || ") if x]
        if CFG.get("news_tag") in old:
            if not shelf:
                out[i] = {"title": title, "news": True, "suggest": {"shelf": CFG["news_shelf"]}}
            continue
        stray = [x for x in old if x not in VOCAB]
        if shelf and stray and not show_all:
            # shelved, but tags drifted back (e.g. after "Download metadata"): keep its own tags + shelf
            out[i] = {"title": title, "authors": authors, "drift": stray, "current_shelf": shelf,
                      "suggest": {"tags": sorted(x for x in old if x in VOCAB), "shelf": shelf}}
            continue
        if shelf and not show_all: continue
        tg, sh = suggest(title, authors or "", old, fmts)
        out[i] = {"title": title, "authors": authors, "old_tags": old, "current_shelf": shelf,
                  "blurb": re.sub(r"<[^>]+>", " ", blurb or "")[:300].strip(),
                  "suggest": {"tags": tg, "shelf": sh}}
    print(json.dumps(out, ensure_ascii=False, indent=1))


def norm(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return " ".join(sorted(w for w in re.findall(r"[a-z]+", s) if len(w) > 1))


def cmd_survey():
    c = ro()
    g = defaultdict(list)
    for n, b in c.execute("select a.name, count(l.book) from authors a join books_authors_link l on l.author=a.id group by a.id"):
        g[norm(n)].append(f"{n} ({b})")
    print("Possible duplicate authors:")
    for v in g.values():
        if len(v) > 1: print("  " + " | ".join(v))
    for n, b in c.execute("select name, count(*) from authors a join books_authors_link l on l.author=a.id "
                          "where name like '%|%' or name like '%;%' or (name = upper(name) collate binary and length(name) > 3) group by a.id"):
        if re.search(r"\| (Jr|Sr|II|III|IV)\.?$", n): continue  # "Name, Jr." is stored as "Name| Jr."
        print(f"  odd name: {n} ({b})")
    news = CFG.get("news_tag", "News")
    g = defaultdict(list)
    for i, t in c.execute("select id, title from books where id not in (select book from books_tags_link l "
                          "join tags t on t.id=l.tag where t.name=?)", (news,)):
        if re.search(r"#\d+$", t): continue  # numbered series issues
        g[norm(re.split(r"[:(\[]", t)[0])].append(f"#{i} {t[:60]}")
    print("Possible duplicate books:")
    known = [set(x) for x in CFG.get("not_duplicates", [])]
    for v in g.values():
        ids = {int(x.split()[0][1:]) for x in v}
        if len(v) > 1 and not any(ids <= k for k in known): print("  " + " | ".join(v))
    stray = [n for (n,) in c.execute("select name from tags") if n not in VOCAB and n != news]
    print(f"Tags outside the vocabulary: {len(stray)} (news-source tags are expected)")


# ---------- KOReader ----------
def kobo_mount():
    user = os.path.basename(os.path.expanduser("~"))
    for m in (CFG.get("kobo_mount"), f"/media/{user}/KOBOeReader", f"/run/media/{user}/KOBOeReader"):
        if m and os.path.isdir(os.path.join(m, ".kobo")):
            return m
    return None


def cmd_koreader():
    m = kobo_mount()
    if not m:
        print("The Kobo isn't connected, so KOReader's shelves weren't touched.")
        return
    ko = os.path.join(m, ".adds", "koreader")
    if not os.path.isdir(ko):
        print("KOReader isn't on this Kobo, so there's nothing to update.")
        return
    try:
        on_device = json.load(open(os.path.join(m, "metadata.calibre"), encoding="utf-8"))
    except (OSError, ValueError):
        print("calibre hasn't synced this Kobo yet, so there's no book list to match. Nothing was changed.")
        return
    lpath = {b["uuid"]: b["lpath"] for b in on_device if b.get("uuid") and b.get("lpath")}

    c = ro()
    st, rt = col_table(c, CFG["shelf_column"]), col_table(c, CFG.get("reading_column", ""))
    reading = f"(select v.value from books_{rt}_link l join {rt} v on v.id=l.value where l.book=b.id)" if rt else "null"
    q = f"""select b.uuid, b.author_sort, b.sort,
      (select v.value from books_{st}_link l join {st} v on v.id=l.value where l.book=b.id), {reading}
      from books b"""
    shelves = defaultdict(list)
    for uuid, asort, tsort, shelf, rd in c.execute(q):
        p = lpath.get(uuid)
        if not p: continue
        item = ((asort or "").lower(), (tsort or "").lower(), "/mnt/onboard/" + p)
        for name in (shelf, rd):
            if name: shelves[name].append(item)
    out = {name: [i[2] for i in sorted(v)] for name, v in sorted(shelves.items())}

    settings = os.path.join(ko, "settings")
    os.makedirs(settings, exist_ok=True)
    dst = os.path.join(settings, "calibre-shelves.json")
    with open(dst + ".tmp", "w", encoding="utf-8") as f:
        json.dump({"shelves": out}, f, ensure_ascii=False, indent=1)
    os.replace(dst + ".tmp", dst)
    os.makedirs(os.path.join(ko, "patches"), exist_ok=True)
    shutil.copyfile(os.path.join(HERE, "koreader", "2-calibre-shelves.lua"),
                    os.path.join(ko, "patches", "2-calibre-shelves.lua"))
    books = len({p for v in out.values() for p in v})
    print(f"KOReader: {len(out)} shelves, {books} books. They'll be under Collections next time KOReader opens.")


# ---------- write commands (calibre-debug only) ----------
def open_db():
    if calibre_open() and os.path.realpath(LIB) == os.path.realpath(os.path.expanduser(CFG["library"])):
        print("calibre is open. Close it when you're ready, then run this again. Nothing was changed.")
        sys.exit(2)
    from calibre.library import db
    return db(LIB).new_api


def backup():
    d = os.path.join(os.path.dirname(os.path.realpath(LIB)), "Calibre Library backups")
    os.makedirs(d, exist_ok=True)
    dst = os.path.join(d, f"metadata-{datetime.datetime.now():%Y%m%d-%H%M%S}.db")
    shutil.copy2(os.path.join(LIB, "metadata.db"), dst)
    for f in sorted(os.listdir(d))[:-20]:  # keep the last 20
        os.remove(os.path.join(d, f))
    return dst


def cmd_apply(path):
    dec = {int(k): v for k, v in json.load(open(path)).items()}
    bad = []
    for b, v in dec.items():
        for t in v.get("tags", []):
            if t not in VOCAB: bad.append(f"#{b} tag '{t}' is not in the vocabulary")
        if "shelf" in v and v["shelf"] not in SHELVES: bad.append(f"#{b} shelf '{v['shelf']}' is not a known shelf")
    if bad:
        print("Not applied. These need a look first:\n  " + "\n  ".join(bad))
        sys.exit(1)
    d = open_db()
    print("backup:", backup())
    tags = {b: v["tags"] for b, v in dec.items() if "tags" in v}
    shelf = {b: v["shelf"] for b, v in dec.items() if "shelf" in v}
    reading = {b: (CFG["reading_value"] if v["reading"] else None) for b, v in dec.items() if "reading" in v}
    if tags: d.set_field("tags", tags)
    if shelf: d.set_field(CFG["shelf_column"], shelf)
    if reading: d.set_field(CFG["reading_column"], reading)
    print(f"done: tags {len(tags)}, shelves {len(shelf)}, reading list {len(reading)}")


def cmd_views():
    d = open_db()
    d.set_pref("virtual_libraries", CFG["virtual_libraries"])
    print("virtual libraries:", ", ".join(CFG["virtual_libraries"]))


def cmd_init():
    d = open_db()
    if CFG["reading_column"] not in d.field_metadata.custom_field_keys():
        d.create_custom_column(CFG["reading_column"].lstrip("#"), "Reading", "text", False)
        print("created", CFG["reading_column"])
    else:
        print(CFG["reading_column"], "already exists")


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a: print(__doc__); sys.exit(0)
    if a[0] == "running":
        print("open" if calibre_open() else "closed"); sys.exit(0)
    {"pending": lambda: cmd_pending("--all" in a), "survey": cmd_survey, "koreader": cmd_koreader,
     "apply": lambda: cmd_apply(a[1]), "views": cmd_views, "init": cmd_init}[a[0]]()
