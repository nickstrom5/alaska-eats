"""Tests for inspections.py, from the two cases the app QA audit of 2026-11-30 found in Anchorage's file.
Run: ../.venv/bin/python test_inspections.py   (exits 1 on any failure)
"""
import sys

import inspections as I

FAILS = []


def check(ok, what):
    if not ok:
        FAILS.append(what)
    print(("ok   " if ok else "FAIL ") + what)


# 1. Golden Donuts #2 (FA0000176), as the file has it: closed at an enforcement visit, reopened at an opening visit six days later
gd = I.frame([("ANC-FA0000176", "2025-06-04", 87, "Regular", "SCHEDULE REGULAR INSPECTION WITHIN 12 MONTHS"),
              ("ANC-FA0000176", "2026-04-08", 76, "Regular", "ENFORCEMENT INSPECTION REQUIRED"),
              ("ANC-FA0000176", "2026-04-08", None, "Complaint", "NO ACTION"),
              ("ANC-FA0000176", "2026-04-22", 81, "Enforcement", "CLOSED FACILITY"),
              ("ANC-FA0000176", "2026-04-28", None, "Opening", "REINSPECTION REQUIRED WITHIN 3 MONTHS")])
r = I.record(gd)
check(r["step"] == "Reinspection required within 3 months", f"a closure then an opening shows the opening's next step ({r['step']!r})")
check((r["score"], r["date"], r["typ"]) == (81, "2026-04-22", "Enforcement"), f"the score stays the latest scored one ({r['score']}, {r['date']})")
check(r["reopened"] == {"d": "2026-04-28", "typ": "Opening", "step": "Reinspection required within 3 months"}, f"the reopening visit is named ({r['reopened']})")
check(r["hist"][0] == ["2026-04-28", "Reinspection required within 3 months", None, "Opening"], f"it heads the history, unscored ({r['hist'][0]})")
check(r["hist"][1] == ["2026-04-22", "Closed by the department", 81, "Enforcement"], "the closure stays in the history, as published")
check(r["n"] == 3 and r["n_closed"] == 1, f"counts are of scored visits ({r['n']} scored, {r['n_closed']} closure)")

# a closure with no later visit, or a later visit that closed it again, stays closed
still = I.record(gd.iloc[:4])
check(still["step"] == "Closed by the department" and still["reopened"] is None, "a closure with nothing after it stays closed")
again = I.record(I.frame([("X", "2026-04-22", 81, "Enforcement", "CLOSED FACILITY"),
                          ("X", "2026-04-28", None, "Opening", "REINSPECTION REQUIRED WITHIN 3 MONTHS"),
                          ("X", "2026-05-02", None, "Complaint", "CLOSED FACILITY")]))
check(again["step"] == "Closed by the department" and again["reopened"] is None, "closed again at the latest visit: still closed")
# an unscored visit after an ordinary inspection doesn't replace its next step (only a closure is reopened)
plain = I.record(I.frame([("Y", "2026-03-01", 95, "Regular", "SCHEDULE REGULAR INSPECTION WITHIN 12 MONTHS"),
                          ("Y", "2026-03-10", None, "Complaint", "NO ACTION")]))
check(plain["step"] == "Next regular inspection within 12 months" and plain["reopened"] is None, "a complaint visit after a regular one changes nothing")

# 2. Seward's Folly, 1811 Abbott Rd: the bar permit matched the place, the kitchen permit has the later scored inspection
bar, kitchen = "ANC-FA0009253", "ANC-FA0009254"
v = I.frame([(bar, "2024-06-01", 92, "Regular", "SCHEDULE REGULAR INSPECTION WITHIN 12 MONTHS"),
             (bar, "2025-07-02", 89, "Regular", "SCHEDULE REGULAR INSPECTION WITHIN 12 MONTHS"),
             (kitchen, "2025-06-10", 79, "Regular", "REINSPECTION REQUIRED WITHIN 6 MONTHS"),
             (kitchen, "2025-12-04", 87, "Regular", "SCHEDULE REGULAR INSPECTION WITHIN 12 MONTHS")])
by = {l: g for l, g in v.groupby("lic")}
pick = I.pick_permit([bar, kitchen], by)
check(pick == kitchen, f"the permit with the latest scored inspection speaks for the place ({pick})")
check(I.pick_permit([kitchen, bar], by) == kitchen, "whichever permit the place matched first")
r = I.record(by[pick])
check((r["score"], r["date"]) == (87, "2025-12-04"), f"its latest scored inspection is shown ({r['score']}, {r['date']})")
# same latest date: more scored visits wins; no scored visit anywhere: no permit
tie = I.frame([("A", "2025-01-01", 90, "Regular", "NO ACTION"), ("A", "2025-05-01", 91, "Regular", "NO ACTION"),
               ("B", "2025-05-01", 99, "Regular", "NO ACTION")])
check(I.pick_permit(["B", "A"], {l: g for l, g in tie.groupby("lic")}) == "A", "a tie on the date goes to the permit with more scored visits")
check(I.pick_permit(["B", "A"], {l: g for l, g in tie.groupby("lic")}, prefer="B") == "B",
      "on the same day the place's own matched permit stays (Oriental Garden's two permits, both inspected 2025-10-20)")
check(I.pick_permit([bar, kitchen], by, prefer=bar) == kitchen, "a later inspection still beats the matched permit")
check(I.pick_permit(["C"], {"C": I.frame([("C", "2025-01-01", None, "Complaint", "NO ACTION")])}) is None, "no scored visit, no record")

# 3. which permits may speak for a place (ok = the permit agrees with the place's name and is where the place is)
ok = lambda x: x in {"own", "kitchen", "ticket"}
check(I.candidates("own", ["own", "kitchen", "elsewhere"], ok) == ["own", "kitchen"], "an independent place: its permit and the business's other one")
check(I.candidates("own", ["ticket"], ok, chain=True) == ["own"],
      "a chain keeps its matched permit (the airport's STARBUCKS isn't its STARBUCKS-TICKET COUNTER)")
check(I.candidates("gone", ["kitchen", "ticket"], ok, chain=True) == ["kitchen", "ticket"], "a chain whose matched permit doesn't qualify uses the business's")
check(I.candidates(None, [], ok) == [], "no permit, no candidates")
check(I.pick_permit(["missing", None], by) is None, "unknown or empty candidates give no record")

# 4. Nick, 2026-12-03: a place holding both a bar permit and a food-service permit shows the food-service permit's result
names = {"ANC-FA0012804": (971, "ORIENTAL GARDEN - BAR"), "ANC-FA0012803": (971, "ORIENTAL GARDEN"),
         "ANC-FA0002756": (5, "GLACIER BREWHOUSE - BAR"), "ANC-FA0001634": (5, "GLACIER BREWHOUSE"),
         "ANC-FA0010931": (6, "CHILI'S GRILL + BAR - BAR"), "ANC-FA0010930": (6, "CHILI'S GRILL + BAR"),
         "ANC-FA0020042": (7, "GREATLAND BAR & LOUNGE - BAR"), "ANC-FA0020041": (7, "GREATLAND BAR & LOUNGE - REST"),
         "ANC-FA0000491": (8, "PANCHO'S VILLA LOUNGE"), "ANC-FA0000464": (8, "PANCHO'S VILLA"),
         "ANC-FA0014751": (9, "EAGLE RIVER ALEHOUSE - DOWNSTAIRS BAR"), "ANC-FA0014752": (9, "EAGLE RIVER ALEHOUSE -UPSTAIRS BAR"),
         "ANC-FA0020247": (10, "SMK MANAGEMENT DBA PETERS CREEK CHEVRON - SNACK BAR"), "ANC-FA0020246": (10, "SMK MANAGEMENT DBA PETERS CREEK CHEVRON"),
         "ANC-FA0008892": (11, "OLIVE GARDEN - BAR"), "ANC-FA0008686": (11, "OLIVE GARDEN"), "ANC-X1": (12, "SOLO BAR")}
bars = I.bar_permits(names)
check(bars == {"ANC-FA0012804", "ANC-FA0002756", "ANC-FA0010931", "ANC-FA0020042", "ANC-FA0000491", "ANC-FA0008892"},
      f"bar permits are named for the bar, relative to the business's others ({sorted(bars)})")
check("ANC-FA0020247" not in bars, "a convenience store's SNACK BAR is food")
check(not {"ANC-FA0014751", "ANC-FA0014752"} & bars, "two bars alike (upstairs, downstairs): neither is marked, there's no food permit")
check("ANC-X1" not in bars, "a business with one permit has no bar permit to set aside")
og = I.frame([("ANC-FA0012804", "2025-10-20", 97, "Regular", "SCHEDULE REGULAR INSPECTION WITHIN 12 MONTHS"),
              ("ANC-FA0012803", "2025-10-20", 93, "Regular", "SCHEDULE REGULAR INSPECTION WITHIN 12 MONTHS"),
              ("ANC-FA0002756", "2024-06-24", 94, "Regular", "SCHEDULE REGULAR INSPECTION WITHIN 12 MONTHS"),
              ("ANC-FA0001634", "2024-06-23", 95, "Regular", "SCHEDULE REGULAR INSPECTION WITHIN 12 MONTHS"),
              ("ANC-FA0014751", "2026-02-19", 96, "Regular", "SCHEDULE REGULAR INSPECTION WITHIN 12 MONTHS"),
              ("ANC-FA0014752", "2026-02-19", 92, "Regular", "SCHEDULE REGULAR INSPECTION WITHIN 12 MONTHS"),
              ("ANC-FA0008892", "2025-12-29", 99, "Regular", "SCHEDULE REGULAR INSPECTION WITHIN 12 MONTHS"),
              ("ANC-FA0008686", "2025-12-29", 100, "Regular", "SCHEDULE REGULAR INSPECTION WITHIN 12 MONTHS"),
              ("ANC-FA0000491", "2025-07-29", 100, "Regular", "SCHEDULE REGULAR INSPECTION WITHIN 12 MONTHS"),
              ("ANC-FA0000464", "2023-01-10", None, "Complaint", "NO ACTION")])
ob = {l: g for l, g in og.groupby("lic")}
check(I.pick_permit(["ANC-FA0012804", "ANC-FA0012803"], ob, prefer="ANC-FA0012804", bar=bars) == "ANC-FA0012803",
      "Oriental Garden: same day, matched to the bar permit, shows the food-service permit's 93")
check(I.pick_permit(["ANC-FA0002756", "ANC-FA0001634"], ob, bar=bars) == "ANC-FA0001634",
      "Glacier Brewhouse: the food-service permit's result even though the bar's is a day newer")
check(I.pick_permit(["ANC-FA0014751", "ANC-FA0014752"], ob, prefer="ANC-FA0014752", bar=bars) == "ANC-FA0014752",
      "a bar-only place keeps its (matched) bar permit")
check(I.pick_permit(["ANC-FA0000491", "ANC-FA0000464"], ob, bar=bars) == "ANC-FA0000491",
      "the bar permit stands in when the food-service permit has no scored inspection")
ok2 = lambda x: x in {"ANC-FA0008892", "ANC-FA0008686", "ticket"}
c = I.candidates("ANC-FA0008892", ["ANC-FA0008686", "ticket"], ok2, chain=True, bar=bars | {"ticket"})
check(c == ["ANC-FA0008892", "ANC-FA0008686"], f"a chain matched to its bar permit takes in the business's food-service permit only ({c})")
check(I.pick_permit(c, ob, prefer="ANC-FA0008892", bar=bars) == "ANC-FA0008686", "Olive Garden shows the food-service permit's 100")

print(f"\n{len(FAILS)} failed" if FAILS else "\nall passed")
sys.exit(1 if FAILS else 0)
