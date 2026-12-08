# 5. Dialogue metadata: who says what to whom

A translator (human or model) needs to know who is speaking and to whom — many languages pick pronouns, politeness
and verb forms from that. The string tables do not say it, but the game's conversation lists do.

`03_localization/scripts/convlist.py` parses `*_convlist.#mt` files inside `audio/conversations_story000.rpf`
(734 files), `conversations_story000_restofworld.rpf`, `conversations_minigame000.rpf` and `conversations.rpf`.

## PSIN layout

- From `0x08`: 16-byte section headers `{u32 tag, u32 size, u64 0xAAAAAAAA…}` until `pppppppp`; each section's
  data starts 16-byte aligned.
- 64-bit pointers: `section = q & 0xFFFFF` (1-based), `byte_offset = q >> 20` (same as `#ldbmt`).

| Tag | Record | Fields used |
| --- | --- | --- |
| `0xEDAF33B4` | conversation, 88 B | participants `ptr/count`, lines `ptr/count` (in play order) |
| `0x1638FDAA` | participant, 20 B | `u32 speaker_joaat, u32 slot, u32 voice_hash, …` |
| `0x06A04D25` | line, 64 B | `u64 strrec_ptr, u16 strrec_count, … +24 u32 speaker_slot, +28 u32 listener_slot` |
| `0x7622C7F9` | string record, 40 B | `+0 u64 audio_label_ptr, +8 u64 text_label_ptr` |

`joaat(text_label.lower())` equals the key of the line in the `#ldbmt` key table — a 100 % match.

## Result

`extract_all.py` attaches `conv_file, conv_id, turn, speaker, listener, text_label` to **152,759** dialogue rows.
381 of 968 speaker hashes resolve to names (from voice/character name lists): LUCIA 36,472 lines, JASON 36,219,
DREQUAN 2,562, RAUL 2,551, CAL 1,805, BRIAN_HEDER 1,222, DONNIE 1,019, MIA 988…

The batcher keeps each conversation together and in turn order, and sends the speaker/listener pair with every
line, so the model can keep a consistent voice per character and the right pronouns per relationship (see the
pronoun matrix in [doc 7](07-translation-pipeline.md)).
