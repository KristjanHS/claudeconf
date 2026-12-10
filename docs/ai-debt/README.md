# AI-agent code debt

What kinds of debt coding agents leave in a repo, how strong the evidence is for each, and how to find and fix
them safely. This is research I collected and organized, not something I measured myself, apart from local
examples from one of my own apps.

- [taxonomy.md](taxonomy.md): 77 debt types plus one ranking signal, each with its evidence, a detection
  method and whether the fix changes behaviour. Also covers where the sources disagree and what follows for a
  cleanup tool.
- [research-summary.md](research-summary.md): the first research round. A catalog of anti-patterns with
  detectors and safe fixes, the headline numbers, existing cleanup skills, and lessons from cleaning up an
  agent-built TypeScript app.

Start with the taxonomy. The research summary is useful if you want the detector rules and the safety
principles in one table.

The [`ai-debt-sweep`](../../.claude/skills/ai-debt-sweep/SKILL.md) skill applies the taxonomy: it runs a census over a
repo and writes a ranked cleanup plan. It executes the target's own tooling, so run it only on a repo you trust.
