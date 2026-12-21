# Testing write-spec

How the skill was tested, and how to test a change to it.

## Spec quality: `evals.json`

Seven cases from [vybd-agent](https://github.com/vybd-commerce/vybd-agent). Each has the rough idea as it was first written, the commit just before the work started, and the points that review or a follow-up issue raised later, which the original issue had not settled.

To run a case:

1. Export `repo` at `commit` into an empty folder with `git archive`, so the finished work can't be read from history.
2. In a fresh session, give the agent the `prompt` and the folder. Do this once with the skill and once without.
3. Score each assertion: 2 when the issue states a behaviour someone could check, 1 when it is vague or raised as a question, 0 when it is missing.

Results so far, one run per cell:

| Case | Without skill | With skill | Skill version |
|---|---|---|---|
| 1 customer-research | 6 / 14 | 12 / 14 | first |
| 2 remove-leave-transfer | 9 / 14 | 13 / 14 | first |
| 3 products | 5 / 16 | 14 / 16 | first |
| 4 agent-drafts | 7 / 14 | 12 / 14 | second |
| 5 oauth-scopes | 10 / 16 | 12 / 16 | second |
| 6 readiness | 6 / 10 | 6 / 10 | fourth |
| 7 bug-saved-but-error | 10 / 10 | 10 / 10 | fourth |

How to read them:

- The five decisions were chosen after reading the reviews for cases 1 to 3 (`built_from: true`), so those scores flatter the skill. Cases 4 to 7 were written and scored with the skill already fixed.
- The author did the scoring. A separate agent re-scored cases 1 to 5 from copies with random names; its total for each group of runs was within two points of the author's.
- On case 6 the totals match but the items differ: the skill's issue settled what happens when another service can't be reached, and missed two smaller points the plain run caught.
- Two more tasks from a private repo scored 8 / 12 both with and without the skill.
- Issues written with the skill ran 440 to 560 words. Issues written without it ran 590 to 1,650.

One run per cell is thin. Before trusting a small difference, run the case several times.

## Triggering: `triggers.json`

Twenty requests: ten that should load the skill and ten near-misses that should not, such as "Implement issue 30" and "Write the OpenAPI spec for the orders endpoint".

Three agents on three Claude models were each shown this repo's skill names and descriptions and asked which skill, if any, they would load for each request. All three chose `write-spec` for all ten that should load it and for none of the near-misses.

This was a simulation from the descriptions, not a run in a real agent session. Other skills a teammate has installed could change the result.

## Not tested yet

- A teammate using it on real work.
- The questions step with a person answering. It has been tried once.
- Agents other than Claude.
- Repeated runs of the same case.
