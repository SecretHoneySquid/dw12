# English rewrite of DW1's built-in text (the decomp's text/*.yaml, en_us): extract the rewritable strings with their limits, check rewrites, and patch them into a decomp tree before a build (stdlib only).
#   python dw1_ytext.py extract <out.json> [--dw1 work/dw1]       every rewritable string: key, text, width, limit
#   python dw1_ytext.py check <fixed.json ...> [--strings S]      problems, one per line; exit 1 if any
#   python dw1_ytext.py patch <dw1 root> <fixed dir> [--strings S]   rewrites en_us values in <dw1>/text (build step)
# fixed.json: {"<file>|<block>|<symbol>": "new text"}. Keys come from extract. Names (Digimon, items, techniques,
# places, cups) are not rewritten here: they live in fixed-size records or match the dialogue's names. Limits: the US
# font's characters and widths (dw1_text.py); a string at most as wide as the widest original of its block (they are
# drawn in the same place); music track names at most 24 characters (the jukebox pads them to 12 two-byte units:
# calculateMusicMenuStrings / padWithSpaces). Text is game content: outputs belong in work/out (ignored by git).
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dw1_script_asm as A  # noqa: E402
import dw1_text as X  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SKIP = {"DIGIMON_NAMES", "ITEM_NAMES", "MOVE_NAMES", "MAP_NAMES", "TOURNAMENT_NAMES", "STAT_LABELS", "ITEM_MENU_LABELS",
        "HIRAGANA_KA_ROW", "LOWERCASE_ROWS", "NAMING", "NAMING_BUTTONS", "YEAR_DAY", "SPEAKERS", "PAUSE",
        "PRESS_START", "BTL_STR_SHOUT_EXCLAMATION", "PENGUINMON_HIGHLIGHT_MARKS", "METALMAMEMON_HIGHLIGHT_MARKS"}
MAX_CHARS = {"BGM_TRACK_NAMES": 24}


def yaml_value(raw):
    """An en_us value as text (None for NULL / empty); YAML double quotes with escapes like \\0 decoded."""
    v = raw.strip()
    if v == "NULL" or v == '""':
        return None
    if v.startswith('"') and v.endswith('"'):
        return v[1:-1].encode("utf-8").decode("unicode_escape") if v.isascii() else json.loads(v)
    return v


def ascii_px(text):
    """Pixel width of an ASCII string as the US drawString shows it."""
    return X.line_px(text)


def entries(dw1):
    """[(key, en_us text, block)] of the rewritable strings, in file order."""
    out = []
    for p in sorted((Path(dw1) / "text").rglob("*.yaml")):
        if p.name == "example.yaml":
            continue
        rel = p.relative_to(Path(dw1) / "text").as_posix()
        block, sym = None, None
        for line in p.read_text(encoding="utf-8").splitlines():
            if m := re.match(r"^([A-Z_0-9]+):\s*$", line):
                block, sym = m.group(1), None
            elif m := re.match(r"^    (\w+):\s*$", line):          # strings: SYMBOL:
                sym = m.group(1)
            elif m := re.match(r"^    - name: (\w+)\s*$", line):   # entries: - name: SYMBOL
                sym = m.group(1)
            elif line.startswith("    - "):   # an unnamed entry: gen_text matches it to a named one by its text
                sym = None
            elif m := re.match(r"^      en_us: (.*)$", line):
                if block in SKIP or sym is None:
                    continue
                v = yaml_value(m.group(1))
                if v is None:
                    continue
                if chr(0) in v or "#" in v:   # buffer padding or battle colour codes: layout-bound, left alone
                    continue
                if all(k != f"{rel}|{block}|{sym}" for k, _, _ in out):   # a shared string appears once
                    out.append((f"{rel}|{block}|{sym}", v, block))
    return out


def limits(items):
    """{file|block: widest original} (block names repeat across files: MESSAGES)."""
    widest = {}
    for key, v, block in items:
        fb = key.rsplit("|", 1)[0]
        try:
            widest[fb] = max(widest.get(fb, 0), ascii_px(v))
        except KeyError:
            widest[fb] = max(widest.get(fb, 0), 999)
    return widest


def check_one(entry, new):
    probs = []
    bad = sorted({c for c in new if c not in A.CHARS})
    if bad:
        probs.append(f"characters the font does not have: {''.join(bad)!r}")
        return probs
    if not new.strip():
        probs.append("empty text")
    if ascii_px(new) > entry["max_px"]:
        probs.append(f"too wide ({ascii_px(new)} px > {entry['max_px']}): {new!r}")
    if entry["block"] in MAX_CHARS and len(new) > MAX_CHARS[entry["block"]]:
        probs.append(f"more than {MAX_CHARS[entry['block']]} characters")
    if entry["text"].startswith(" ") != new.startswith(" ") or entry["text"].endswith(" ") != new.endswith(" "):
        probs.append("keep the leading / trailing spaces as the original has them (layout)")
    return probs


def load_strings(path):
    return {e["key"]: e for e in json.loads(Path(path).read_text(encoding="utf-8"))}


def main():
    a = sys.argv[1:]
    if not a or a[0] not in ("extract", "check", "patch"):
        sys.exit("usage: dw1_ytext.py extract <out.json> | check <fixed.json ...> | patch <dw1 root> <fixed dir>")
    dw1 = Path(a[a.index("--dw1") + 1]) if "--dw1" in a else ROOT / "work/dw1"
    spath = Path(a[a.index("--strings") + 1]) if "--strings" in a else ROOT / "work/out/text/strings.json"
    if a[0] == "extract":
        items = entries(dw1)
        wide = limits(items)
        out = []
        for key, v, block in items:
            try:
                px = ascii_px(v)
            except KeyError:
                px = None   # characters the US font lacks (the original shows them oddly too)
            out.append({"key": key, "block": block, "text": v, "px": px,
                        "max_px": min(max(wide[key.rsplit("|", 1)[0]], px or 0), 244) if block not in MAX_CHARS else 244})
        Path(a[1]).write_text(json.dumps(out, indent=0), encoding="utf-8")
        print(f"{len(out)} strings in {len({e['block'] for e in out})} blocks -> {a[1]}")
    elif a[0] == "check":
        strings = load_strings(spath)
        bad, n = 0, 0
        for f in [x for x in a[1:] if x.endswith(".json") and x != str(spath)]:
            for key, new in json.loads(Path(f).read_text(encoding="utf-8")).items():
                n += 1
                if key not in strings:
                    print(f"{key}: no such string")
                    bad += 1
                    continue
                for p in check_one(strings[key], new):
                    print(f"{key}: {p}")
                    bad += 1
        print(f"{n} strings checked: {'no problems' if not bad else f'{bad} problems'}")
        sys.exit(1 if bad else 0)
    else:
        root, fixed_dir = Path(a[1]), Path(a[2])
        strings = load_strings(spath)
        fixed = {}
        for f in sorted(fixed_dir.glob("*.json")):
            fixed.update(json.loads(f.read_text(encoding="utf-8")))
        probs = [f"{k}: {p}" for k, v in fixed.items() for p in (check_one(strings[k], v) if k in strings else ["no such string"])]
        if probs:
            sys.exit("ytext: " + "; ".join(probs[:5]))
        by_file = {}
        for key, new in fixed.items():
            rel, block, sym = key.split("|")
            by_file.setdefault(rel, {})[(block, sym)] = new
        n = 0
        for rel, subs in by_file.items():
            p = root / "text" / rel
            lines = p.read_bytes().decode("utf-8").splitlines(keepends=True)   # line ends kept as they are
            block, sym, used = None, None, set()
            # unnamed entries carry the text of a named one (gen_text finds the name by the text): they follow it
            by_text = {(b, strings[f"{rel}|{b}|{s}"]["text"]): new for (b, s), new in subs.items()}
            for i, line in enumerate(lines):
                if m := re.match(r"^([A-Z_0-9]+):\s*$", line):
                    block, sym = m.group(1), None
                elif m := re.match(r"^    (\w+):\s*$", line) or re.match(r"^    - name: (\w+)\s*$", line):
                    sym = m.group(1)
                elif line.startswith("    - "):
                    sym = None
                elif line.startswith("      en_us: "):
                    if (block, sym) in subs:   # every use of a shared string
                        new = subs[(block, sym)]
                        used.add((block, sym))
                    elif sym is None and (block, yaml_value(line[13:])) in by_text:
                        new = by_text[(block, yaml_value(line[13:]))]
                    else:
                        continue
                    end = line[len(line.rstrip("\r\n")):]
                    lines[i] = "      en_us: " + json.dumps(new) + end
                    n += 1
            if set(subs) - used:
                sys.exit(f"ytext: {rel}: not found: {sorted(set(subs) - used)}")
            p.write_bytes("".join(lines).encode("utf-8"))
        print(f"ytext: {n} built-in strings rewritten")


if __name__ == "__main__":
    main()
