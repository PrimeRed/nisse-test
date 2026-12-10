# The run's settings

Asked once, when a run is assigned. Every question is a tap question
(AskUserQuestion): at most four questions to a call and four answers
to a question, the recommended answer first and marked so. The owner
can always type another answer under "Other". Never ask for typed
codes such as "1a, 2c".

## As last time

`tools/nisse/nisse status --json` gives `last_run.settings`: what the
last run had. `tools/nisse/nisse run open` takes every setting it is
not given from there, so only what the owner changes is passed on.

Show the settings in plain words, one to a line. The line for the
count of modules also says how the run ends: once those modules are
built, or their phase where the run stops at its end, it writes the
designs one phase ahead, where it may design, and then closes. Name
those modules: the next phase's that are still stubs, as
`docs/INDEX.md` lists them. Then ask one question, with this
sentence in it word for word:

> Go is your word for everything this run does without you. It
> starts helpers, and it merges each pull request whose checks pass
> on GitHub. Nothing else is merged.

| Answer | Then |
|---|---|
| Go | open the run |
| Change some | ask which, in one call of three questions that each take several answers: the three groups below. Ask the chosen ones, show the settings again, and ask this question again |
| Change all | ask every setting below, then show them and ask this question again |

Only "Go" opens a run. The platform lets a session merge only on its
owner's own word, and this is where the owner gives it.

**On a first run** `last_run` is null. Its `settings` are null too
where the last run's issue cannot be read, and that is treated the
same. Ask the two models first, one after the other. Then show the
recommended answers for the rest, and ask the question above. Give
`run open` every setting then, not only what changed.

## The settings

Each row is one question. `run open` takes the last column.

**How much**

| Setting | Answers, the recommended first | Give |
|---|---|---|
| Modules this run | 2 (recommended) · 1 · 3 · a number, typed. Each answer names the modules it would cover: the next ones that are not built, in the order of `docs/INDEX.md`. The question adds that the run then writes the designs one phase ahead, where it may design | `modules=2` |
| Stop at the end of the phase | yes (recommended) · no | `stop_at_phase_end=yes` |
| May do, several | design · build · fix · pin · release · garden. All six are recommended. Six do not fit one question: ask design, build and fix in one, and pin, release and garden in the next, each answer with a line on what it is | `may_do=design,build` |
| From the queue, several | the open defect lines of `docs/QUEUE.md`, each with its module: the first four, and the rest under "Other". Asked only when there is one. Recommended: none | `queue="<the line, whole>"` once for each line; for none, `queue=` |

**How**

| Setting | Answers, the recommended first | Give |
|---|---|---|
| Choices about what the user sees | park them for me (recommended) · take the recommended answer when it can be undone, and list it for me to review | `choices=park` or `choices=decide` |
| Model for building and review | the owner's choice, with no answer recommended. Offer the families that `create_session` takes, as its own description lists them, and this conversation's own model by its id (`get_session`). It is fixed for the run | `model=<family or id>` |
| Model for tidy-up | a lighter family than the one above (recommended), the nearest first · the same as above. A tidy-up slice only brings docs back in line | `tidy_model=<family or id>` |
| Effort | high (recommended) · extra high · medium. Most of the gain arrives by high, and the level above costs much more for a little | `effort=high`, `xhigh` or `medium` |

**What else**

| Setting | Answers, the recommended first | Give |
|---|---|---|
| Leave alone, several | the next modules that are not built, each with the one line of its purpose. Recommended: none | `leave_alone=<module>,<module>`; for none, `leave_alone=` |
| Name | keep `<Name>` (recommended) · change | nothing: see below |

## A changed name

The name is `name:` in `docs/NISSE.md`, which is the owner's file,
so it changes before the run opens and through the gate.

Offer three folklore names that fit the project's work, each with a
line on who it is in the stories, and the project's own plain name.
No two projects share one: `list_sessions` shows the names in use,
as `<Name>-keeper`.

Then, on a branch off main, change that one line, push it, and open
its pull request with `gh api`. Subscribe to it, schedule a look
ten minutes ahead with `send_later`, and end your turn. No run is
open yet, so what comes then is not a wake: read the pull request's
checks. When they are green, land it with
`tools/nisse/nisse land <pr> --setup`, unsubscribe, and go on to
open the run. This is the one commit a keeper makes by hand.
