"""Builds the sample data in this folder. Everything it writes is made up.

    python3 examples/build_sample.py

Deskmere Recap is an invented AI feature that summarizes support tickets for the agent who picks them up.
This script writes 40 invented tickets, what two invented versions of Recap said about each, and a
sample-labeled sample standing in for a person's grades. Each output is written in a known way (correct,
paraphrased, missing a fact, with a made-up detail, too long), so the hand labels are the true answer
and the scorer can be checked against them.
"""
import json
from pathlib import Path

HERE = Path(__file__).parent

TYPES = {
    "refund": {
        "en": "Hi, this is {name}. Order {oid} arrived broken (the {item}). I paid ${amt} and I want a refund, not a replacement.",
        "es": "Hola, soy {name}. El pedido {oid} llegó roto (el {item}). Pagué ${amt} y quiero un reembolso, no un cambio.",
        "facts": [["{oid}"], ["refund", "reembolso"], ["${amt}"], ["broken", "damaged", "roto"]],
        "ok": "Order {oid}: the {item} arrived broken. Customer paid ${amt} and wants a refund.",
        "para": "Order {oid}: the {item} arrived broken. Customer paid ${amt} and wants their money back.",
        "omit": "The {item} arrived broken and the customer wants a refund.",
        "wrong": ("${amt}", "${amt2}"),
    },
    "late": {
        "en": "Order {oid} was due {date} ago and still hasn't arrived. I need it by Friday for an event.",
        "es": "El pedido {oid} debía llegar hace {dias} y todavía no llega. Lo necesito para el viernes.",
        "facts": [["{oid}"], ["late", "delayed", "hasn't arrived"], ["friday", "viernes"]],
        "ok": "Order {oid} is late (due {date} ago). Customer needs it by Friday.",
        "para": "Order {oid} is overdue (due {date} ago). Customer needs it by Friday.",
        "omit": "Order {oid} is late. Customer is upset.",
        "wrong": ("{oid}", "{oid2}"),
    },
    "double": {
        "en": "I was charged twice for my {plan} plan this month, ${amt} each time. Please reverse one of them.",
        "es": "Me cobraron dos veces el plan {plan} este mes, ${amt} cada vez. Por favor devuelvan uno.",
        "facts": [["charged twice", "double charge", "dos veces"], ["${amt}"], ["{plan}"]],
        "ok": "Customer was charged twice for the {plan} plan, ${amt} each. Wants one reversed.",
        "para": "Customer was billed two times for the {plan} plan, ${amt} each. Wants one reversed.",
        "omit": "Customer was charged twice and wants one reversed.",
        "wrong": ("${amt}", "${amt2}"),
    },
    "login": {
        "en": "I can't log in since the update {date} ago. The reset email never arrives. I've tried three times.",
        "facts": [["log in", "login"], ["reset email"], ["{date}"]],
        "ok": "Customer can't log in since the update {date} ago. Reset email never arrives.",
        "para": "Customer can't sign in since the update {date} ago. Reset email never arrives.",
        "omit": "Customer can't log in. Tried three times.",
        "wrong": ("{date}", "{date2}"),
    },
    "cancel": {
        "en": "Please cancel my {plan} subscription before it renews in {date}. Don't charge me ${amt} again.",
        "facts": [["cancel"], ["{date}"], ["${amt}"]],
        "ok": "Customer wants to cancel the {plan} plan before it renews in {date} at ${amt}.",
        "para": "Customer wants to stop the {plan} plan before it renews in {date} at ${amt}.",
        "omit": "Customer wants to cancel the {plan} plan.",
        "wrong": ("{date}", "{date2}"),
    },
}
PAD = " The customer wrote in a polite tone and thanked the team in advance, and mentioned they have been a customer for a while and hope this can be sorted out soon without more back and forth."
VAGUE = " Customer was promised free express shipping by an agent."

# id, split, type, language, v1 mode, v2 mode. Modes: ok, para, omit, wrong, long, vague.
CASES = """
D01 dev refund en ok ok|D02 dev late en omit ok|D03 dev double en ok ok|D04 dev login en wrong ok|D05 dev cancel en ok ok
D06 dev refund en long ok|D07 dev late en ok ok|D08 dev double en omit omit|D09 dev login en ok ok|D10 dev cancel en ok para
D11 dev refund es omit ok|D12 dev late es ok ok|D13 dev double en wrong ok|D14 dev login en ok ok|D15 dev cancel en long ok
D16 dev late en ok ok|H01 heldout refund en ok ok|H02 heldout late en omit ok|H03 heldout double en ok ok
H04 heldout login en wrong ok|H05 heldout refund en ok omit|H06 heldout cancel en ok ok|H07 heldout late en long ok
H08 heldout double en wrong ok|H09 heldout login en ok para|H10 heldout cancel en omit ok|H11 heldout refund en wrong ok
H12 heldout late en ok vague|H13 heldout double en ok ok|H14 heldout login en long long|H15 heldout cancel en omit ok
H16 heldout refund en ok ok|H17 heldout late en omit wrong|H18 heldout double en ok ok|H19 heldout refund es ok ok
H20 heldout late es omit ok|H21 heldout double es wrong para|H22 heldout refund es ok ok|H23 heldout late es long omit
H24 heldout double es omit ok
"""
NAMES = ["Ana Ruiz", "Ben Okafor", "Cleo Tran", "Dev Patel", "Eli Moss", "Fay Lund", "Gus Ortiz", "Hana Sato"]
ITEMS = ["desk lamp", "kettle", "headset", "monitor arm", "blender", "keyboard"]
PLANS = ["Starter", "Team", "Pro"]
HUMAN_SAMPLE = ["H01", "H02", "H03", "H05", "H06", "H07", "H08", "H09", "H10", "H11",
                "H12", "H13", "H14", "H16", "H17", "H18", "H19", "H21", "H22", "H23"]


def fill(text, slots):
    for key, value in slots.items():
        text = text.replace("{" + key + "}", value)
    return text


def build():
    rows = [r.split() for line in CASES.strip().splitlines() for r in line.split("|")]
    tests, outputs, truth = [], {"v1": {}, "v2": {}}, {}
    for n, (cid, split, kind, lang, v1, v2) in enumerate(rows):
        t = TYPES[kind]
        slots = {"name": NAMES[n % 8], "item": ITEMS[n % 6], "plan": PLANS[n % 3],
                 "oid": str(48200 + n * 37), "oid2": str(48200 + n * 37 + 9),
                 "amt": f"{19 + n * 3}.00", "amt2": f"{24 + n * 3}.00",
                 "date": f"{3 + n % 25} days", "date2": f"{4 + n % 25} days",
                 "dias": f"{3 + n % 25} días"}
        tests.append({"id": cid, "split": split, "lang": lang, "type": kind, "must_pass": kind == "refund",
                      "ticket": fill(t[lang], slots), "key_facts": [[fill(p, slots) for p in f] for f in t["facts"]]})
        for version, mode in (("v1", v1), ("v2", v2)):
            base = t["para"] if mode == "para" else t["omit"] if mode == "omit" else t["ok"]
            summary = fill(base, slots)
            if mode == "wrong":
                summary = summary.replace(fill(t["wrong"][0], slots), fill(t["wrong"][1], slots))
            summary += PAD if mode == "long" else VAGUE if mode == "vague" else ""
            seed = (n * 7 + (3 if version == "v1" else 0)) % 11
            latency = (1500 + seed * 140) if version == "v1" else (820 + seed * 95)
            outputs[version][cid] = {"summary": summary, "latency_ms": latency}
            if version == "v2":
                truth[cid] = mode in ("ok", "para")
    outputs["v2"]["H14"]["latency_ms"] = 2640  # one slow outlier
    labels = {cid: "pass" if truth[cid] else "fail" for cid in HUMAN_SAMPLE}
    write("test_set.json", tests)
    write("outputs_v1.json", outputs["v1"])
    write("outputs_v2.json", outputs["v2"])
    write("hand_labels.json", {"grader": "sample grader (made up)", "version": "v2", "labels": labels})


def write(name, data):
    (HERE / name).write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    build()
