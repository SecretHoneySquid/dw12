# English rewrite of DW1's dialogue: style guide

The US release of Digimon World is known for its clumsy English. The rewrite keeps the game as it is and fixes the
language. The text itself is game content: everything extracted or rewritten lives in `work/out/text` (ignored by
git). This guide and the tools are ours.

## Goal

Natural, grammatical, friendly English that reads like a well-localised late-90s monster-raising game.

- **Keep the meaning.** Every hint, direction, price, time, requirement, number, name and plot point stays. Don't add
  facts, jokes or lore that aren't there. When a line is ambiguous, prefer the reading that fits the scene (the
  script copy shows who speaks, the menu choices and where the jumps go).
- **Fix the language.** Grammar, tense, articles, plurals, word order, literal translations, run-on sentences,
  missing words, typos, and punctuation like ` ,` or `,.` If the original reads as a non-sequitur, make it say what
  the scene needs.
- **Keep voices.** Jijimon is a kind, slightly rambling elder; villains are villains; small Digimon can sound
  childish; a Digimon with a speech quirk (a catchphrase, an ending, a stutter) keeps it, but readable. Don't make
  everyone sound the same.
- **Keep the tone.** Light, warm, a bit silly where the game is silly. No modern slang, no swearing, no memes.
- **Leave good lines alone.** Only include boxes you actually change. A box that is already fine is not an edit.

## Second pass: context first (2026-10-27)

The first pass fixed grammar line by line and left lines that are grammatical but make no sense in their scene; the
user, playing it: "Keep what they say, just make it make sense." So every box is read as part of its scene: who is
speaking (the annotated copies `work/out/text/scripts_ctx/NNN.txt`, made by `work/tools/dw1_speakers.py`, name the
Digimon behind each speaker id), to whom, what just happened (battles, warps, walks, menus and their jumps) and what
comes next. A line has to answer what was said before it, use the right people (me / us / you, one or several) and
match what the script does. Good lines stay as they are. Each batch's changes are logged with the reason in
`work/out/text/review_v2/`.

## Names

`work/out/text/glossary.txt` lists the Digimon, techniques, items, places and tournament cups. Digimon, technique,
place and cup names are written exactly as listed. Items have short menu names (`sm.recovery`); in dialogue write the
item's full name naturally (`Small Recovery`, `MP Floppy`) and keep it consistent within a scene. The player
character is "the Tamer"; their name is the control unit `{0500}`, the partner's is `{0600}`. File City, File Island,
Jijimon, Analogman, Machinedramon, Digivice, Tamer, Digimon (plural too: "two Digimon"), Bits (money).

## House rules (settled in the consistency pass)

- Money: "Bits", amounts as digits without commas ("500 Bits", "1800 Bits"); in a too-narrow fixed box, drop
  "Bits" rather than spell the number out. Prices and stat changes as digits ("Offense went up by 3!").
- "item" / "items" lowercase in prose; capitals only in names (Item Shop, Item Keeper) and the Items menu.
- Names exactly as in the glossary, including the game's own spellings (Metalic Cup, H-Kabuterimon).
- When the text contradicts what the script or code does (a stat, a number of days), the text follows the code;
  list such changes for review.

## The text format

- `|` starts a new line inside the box. A box shows **3 lines** under a speaker's name (4 when the narrator speaks,
  owner `0xFF`). The checker knows each box's limit.
- A line is at most **232 pixels**: capitals and `+ - =` are 12 px, most lowercase letters and digits 8, `f` `j` 6,
  `i` `l` 4, space 4, `. , ! ' : ;` 5. Roughly 30 characters of mixed text.
- Allowed characters: `A-Z a-z 0-9`, space and `! ' , - . : ; ? + =`. **Not** available: `"` ( ) / & % * … — ’ and
  accented letters. Use `...` for an ellipsis, `-` for a dash, `'` for apostrophes and for quoting (`'Chained
  Melon'`).
- **Control units** `{xxxx}` must all stay, in the same order: `{0106}`...`{0101}` colour a word (keep them around the
  same word), `{0500}` Tamer's name, `{0600}` partner's name, `{0104}`, `{0105}`, `{0107}`, `{010a}` other colours,
  `{81a2}` the triangle button, `{07..}`, `{08..}`, `{09..}` insert a Digimon, technique or item name, `{04..}`
  `{0a00}` `{1000}` etc. insert numbers. Treat a name unit as about 6 capitals wide.
- A box may become **several boxes** (pages) when the better English doesn't fit: give a list
  `["page one", "page two"]`. Not allowed for menus (`SELECT`) or boxes in sections that size their own box; the
  checker says so.
- **Menus** (`SELECT`) keep exactly the same number of options in the same order, one per line.

## Workflow

1. Read the script copies `work/out/text/scripts/NNN.txt` for your scripts: sections, speakers (`SET_DIALOG_OWNER`:
   `0xFD` is the Tamer, `0xFF` the narrator, other numbers the Digimon on the map), menus and jumps, with each box's
   id in brackets.
2. Write `work/out/text/fixed/NN.json`: `{"178:2": "New line one.|Line two.", "178:0": ["page", "page"]}`.
3. Run `python -I work/tools/dw1_text.py check work/out/text/fixed/NN.json` and fix every problem it lists (font,
   width, lines, control units, and each script's size: script 0, the map heads, has only about 300 bytes to grow,
   so keep its boxes about as long as they were).
