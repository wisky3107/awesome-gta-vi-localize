# 7. Translation pipeline

About 580,000 strings is too much to translate by hand and too much to trust to one model call at a time. The
pipeline in `03_localization/scripts/` is built so that cheap or small models produce usable output:
everything a model could break is checked by code, and failed lines go back to the model with the error.

## Steps

```bat
python -I 03_localization\scripts\extract_all.py       :: corpus + speaker/listener + tiers
python -I 03_localization\scripts\prepare_batches.py   :: batches per tier, conversations kept together
python -I 03_localization\scripts\translate_worker.py --tier P1_UI_MENU --api-base <OpenAI-compatible URL> --model <model> --workers 8
python -I 03_localization\scripts\merge_and_import.py --validate-only
```

`translate_worker.py` talks to any OpenAI-compatible endpoint (Ollama, DeepSeek, OpenRouter, Gemini, OpenAI…),
resumes from per-batch checkpoints, `--limit N` tries a few batches first, `--retry-partial` re-runs batches that
still had failing lines, `--export-batch-jsonl` writes a Batch API file instead of calling the API.

## Tiers

| Tier | Rows | Content |
| --- | ---: | --- |
| `P1_UI_MENU` | 52,537 | `settings`, `global` (UI/HUD/menus), `idb_*` (shops, weapons, vehicles, clothing), minigame UI |
| `P2_MAIN_STORY` | 96,422 | main story objectives and dialogue, with speaker/listener and turn order |
| `P3_SIDE_MISSIONS` | 152,970 | side missions, strangers, random events |
| `P4_SOCIAL_MEDIA` | 27,859 | Snapmatic, TV, clubs, arcade, radio |
| `P5_PED_AMBIENT` | 242,482 | street, police and passer-by lines |
| `P6_SKIP_NONTEXT` | 7,271 | empty, numbers/codes, leaderboard initials — skipped |

Do P1 first: you can build and test the UI on the console long before the dialogue is done.

## What keeps weak models honest

- **Tag guard** (`tag_guard.py`): game tokens (`~INPUT_xxx~`, `~s~`, `~HUD_COLOUR_x~`, `%s`, `%1$d`…) are replaced
  by `[T0]`, `[T1]`… before the model sees the text and restored after. A line whose tags do not come back exactly
  is rejected.
- **Validation per line**: tags, characters missing from the font glyph list, untranslated English left in the
  output, style rules. Rejected lines are sent back with the reason (up to `--max-retries`), the rest is kept.
- **Personas** (`personas/characters.json`): short profiles of the main characters (from public wiki pages) —
  how each one talks.
- **Pronoun matrix** (`personas/pronoun_matrix.json`): for each speaker → listener pair, how they address each
  other. Essential for languages where pronouns depend on age, rank and intimacy (Vietnamese, Thai, Korean,
  Japanese, Indonesian…). Speaker/listener come from [doc 5](05-dialogue-metadata.md).
- **Style rules** (`personas/humanizer_vi.md`): a list of "AI-sounding" patterns to avoid, adapted from
  blader/humanizer. Write one for your language; it made the biggest difference in how natural the dialogue
  reads.
- **Glossary** (`glossary.csv`): fixed translations for names, places, items and UI terms. Keep proper names
  (Lucia, Jason, Vice City) in English unless your players expect otherwise.

The files in `03_localization/personas/` and `glossary.csv` are the Vietnamese versions — use them as templates.

## Choosing a model

Run the same 20–30 batches (one dialogue tier, one UI tier) through each candidate and read the output, not only
the pass rate. What we saw for Vietnamese:

- A DeepSeek v4.1 "flash" class model passed every check, kept the GTA tone (swearing, slang) and the right
  pronouns, and was cheap enough for 580k lines. We ran the whole game on one model family for a consistent voice.
- Some models confused pronoun pairs or **softened/censored** the dialogue — unusable for GTA.
- The pipeline was designed so small local models (via Ollama) can run it too; we did not use one for the
  final build, so test their dialogue quality yourself.

Expect ~1.5 % of batches to end `PARTIAL` (one or two lines failing after all retries); re-run them with
`--retry-partial` or a stronger model at the end of each tier.

## Validate before you build

`merge_and_import.py --validate-only` merges all batches and checks every row again (tags, glyphs, style) plus
the `#ldbmt` limits per table. Fix everything it reports before repacking; a single bad tag can crash a mission.
