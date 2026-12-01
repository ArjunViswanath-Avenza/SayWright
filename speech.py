"""Spoken sentences -> the command the rules know. Speech is conversational ("So, give it new skin with ...",
"Center, align the text box which I've selected", "FLX main") and speech-to-text repeats numbers ("size 1515").
Rules match from the start of a sentence, so a filler word alone sent a command to the local model (about 3 minutes
each, 2026-11-05..24 logs: all 6 spoken commands). Cleaning is shown to the user before anything runs.

    clean(text, ids) -> (cleaned text, [what changed])
"""
import re

FILLERS = r"(?:so|okay|ok|um+|uh+|er+|hmm+|alright|all right|right(?=\s*,(?!\s*align))|now|well|and|then|also|yeah|yes|hey|please|" \
          r"can you|could you|would you|will you|can we|could we|i want to|i want you to|i need to|i need you to|" \
          r"i would like to|i'd like to|let's|let us|go ahead and|just)"
LEAD = re.compile(rf"^(?:\s*{FILLERS}\b[\s,.!]*)+", re.I)
# "the text box which I've selected", "the one I selected", "that I have selected" -> "this"
SELECTED = re.compile(r"\b(?:the|that|this)\s+(?:[a-z]+\s+){0,2}?(?:which|that)?\s*(?:i'?ve|i have|i|you'?ve|you have)\s+(?:just\s+)?(?:selected|picked|clicked|chosen)\b"
                      r"|\b(?:the\s+)?(?:selected|current)\s+(?:one|widget|item|thing)\b", re.I)
# "size 1515", "radius 1212": a number said once, written twice
TWICE = re.compile(r"\b(size|radius|corners?|width|height|border width|top|left|right|bottom|blur|spread|px|dp)\s+(\d{1,3})\2\b", re.I)
SHOULD = re.compile(r"\b(?:should be|should become|must be|needs to be|has to be|equal to|equals|as)\s+(?=\d|#?[0-9a-f]{6}\b)", re.I)
NUMBERS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
           "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
           "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "twenty four": 24, "thirty": 30, "thirty two": 32,
           "forty": 40, "forty eight": 48, "fifty": 50, "sixty": 60, "hundred": 100}
NUMBER_AFTER = re.compile(r"\b(size|radius|corners?|width|height|top|left|right|bottom|blur|spread|border width)\s+(?:(?:to|of|is|at)\s+)?(" +
                          "|".join(sorted(NUMBERS, key=len, reverse=True)) + r")\b", re.I)
# how speech-to-text writes widget id prefixes: "FLX main", "TBX email", "B10 continue", "LBL title", "label title"
ABBR = {"flx": "flx", "lbl": "lbl", "tbx": "tbx", "txt": "tbx", "btn": "btn", "b10": "btn", "img": "img", "lst": "lst",
        "cal": "cal", "seg": "seg", "rtx": "rtx"}
WORDY = {"flex": "flx", "label": "lbl", "button": "btn", "image": "img"}     # plain words: only when the id exists
WORD = re.compile(r"[A-Za-z0-9]+")


def _ids(text, ids):
    """"FLX main" -> flxMain when the form has that widget; the longest match wins ("TBX email address" finds
    tbxEmailAddress before tbxEmail) and a near miss counts ("B10 continuous" -> btnContinue). An abbreviation with no
    such widget yet is a new id: "FLX layer" -> flxLayer. Plain words ("the flex", "a label") change only for a real id."""
    import difflib
    known = {i.lower(): i for i in ids}
    words = list(WORD.finditer(text))
    out, notes, pos, i = [], [], 0, 0
    while i < len(words):
        w = words[i].group(0).lower()
        pre = ABBR.get(w) or WORDY.get(w)
        hit = None
        if pre:
            # the following words, only while nothing but spaces separates them
            run = []
            for k in range(i + 1, min(i + 5, len(words))):
                if text[words[k - 1].end():words[k].start()].strip():
                    break
                run.append(words[k])
            for fuzzy in (False, True):        # an exact id anywhere beats a near one
                for n in range(len(run), 0, -1):
                    cand = (pre + "".join(x.group(0) for x in run[:n])).lower()
                    got = known.get(cand)
                    if fuzzy and len(cand) >= 6:
                        near = difflib.get_close_matches(cand, [k for k in known if k.startswith(pre)], n=1, cutoff=0.8)
                        got = known[near[0]] if near else None
                    if got:
                        hit = (got, n)
                        break
                if hit:
                    break
            if hit is None and w in ABBR and run:
                hit = (pre + run[0].group(0)[:1].upper() + run[0].group(0)[1:], 1)
        if hit:
            last = words[i + hit[1]]
            out.append(text[pos:words[i].start()])
            out.append(hit[0])
            notes.append(f"“{text[words[i].start():last.end()]}” → {hit[0]}")
            pos, i = last.end(), i + hit[1] + 1
        else:
            i += 1
    out.append(text[pos:])
    return "".join(out), notes


def clean(text, ids=()):
    t = " ".join((text or "").split())
    notes = []
    before = t
    t = LEAD.sub("", t)
    if t != before:
        notes.append("filler words at the start")
    t2 = SELECTED.sub("this", t)
    if t2 != t:
        notes.append("“which I've selected” → this")
        t = t2
    t2 = TWICE.sub(lambda m: f"{m.group(1)} {m.group(2)}", t)
    if t2 != t:
        notes.append("a number written twice")
        t = t2
    t2 = NUMBER_AFTER.sub(lambda m: f"{m.group(1)} {NUMBERS[m.group(2).lower()]}", t)
    if t2 != t:
        notes.append("numbers in words")
        t = t2
    t2 = SHOULD.sub("", t)
    if t2 != t:
        notes.append("“should be”")
        t = t2
    t, id_notes = _ids(t, ids)
    notes += id_notes
    # "Center, align ..." : a comma speech put between two words of one command
    t = re.sub(r"^(center|centre|left|right)\s*,\s*(align)", r"\1 \2", t, flags=re.I)
    t = t.strip(" ,")
    t = re.sub(r"[.!]+$", "", t)
    if t[:1].islower() is False and t[:1].isalpha() and not re.match(r"[A-Z][a-z]*[A-Z]", t):
        t = t[0].lower() + t[1:]      # rules are case-insensitive; ids keep their case
    return t, notes
