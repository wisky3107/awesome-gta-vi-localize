"""Parse GTA VI PSIN conversation lists (audio/conversations_*.rpf) to extract exact
(conversation, turn_order, speaker_hash, listener_hash, audio_label, text_label) metadata.
"""
import collections
import gzip
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gta6common as C  # noqa: E402

R = C.R
BASE_FULL = C.GAME_DIR   # original game dump (env GTA6_GAME_DIR)

TAG_LINES = 0x06A04D25
TAG_CONVS = 0xEDAF33B4
TAG_PARTS = 0x1638FDAA
TAG_STRRECS = 0x7622C7F9
TAG_STRINGS = 0x00000010


def joaat(s):
    h = 0
    for b in s.lower().encode('ascii', 'ignore'):
        h = (h + b) & 0xFFFFFFFF
        h = (h + ((h << 10) & 0xFFFFFFFF)) & 0xFFFFFFFF
        h ^= (h >> 6)
    h = (h + ((h << 3) & 0xFFFFFFFF)) & 0xFFFFFFFF
    h ^= (h >> 11)
    h = (h + ((h << 15) & 0xFFFFFFFF)) & 0xFFFFFFFF
    return h


def parse_convlist(b):
    """Parse one PSIN *_convlist.#mt blob.
    Returns list of dicts: {conv_hash, participants: {slot: (speaker_hash, voice_hash)},
                            turns: [{turn, speaker_slot, listener_slot, speaker_hash, listener_hash,
                                     labels: [(audio_label, text_label, key_hash)]}]}
    """
    if len(b) < 0x80 or b[:4] != b'PSIN':
        return []
    secs = {}
    o = 8
    idx = 1
    while o + 16 <= len(b) and b[o:o + 4] != b'pppp':
        tag, sz = struct.unpack_from('<II', b, o)
        secs[idx] = [tag, 0, sz]
        o += 16
        idx += 1
    pos = o
    while pos + 4 <= len(b) and b[pos:pos + 4] == b'pppp':
        pos += 4
    pos = (pos + 15) & ~15
    by_tag = {}
    for k in range(1, idx):
        tag, _, sz = secs[k]
        secs[k][1] = pos
        by_tag[tag] = (k, pos, sz)
        pos = (pos + sz + 15) & ~15

    if not all(t in by_tag for t in (TAG_CONVS, TAG_LINES, TAG_PARTS, TAG_STRRECS, TAG_STRINGS)):
        return []

    def get_str(q):
        si = q & 0xFFFFF
        off = q >> 20
        if si not in secs:
            return ''
        p = secs[si][1] + off
        if p >= len(b):
            return ''
        e = b.find(b'\0', p)
        return b[p:e].decode('ascii', 'replace') if e != -1 else ''

    _, c_off, c_sz = by_tag[TAG_CONVS]
    out = []
    for ci in range(0, c_sz - 87, 88):
        base_c = c_off + ci
        p_ptr = struct.unpack_from('<Q', b, base_c + 16)[0]
        p_cnt = struct.unpack_from('<H', b, base_c + 24)[0]
        l_ptr = struct.unpack_from('<Q', b, base_c + 32)[0]
        l_cnt = struct.unpack_from('<H', b, base_c + 40)[0]
        conv_hash = struct.unpack_from('<I', b, base_c + 48)[0]

        p_sec, p_rel = p_ptr & 0xFFFFF, p_ptr >> 20
        parts = {}
        if p_sec in secs:
            pb = secs[p_sec][1] + p_rel
            for pi in range(p_cnt):
                if pb + pi * 20 + 20 > len(b):
                    break
                sh, slot, vh, _, _ = struct.unpack_from('<5I', b, pb + pi * 20)
                parts[slot] = (sh, vh)

        l_sec, l_rel = l_ptr & 0xFFFFF, l_ptr >> 20
        turns = []
        if l_sec in secs:
            lb = secs[l_sec][1] + l_rel
            for li in range(l_cnt):
                if lb + li * 64 + 64 > len(b):
                    break
                base_l = lb + li * 64
                sr_ptr = struct.unpack_from('<Q', b, base_l + 0)[0]
                sr_cnt = struct.unpack_from('<H', b, base_l + 8)[0]
                spk_slot, lst_slot = struct.unpack_from('<II', b, base_l + 24)
                sr_sec, sr_rel = sr_ptr & 0xFFFFF, sr_ptr >> 20
                labels = []
                if sr_sec in secs:
                    sb = secs[sr_sec][1] + sr_rel
                    for si2 in range(sr_cnt):
                        if sb + si2 * 40 + 40 > len(b):
                            break
                        base_s = sb + si2 * 40
                        aud_ptr = struct.unpack_from('<Q', b, base_s + 0)[0]
                        txt_ptr = struct.unpack_from('<Q', b, base_s + 8)[0]
                        aud_lbl = get_str(aud_ptr)
                        txt_lbl = get_str(txt_ptr)
                        if txt_lbl:
                            labels.append((aud_lbl, txt_lbl, joaat(txt_lbl)))
                turns.append(dict(
                    turn=li,
                    speaker_slot=spk_slot,
                    listener_slot=lst_slot,
                    speaker_hash=parts[spk_slot][0] if spk_slot in parts else None,
                    listener_hash=parts[lst_slot][0] if lst_slot in parts else None,
                    labels=labels,
                ))
        out.append(dict(conv_hash=conv_hash, participants=parts, turns=turns))
    return out


CONV_ARCHIVES = [
    (r'pack\story000\story000_concat.rpf', 'audio/conversations_story000.rpf'),
    (r'pack\story000_restofworld\story000_restofworld_concat.rpf', 'audio/conversations_story000_restofworld.rpf'),
    (r'pack\shared_minigame000\shared_minigame000_concat.rpf', 'audio/conversations_minigame000.rpf'),
    ('data_concat.rpf', 'audio/conversations.rpf'),
]


def load_all_conversations(eb=None):
    """Returns list of (source_conv_file, conv_dict) across all game conversation archives."""
    eb = eb or R.Eboot(C.EBOOT_ELF)
    all_convs = []
    for rel_outer, inner_name in CONV_ARCHIVES:
        outer_path = os.path.join(BASE_FULL, rel_outer)
        if not os.path.exists(outer_path):
            continue
        target_h = C.name_hash(inner_name)
        target_h_noext = C.name_hash(inner_name.rsplit('.', 1)[0])
        with open(outer_path, 'rb') as f:
            o = R.Archive(eb, f.read(0x400000))
            ce = next((e for e in o.entries if e.name_hash in (target_h, target_h_noext)), None)
            if ce is None:
                continue
            f.seek(ce.offset)
            ctoc = f.read(min(ce.size, 0x400000))
            ca = R.Archive(eb, ctoc)
            cnames = C.load_names([e.name_hash for e in ca.entries if e.name_hash])
            for e in ca.entries:
                if e.enc is not None or e.codec != 0 or e.size < 128:
                    continue
                f.seek(ce.offset + e.offset)
                b = f.read(e.size)
                convs = parse_convlist(b)
                if convs:
                    cname = cnames.get(e.name_hash, f'0x{e.name_hash:016x}')
                    for cv in convs:
                        all_convs.append((cname, cv))
    return all_convs


MANUAL_HASH_NAMES = {
    0x00000000: 'NARRATOR_TV',
    0x87BFF09A: 'GENERIC_NPC',
    0x122EDFD1: 'BUCK_WILDER',
    0xA179D0F9: 'TMC_ANNOUNCER',
    0xFB270DDD: 'VOICEMAIL',
}


def build_speaker_dictionary(hashes_needed):
    """Resolve 32-bit JOAAT speaker hashes using manual IDs + known GTA VI cast + names.txt.gz."""
    h2n = {h: nm for h, nm in MANUAL_HASH_NAMES.items() if h in hashes_needed}
    known = [
        'JASON', 'LUCIA', 'CAL', 'BRIAN', 'LORI', 'DONNIE', 'BOOBIE', 'BOOBIEIKE', 'BOOBIE_IKE',
        'DREQUAN', 'DRE_QUAN', 'DRE', 'RAUL', 'MIA', 'TOMAS', 'TOMMY', 'ABE', 'ALDO', 'MENDEZ',
        'GIORGIO', 'KORDELL', 'VICKI', 'ROXY', 'BAELUXE', 'BAE_LUXE', 'BAELUX', 'BAE', 'KAT', 'MATTIA',
        'DUNK', 'WYMAN', 'CHASE', 'MANNY', 'FRANCISCO', 'ANDREA', 'EVELYN', 'PETE', 'YASMANI',
        'JOEY', 'KYLIE', 'DWNPLY', 'REALDIMEZ', 'JASON_DUVAL', 'LUCIA_CAMINOS', 'CAL_HAMPTON',
        'BRIAN_HEDER', 'RAUL_BAUTISTA', 'DUNK_PORTER', 'ABE_GONZALEZ', 'ALDO_MENDEZ',
        'GIORGIO_GALLO', 'KORDELL_GRANT', 'MIA_CAMINOS', 'LORI_HEDER', 'PLAYER', 'PROTAGONIST',
        'COP', 'COP1', 'COP2', 'COP3', 'GUARD', 'GUARD1', 'GUARD2', 'DISPATCH', 'BARTENDER',
        'WAITRESS', 'WAITER', 'CLERK', 'DOCTOR', 'NURSE', 'LAWYER', 'PILOT', 'DEALER', 'THUG',
        'THUG1', 'THUG2', 'SECURITY', 'HOST', 'DJ', 'ANNOUNCER', 'RADIO', 'TV', 'NARRATOR',
        'DRIVER', 'BOSS', 'MANAGER', 'RECEPTIONIST', 'PAROLE_OFFICER', 'PAROLEOFFICER',
        'STRANGER', 'MAN', 'WOMAN', 'GUY', 'GIRL', 'KID', 'MALE', 'FEMALE', 'CUSTOMER', 'SHOPKEEPER',
        'MECHANIC', 'STRIPPER', 'BOUNCER', 'CASHIER', 'OFFICER', 'DETECTIVE', 'AGENT', 'CAPTAIN',
    ]
    for w in known:
        h = joaat(w)
        if h in hashes_needed and h not in h2n:
            h2n[h] = w

    if os.path.exists(C.NAMES_GZ):
        with gzip.open(C.NAMES_GZ, 'rt', encoding='utf-8', errors='replace') as f:
            for line in f:
                p = line.split('\t', 1)[0].strip()
                base = p.rsplit('/', 1)[-1].split('.')[0]
                for cand in (base, *base.split('_')):
                    if len(cand) >= 2:
                        h = joaat(cand)
                        if h in hashes_needed and h not in h2n:
                            h2n[h] = cand.upper()
    return h2n


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    convs = load_all_conversations()
    spk_counts = collections.Counter()
    tot_turns = 0
    tot_labels = 0
    for cname, cv in convs:
        for t in cv['turns']:
            tot_turns += 1
            tot_labels += len(t['labels'])
            if t['speaker_hash'] is not None:
                spk_counts[t['speaker_hash']] += len(t['labels'])
    print(f'Total conversations: {len(convs):,}, turns: {tot_turns:,}, text labels: {tot_labels:,}')
    print(f'Unique speaker hashes: {len(spk_counts):,}')
    h2n = build_speaker_dictionary(set(spk_counts))
    resolved_lines = sum(cnt for sh, cnt in spk_counts.items() if sh in h2n)
    print(f'Resolved speakers: {len(h2n)}/{len(spk_counts)} ({resolved_lines:,}/{tot_labels:,} lines = {100*resolved_lines/max(1,tot_labels):.1f}%)')
    print('\nTop 45 speakers by line count:')
    for sh, cnt in spk_counts.most_common(45):
        nm = h2n.get(sh, '???')
        print(f'  {sh:08x}  {nm:25s} : {cnt:6,} lines')
