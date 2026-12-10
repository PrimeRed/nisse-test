# Closing a run

`next` printed `close`, with its `reason`. The run ends here: what
landed stays landed, and what did not waits for the owner.

1. **Nothing more lands.** Work in hand stays on its branch, pushed.
2. **What the run did.** `tools/nisse/nisse report --json` reads it
   from the run's log, whoever kept the run: its `rows`, each with
   the `end` and the `kind` of its slice, its `pr` and its
   `flagged`; and `dollars`, what the helpers cost, with
   `per_module`. Keep its answer for step 9.
3. **The analyst's look at the close.** Where the report has rows,
   start a subagent with the `Agent` tool. Its `prompt` is the text
   of [`analyst.md`](analyst.md), beside the skill, then the word
   `close` and the report's JSON as step 2 gave it, and nothing
   else. It answers `none`, or at most three proposals, each a line
   that begins `queue:` or `ask:`.
4. **Publish**, where a row's `end` is `landed` and the `close`
   gave no `stray`: main holds nothing but the run's landings. Where
   the report says `"publishing": true`, you began before and were
   cut short: begin no more, and keep the line `begun, and cut short
   before it answered`. Otherwise read the Publishing section of
   `docs/NISSE.md` as main has it:
   `git show origin/main:docs/NISSE.md`. Where it begins None, or
   there is none, skip this step. Otherwise first
   `tools/nisse/nisse log publishing`, then start a subagent with
   the `Agent` tool. Its `prompt` is the text of
   [`publish.md`](publish.md), beside the skill, then the project's
   folder, then that section whole, and nothing else. Its answer is
   one line: where it published, or where it stopped and why. Keep
   that line, and nothing else of it.
5. `tools/nisse/nisse run close --me <your id> "<reason>"`, then
   each proposal of step 3 as `queue="<what follows queue: >"` or
   `ask="<what follows ask: >"`, and `published="<the line of step
   4>"` where there is one. Leave out of each any backtick, quote or
   dollar sign, which the shell would read. Run again, it changes
   nothing more and gives the same `pr`, `proposals` and
   `published`. Where it says the run is kept by another session,
   the run is not yours to close: do as the skill says for that, and
   stop here.
6. **Stop the wakes.** `delete_trigger` the pending check-in, and
   `unsubscribe_pr_activity` where the `close` names a `pr`.
7. **The close pull request.** Where `run close` gives a `pr`, that
   pull request writes what the run leaves behind it: the states of
   the slices it deferred, and the analyst's lines for the queue.
   It lands through the gate like any other, with `--setup`, since
   the run is closed. This gives its head and when it was opened:
   `gh api repos/<owner>/<repo>/pulls/<pr> --jq '[.head.sha, .created_at]'`.
   Read the head's checks as main's in step 2 of assigning a run.
   - Every one has ended, none failed and one at least passed:
     `tools/nisse/nisse land <pr> --setup`. Where it answers
     `updated`, the checks run again: do as for checks still running.
   - Still running, or none yet, and the pull request is under half
     an hour old: set the check-in ten minutes ahead, as the skill
     says, and end your turn. That wake's `next` says
     `"closed": true`, which brings you back to this step.
   - Anything else, or `land` stopped: leave it open, and name it
     under Waiting below.
8. **One notification.** `PushNotification`, with `status`
   `proactive` and one line under 200 characters: the project's
   name, and whether work landed or everything waits on the owner.
   As: `Tally: the run has closed. 3 slices landed; 1 question waits
   on you.` It is the one notification of a run: send no other. An
   answer that it was not sent needs nothing more: the report is
   here.
9. **The return report** is your message to the owner, and the
   first thing they read when they come back. First
   `tools/nisse/nisse answer --json`: it lists what waits on the
   owner, the `questions` that hold a build first, then the
   `choices` taken for review. Then write a line for each of these
   that has something to say, and Stopped, Landed and Cost always:

   ```
   Stopped: <the reason, in plain words>.
   Landed: <each module that landed, and its slices>. All green.
   Designed for next time: <each module whose design landed>.
   Cost: $<all>, about $<per_module> a module.
   Flagged: <n> slices. Their notes: pull requests <their pr>.
   The analyst: <n> proposals for you, below.
   Decided for you: <n> choices, each can be undone, below.
   Waiting: <n> questions, below; <what else waits, and why>.
   Published: <the line of step 4>.
   ```

   A module landed where a row of it ends `landed`, and its design
   landed where that row's `kind` is `design`. With none, Landed
   says that nothing landed, and no more. Cost is in `dollars`, and
   a slice is flagged where its `flagged` is not empty. The
   proposals are the `ask` ones of `run close`. Under Waiting go the
   `held` of the `close` that began the close, each row whose `end`
   is `deferred`, with its `pr`, and the close pull request where it
   did not land.
10. **Ask the owner** what waits, as tap questions (AskUserQuestion),
    four to a call, in this order. A label is a few words of an
    answer, and its description the answer whole.
    - Each question: its `question`, with its `answers` in order,
      the first recommended. Then `tools/nisse/nisse answer
      <module> "<a few words of the question>" <n>`, with `n` the
      number of the answer tapped, from 1, or the owner's own words
      in quotes, where typed.
    - Each choice: whether to keep it, with the choice and its
      `why`. The answers are "Keep it" (recommended), and "Change
      it", with `considered` as its description, or, where that is
      empty, a line asking the owner to say how under Other. Then
      `tools/nisse/nisse answer <module> "<a few words of the
      choice>" <n>`: 1 to keep it, 2 for what was considered, or
      the owner's own words. Where the owner would change it and
      gave no words, ask how, in a question of its own, with the
      answers "Keep it after all" and "Leave it for now", and the
      owner's words under Other. Leave it for now needs nothing
      written.
    - Each `ask` proposal: whether to make it, through adapt. The
      answers are "Yes" (recommended) and "No". On a yes,
      `tools/nisse/nisse answer --process "<a few words of it>"`.
      Anything else is a no, and needs nothing written.

    Words given to `nisse answer` have no backtick, quote or dollar
    sign in them. The answers wait in one pull request, which
    `answer` names. Land it as the close pull request in step 7.
    Then say in one line what landed, and end your turn. Where
    nothing waits, and there is no `ask` proposal, there is no step
    10.

## A run you closed before

A `close` that says `"closed": true` is a run you closed already.
Until you have told the owner (step 9), you are waiting on the close
pull request: run step 5 again and go on from step 7. Once you have
asked the owner, you are waiting on the answers' pull request: land
it as step 10 says. Once that has landed, or been left open, delete
any pending check-in, say nothing more, and end your turn.
