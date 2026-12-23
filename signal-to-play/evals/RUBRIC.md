# Would a good rep act on this account this week?

One label per sample account, in `examples/labels.json`. Written as a rubric first, then applied to each account type in the sample data.

Act:
- Several recent pricing visits and hiring for the team that would use the product.
- A past champion just joined, with or without other signals. A personal note is cheap and these convert.
- A customer whose active users grew across many people, plus pricing visits. That is seat growth.
- Fresh funding plus hiring for the buyer team.

Don't act:
- A usage spike from one person. That is usually an admin importing data.
- Under 10 employees, or a school. Outside the customer profile.
- An account already in an open deal. The owner is on it, and a second touch looks careless.
- Pricing visits that look like job candidates browsing (they came in through the careers pages). The data the rules see does not show this, so the rules can't catch it. It stays in the set on purpose.
- Signals more than two months old.
- One weak signal or none.

## Held-out set

Accounts with an odd number (A001, A003 ...) are held out. The scoring weights in `rules.json` were tuned while looking only at the even-numbered accounts, then the held-out score was run once.

## What this eval can and can't tell you

The sample accounts were generated from the same account types the rubric describes, so the eval checks that the rules match the rubric. It is not proof that the rubric matches what wins deals. A real team should label 50 to 100 of its own accounts from past outcomes and run the same eval.
