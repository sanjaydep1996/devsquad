# Skills for the swarm

Instructions for Claude, for projects where several people each run [DevSquad](../README.md). They use the shared board of `devsquad swarm`.

| Skill | What it does |
| --- | --- |
| [split-into-cards](skills/split-into-cards/SKILL.md) | Turns one big request into cards that different DevSquads can build at the same time |

## Install

In Claude Code, in your project:

```
/plugin marketplace add sanjaydep1996/devsquad
/plugin install devsquad-swarm@devsquad
```

Then ask, for example: *"Split this into cards for the swarm: customers can use a discount code at checkout."*

DevSquad's own agents (Apex, Gamma, Alpha, Delta) don't read these files. They have their field guides in `devsquad/knowledge/`. These skills are for the Claude that plans the work with you.

## Add a skill

1. Make `skills/<name>/SKILL.md`. The description says what it does **and** when to use it, because Claude picks a skill by that line alone.
2. Put anything a program can decide in `skills/<name>/scripts/`, with tests in the repository's `tests/`.
3. Put example requests in `skills/<name>/evals/`, one folder each.
4. Run `python -m unittest discover tests` and `claude plugin validate swarm-skills`.
