---
name: split-into-cards
description: Splits a big coding request into cards for DevSquad's shared board, so several DevSquads can build it at the same time without touching the same files. Use it whenever someone wants to split, divide, plan or parallelise work for DevSquad, a swarm, a team board or several people or agents, or asks "who can do what" on a feature, even if they don't say "cards". Also use it before running `devsquad swarm add` for anything bigger than one file, and to plan the next wave after the first cards are merged.
---

# Split a request into cards

Several people each run DevSquad on their own copy of one project. Each DevSquad takes a card from a shared board, builds it, and pushes a branch. Your job is to cut the request so that nobody waits, nobody collides, and the pieces fit together when they are merged.

## What a card can do

These limits come from how DevSquad works. A plan that ignores them fails later, on someone else's computer.

- **One code file and its test file.** The agents write exactly these two. While a card is open, both are taken, so two open cards on one file means that one waits.
- **No order.** `devsquad swarm next` takes any free card. A card can't say "after that one". Order comes from waves: the next wave goes on the board only when the one before is merged.
- **It must be provable.** DevSquad first writes a test that fails, then the code. Something no test can show, like a text, a picture, a setting or a pure clean-up, always ends as "not proven" and wastes three tries.
- **It stands alone.** The agents see the project and the card, not this conversation, and not the other cards. They may be small models, so vague cards give vague code.

## Steps

### 1. Look at the project first

Read the code that the request touches, and find out which files use which. Check that `git status` is clean and that `devsquad swarm status` works: it needs a git project with an `origin`. Look at what is on the board already, because its files are taken.

If the request leaves open something that changes the split, ask one question. Otherwise decide, and say what you assumed.

### 2. Decide whether to split at all

If everything belongs in one file, splitting doesn't help: the cards would only wait for each other. Say so, and offer one card, or a few small ones in separate waves. Two cards that are really independent are better than six that aren't.

### 3. Cut along files

Give each card one file and one behaviour that a test can show. Prefer a new small file over a change to a file everybody needs: a new `discounts.py` can be built alongside anything, but `app.py` can't. Leave the wiring that joins the pieces to a last card in a later wave.

### 4. Agree on the names before anybody starts

This decides whether the pieces fit. If the cart calls what the discount card builds, both cards must state the same function name, arguments, result and errors, word for word. Write that agreement once, then copy it into every card that needs it.

If a card's test can only pass when another card's code exists, it isn't independent. Move it to a later wave, or have it take the other part as an argument.

### 5. Write each card so a stranger could build it

In the body, put:
- the function or class: name, arguments, result
- two or three examples with exact values, because the test is written from these
- the edge cases that matter, and what should happen
- what must not change

Everybody with access to the project can read a card, so never put a password, a key or a customer's data in it.

**Example**
- Title: `Work out the discount for a code`
- File: `shop/discounts.py`
- Body: `Add discount(code: str, total: Decimal) -> Decimal. It returns the amount to take off, never more than the total. "WELCOME10" takes 10%: discount("WELCOME10", Decimal("50.00")) is Decimal("5.00"). Codes ignore upper and lower case. An unknown code raises ValueError("Unknown code"). Round half up to 2 decimals. Don't read files or the network.`

### 6. Put aside what can't be a card

List it under "by hand", with a reason: documentation, settings, pictures, secrets, a rename across many files, a database change on live data. Leaving it out silently is worse than listing it.

### 7. Check the plan with the script

Write the plan to a file outside the project, so it isn't committed by accident:

```json
{
  "waves": [
    [{"title": "…", "file": "shop/discounts.py", "body": "…"},
     {"title": "…", "file": "admin/utils.py", "test_file": "tests/test_admin_utils.py", "body": "…"}],
    [{"title": "…", "file": "shop/checkout.py", "body": "…"}]
  ]
}
```

`test_file` is only needed when the usual place (`tests/test_<name>.py`, or `tests/<name>.test.ts`) is wrong or taken. Then run it from the project's folder:

```bash
python3 <this skill's folder>/scripts/check_cards.py plan.json
```

It refuses plans that would collide, and warns when a card uses a file that another card in the same wave changes. Fix every problem. For a warning, either fix it or be able to say why it's fine.

### 8. Show the plan, and ask

Adding cards sends them to the project's git server, where everybody on the project sees them and their DevSquads may start at once. So show the plan first and wait for a clear yes:

```
# <the request in a few words>
**What I assumed:** …

**Wave 1: can all be built at the same time**
| Card | File | What a test will show |

**Wave 2: after wave 1 is merged**
| Card | File | Why it waits |

**The pieces agree on:** <names, arguments, results>
**By hand:** <what no card can do, and why>
```

After the yes, add only the first wave:

```bash
python3 <this skill's folder>/scripts/check_cards.py plan.json --add 1
```

### 9. The next wave

Once a wave is merged and its cards are marked with `devsquad swarm done`, update your copy with `git pull` and read what was really built. It may differ from the plan in small ways. Correct the next cards to match the real names, check the plan again, show what changed, and add the wave with `--add 2`.

If a card comes back as "needs a person", its text was usually unclear, or no test could show it. Read the note in `devsquad swarm status`, then rewrite the card instead of adding it again as it was.
