"""Anchorage's inspection record for one place, from the Health Department's file (official.anc_inspections(): one row per visit, oldest
first, with lic, d, score, typ, next, viol). Pure functions, so test_inspections.py can check them without running the export.

Three rules: two the app QA audit of 2026-11-30 asked for, and Nick's of 2026-12-03 ("Yes, food service": a place holding both a bar
permit and a food-service permit shows the food-service permit's result):
- A restaurant often holds two permits (the kitchen and the bar, "SEWARD'S FOLLY" and "SEWARD'S FOLLY- BAR"), each inspected on its own
  schedule. The place's latest scored inspection is the newest across all the permits that speak for it, not whichever permit the
  place happened to match first (Seward's Folly showed the bar's 89 of Jul 2, 2025 over the kitchen's 87 of Dec 4, 2025).
- Only Regular, Reinspection and Enforcement visits carry a score, but an unscored visit after a closure can reopen the place: Golden
  Donuts was closed at an enforcement visit (81, Apr 22, 2026) and reopened at an opening visit on Apr 28 ("REINSPECTION REQUIRED
  WITHIN 3 MONTHS"). The score stays the latest scored one; the department's next step becomes the reopening visit's, in its own
  words, and that visit joins the history (with no score).
"""
import re

import pandas as pd

# the department's next steps (inspection_description), in sentence case; anything new is shown as published, capitalized
NEXT = {"SCHEDULE REGULAR INSPECTION WITHIN 12 MONTHS": "Next regular inspection within 12 months", "NO ACTION": "No action",
        "REINSPECTION REQUIRED WITHIN 6 MONTHS": "Reinspection required within 6 months",
        "REINSPECTION REQUIRED WITHIN 3 MONTHS": "Reinspection required within 3 months", "REINSPECTION REQUIRED": "Reinspection required",
        "ENFORCEMENT INSPECTION REQUIRED": "Enforcement inspection required", "LONGER DATE ADVANCE": "Next inspection date moved later",
        "SHORTER DATE ADVANCE": "Next inspection date moved sooner", "CLOSED FACILITY": "Closed by the department",
        "CLOSED FACILITY AND RE-OPENED": "Closed and reopened", "ISSUED PERMIT": "Permit issued", "FOLLOW-UP": "Follow-up",
        "IN PERSON REQUIRED": "In-person visit required"}
CLOSED = "Closed by the department"
LOW = {"Reinspection required", "Reinspection required within 3 months", "Enforcement inspection required", CLOSED}


def step_of(v):
    return NEXT.get(str(v).upper().strip(), str(v).strip().capitalize())


# the file has no permit type: a bar permit is named for it ("SEWARD'S FOLLY- BAR", "LA CABANA BAR", "PANCHO'S VILLA LOUNGE"); a
# convenience store's "SNACK BAR" is food
BAR_WORD = re.compile(r"(?<!SNACK )\b(?:BAR|LOUNGE)\b")


def bar_permits(permits):
    """{permit: (business, raw name)} -> the set of bar permits: in a business with two or more permits, those whose name says BAR or
    LOUNGE more often than the business's least barlike permit ("CHILI'S GRILL + BAR - BAR" beside "CHILI'S GRILL + BAR", "GREATLAND
    BAR & LOUNGE - BAR" beside "... - REST"). A business whose permits all say it equally ("EAGLE RIVER ALEHOUSE - DOWNSTAIRS BAR" and
    "-UPSTAIRS BAR") has none marked: there's no food-service permit to prefer."""
    by = {}
    for p, (biz, name) in permits.items():
        by.setdefault(biz, []).append((p, len(BAR_WORD.findall(str(name or "").upper()))))
    out = set()
    for rows in by.values():
        if len(rows) > 1:
            least = min(n for _, n in rows)
            out |= {p for p, n in rows if n > least}
    return out


def candidates(own, others, ok, chain=False, bar=frozenset()):
    """The permits that may speak for a place: its matched permit when it qualifies, plus, for an independent place, every other
    permit of the same business that qualifies (the kitchen beside the bar). A chain's permits at one address are separate counters
    ("STARBUCKS" and "STARBUCKS-TICKET COUNTER" at the airport), so a chain keeps its matched permit, unless that's its bar permit:
    then the business's food-service permits join it (Olive Garden's "OLIVE GARDEN - BAR" and "OLIVE GARDEN"). When the matched
    permit doesn't qualify, the business's others stand in."""
    mine = [own] if ok(own) else []
    rest = [x for x in others if x != own and ok(x)]
    if mine and chain:
        return mine + ([x for x in rest if x not in bar] if own in bar else [])
    return mine + rest


def pick_permit(cands, ins_by, prefer=None, bar=frozenset()):
    """The permit whose record speaks for a place. A food-service permit with a scored inspection beats any bar permit (Nick,
    2026-12-03); a place with only bar permits keeps its bar permit. Among those, the one whose latest scored inspection is newest; on
    the same day (a kitchen and a bar inspected together) the place's matched permit (`prefer`) stays, then more scored visits win.
    None when no candidate has a scored inspection."""
    scored = []
    for x in dict.fromkeys(c for c in cands if isinstance(c, str)):
        h = ins_by.get(x)
        if h is None:
            continue
        sc = h[h.score.notna()]
        if len(sc):
            scored.append((x, (str(sc.d.iloc[-1]), x == prefer, len(sc))))
    food = [s for s in scored if s[0] not in bar]
    pool = food or scored
    return max(pool, key=lambda s: s[1])[0] if pool else None


def record(h):
    """One permit's visits -> the place's inspection record:
    step (the department's latest next step), score, date and typ (of the latest scored visit), n (scored visits), n_low (scored
    visits whose next step was a reinspection, enforcement or closure), n_closed (closures), hist ([date, step, score or None, type],
    latest first: the scored visits, plus a reopening visit), viol (the items cited at the latest scored visit), reopened (the visit
    that reopened the place after its latest scored visit closed it: {"d", "typ", "step"}, or None)."""
    h = h.sort_values("d", kind="stable")
    sc = h[h.score.notna()]
    last = sc.iloc[-1]
    steps = [step_of(v) for v in sc.next]
    hist = [[r.d, s, int(round(r.score)), r.typ] for r, s in zip(sc.itertuples(), steps)][::-1]
    step, reopened = steps[-1], None
    if step == CLOSED:
        # the department came back after closing the place: its latest later visit with a next step says where things stand
        later = h[(h.d.astype(str) > str(last.d)) & h.next.fillna("").astype(str).str.strip().ne("")]
        if len(later) and step_of(later.next.iloc[-1]) != CLOSED:
            lv = later.iloc[-1]
            reopened = {"d": lv.d, "typ": lv.typ, "step": step_of(lv.next)}
            step = reopened["step"]
            hist = [[lv.d, step, None, lv.typ]] + hist
    return {"step": step, "score": int(round(last.score)), "date": last.d, "typ": last.typ, "n": len(sc),
            "n_low": sum(s in LOW for s in steps), "n_closed": sum(s == CLOSED for s in steps), "hist": hist,
            "viol": list(last.viol) if isinstance(last.get("viol"), list) else None, "reopened": reopened}


def frame(rows):
    """Visits for tests: [(lic, date, score or None, type, next step), ...] -> the shape official.anc_inspections() returns."""
    return pd.DataFrame([{"lic": l, "d": d, "score": float(s) if s is not None else float("nan"), "typ": t, "next": n, "viol": None}
                         for l, d, s, t, n in rows])
