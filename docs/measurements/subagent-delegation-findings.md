# When delegating to a sub-agent is worth the tokens

This one is a literature review. I didn't measure any of it myself. I needed a rule for when my
implementation skill (`impag`) should hand a task to a sub-agent and when it should edit directly. The
figures below are other people's, with sources. I'm confident in the multipliers and the general rule,
and only moderately confident in the exact break-even for my own workload, which I didn't measure here.

## The short version

A sub-agent buys context isolation and parallelism. It costs a fixed startup tax: a fresh system
prompt, the instruction files again, and a re-read of every file it needs. Delegate only when the
isolation or parallelism is worth more than that tax. For implementation work this happens less often
than people assume. Anthropic's own write-up says most coding tasks involve fewer truly parallelizable
tasks than research does.

## The published numbers

- Agents use about 4x the tokens of a chat interaction. Multi-agent systems use about 15x. (Anthropic)
- Token usage alone explained about 80% of the performance variance on Anthropic's research eval. Much
  of the "multi-agent is better" result is spending more tokens. (Anthropic)
- Every sub-agent starts from scratch. Five sub-agents are five full context loads.
- A community estimate puts agent teammates in plan mode at about 7x a standard session, because each
  keeps its own context window. I treat this one as a rough estimate.

## Delegate when

1. The work is truly parallel: independent tasks on disjoint files that do not need each other's
   intermediate state.
2. The task needs reading more than about 3 to 4 large files, or long tool output, whose noise you
   don't want in the main thread. The sub-agent returns a conclusion and the dumps stay in its context.
   This is the strongest signal in the sources.
3. The output would not fit in one context window, or the task spans many complex tools.
4. You want an independent view: code review, verification. A fresh context hasn't inherited the
   author's rationalizations.
5. The task is valuable enough to justify a 4x to 15x spend.

## Edit directly when

1. Tasks are sequential and share context. If the next task needs what the last one learned, a
   sub-agent re-reads it all, so you pay the tax and lose the context.
2. The task is small: one or two files, a small diff, a clear spec. The parent already has the context.
3. The task is many small edits across several files that the parent would have to re-verify anyway.
4. Setup would cost more than the task.

## The gate I adopted

Dispatch a sub-agent only if at least one holds:

- it needs four or more large files, or long tool output, kept out of the main thread; or
- it runs in parallel with an independent sibling task; or
- it is review or verification that should have an independent context.

Otherwise edit directly. Editing directly is the default, and delegation has to be justified. My
skill had the right rule written as a footnote and "one sub-agent per task" written as the operative
step, and the model followed the operative step.

## How this fits my own measurements

My cost model shows the benefit side of case 2: a 10k-token read left in the main loop with 30 calls
remaining costs about 20x what a short returned conclusion costs the parent. See
[context-cost-model.md](context-cost-model.md). That figure ignores the sub-agent's own bill. The
numbers on this page are that bill. Both are true, which is why the gate is about large, noisy reads
and not about every task.

## What this does not show

I didn't measure the break-even for my own tasks. The multipliers come from research-style workloads
and may not carry over to implementation work. The file-count threshold is a heuristic from a blog
post and isn't a measured cut.

## Sources

- [How we built our multi-agent research system](https://www.anthropic.com/engineering/multi-agent-research-system),
  Anthropic: the 4x and 15x multipliers, the 80% variance figure, the parallelizability remark.
- [Manage costs effectively](https://code.claude.com/docs/en/costs), Claude Code docs.
- [Create custom subagents](https://code.claude.com/docs/en/sub-agents), Claude Code docs.
- [Claude Code Sub-Agents Explained](https://www.mindstudio.ai/blog/claude-code-sub-agents-explained),
  MindStudio: the startup-overhead rule of thumb and the 3 to 4 large files heuristic.
