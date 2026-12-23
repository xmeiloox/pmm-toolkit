"""Writes the made-up deals in examples/deals.json. Run once; the output is committed.

    python3 examples/make_sample.py

Every company, person and number is invented. The seed is fixed so the file comes out the same each time.
"""
import json
import random
from pathlib import Path

rng = random.Random(42)

# (true reason, CRM picklist value a rep might pick, segment weights, sentences a rep might write)
LOSSES = {
    "Price": (12, ["Price", "Price", "Other", ""], [6, 4, 2], [
        "Came down to budget, they could not justify the jump from their current tool.",
        "Trackvale came in cheaper and finance picked the lower number.",
        "Our per seat price was too expensive once they added the contractors.",
        "Asked for a 30 percent discount we could not give.",
        "They liked the product but the cost was double what they planned.",
        "Pricing for the Business tier lost them at the last step.",
    ]),
    "Missing feature": (9, ["Product gap", "Product gap", "Other"], [3, 4, 2], [
        "They needed Gantt charts for client reporting and we lack them.",
        "Missing a resource planning view, which was a must for the ops lead.",
        "They needed a native invoicing link and it is only on our roadmap.",
        "Product didn't have offline mode for the field crews.",
        "Feature gap on custom fields per client stopped it.",
    ]),
    "Security review": (8, ["Security", "Security", "Other"], [0, 2, 6], [
        "Stuck in security review for eleven weeks and they gave up.",
        "Procurement required SOC 2 Type II and we only had Type I.",
        "Their legal team wanted data residency in the EU.",
        "SSO on the lower tier was a hard requirement from IT security.",
    ]),
    "Implementation effort": (6, ["Other", "", "Other"], [2, 3, 1], [
        "Migration from their old tool looked like a month of work.",
        "Their IT team could not staff the rollout this quarter.",
        "Onboarding 300 people felt like too much change at once.",
        "Setup of the client portals looked heavy for a small ops team.",
    ]),
    "No decision": (4, ["Timing", "Timing", "Other"], [1, 2, 1], [
        "Deal stalled after the pilot and the buyer went dark.",
        "Budget freeze for the rest of the year, they will look again next year.",
        "Priorities shifted to a reorg of the delivery team, no decision made.",
    ]),
    "Champion left": (3, ["Other", ""], [0, 1, 2], [
        "Our champion left the company two weeks before signature.",
        "Sponsor left and the new VP brought in the tool she used before.",
    ]),
}
# Notes a rep wrote without naming the reason, so plain rules can't place them.
VAGUE = {
    "Price": ["The CFO said the number did not work for them.", "Finance pushed back hard on the quote."],
    "Missing feature": ["They wanted reports we can't build yet.", "Ops lead said it does not do what they need for client billing."],
    "Implementation effort": ["Too much change for the crew leads right now."],
    "Security review": ["Their IT approvals took forever and they walked."],
    "No decision": ["Went quiet after the demo."],
}
WINS = [
    "Won on the mobile app, crews loved it in the pilot.",
    "Won because onboarding took four days and they saw value in week one.",
    "Picked us for client portals, the agency owner sold it internally.",
    "Won on price against Trackvale for a ten seat team.",
    "Guest access for clients was the deciding factor.",
    "Time tracking tied to invoices won the finance lead over.",
]
OPENERS = ["Exit call with the ops director.", "From the loss interview.", "Rep notes after the final meeting.",
           "Debrief with the account owner.", "Short email from the buyer.", ""]
SEGMENTS = ["SMB", "Mid-market", "Enterprise"]
SIZE = {"SMB": (6000, 24000), "Mid-market": (25000, 95000), "Enterprise": (110000, 380000)}
COMPANIES = ["Norvale", "Zellmark", "Kelmsford", "Fallowcrest", "Harrowmere", "Jarrowfield", "Kestrelmont", "Glenvarrow",
             "Marlstead", "Ondrell", "Pellworth", "Quenby", "Rookhaven", "Sablemont", "Thornquist", "Ulmridge",
             "Verrault", "Westerlyn", "Yarrowgate", "Zephrane"]
SUFFIX = ["Studio", "Builders", "Partners", "Design", "Group", "Collective"]


def deal(outcome, note, field, segment, truth):
    low, high = SIZE[segment]
    return {"outcome": outcome, "segment": segment, "amount": round(rng.randint(low, high), -2),
            "account": f"{rng.choice(COMPANIES)} {rng.choice(SUFFIX)}", "competitor": rng.choice(["Trackvale", "Boardlane", "none"]),
            "crm_loss_reason": field, "note": note, "sample_truth": truth}


def main():
    rows = []
    for theme, (count, fields, weights, sentences) in LOSSES.items():
        vague = VAGUE.get(theme, [])
        for i in range(count):
            segment = rng.choices(SEGMENTS, weights)[0]
            if i < len(vague):
                rows.append(deal("loss", vague[i], "Other", segment, theme))
            else:
                note = (rng.choice(OPENERS) + " " + sentences[i % len(sentences)]).strip()
                rows.append(deal("loss", note, rng.choice(fields), segment, theme))
    for i in range(18):
        rows.append(deal("win", WINS[i % len(WINS)], "", rng.choice(SEGMENTS), "win"))
    rng.shuffle(rows)
    for i, row in enumerate(rows, 1):
        row["id"] = f"D{i:03d}"
    out = {"note": "Sample data. Every account, rep note and amount is made up. sample_truth is the reason the "
                   "generator used; the tool never reads it.",
           "deals": [{"id": r.pop("id"), **r} for r in rows]}
    Path(__file__).with_name("deals.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {len(rows)} deals, {sum(r['outcome'] == 'loss' for r in rows)} losses")


if __name__ == "__main__":
    main()
