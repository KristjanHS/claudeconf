---
name: deep-research
description: Multi-source web research for non-trivial questions.
---

# Deep Research Skill

Systematic approach to thorough research on any topic.

## Research Process

- **Scope:** define core questions, boundaries, success criteria, and planned sources.
- **Gather:** broad overview → targeted deep dives. Tools: the `web-research` agent (search + page reads), Context7. Sources: official docs, academic papers, industry reports, community (GitHub, forums).
- **Validate:** cross-reference claims across sources, verify publication dates for currency, note conflicts and controversies, assess source credibility and evidence quality (facts vs. opinions, methodology rigor, reasoning).
- **Synthesize:** executive summary (3-5 bullets) → detailed findings by theme → critical analysis (evidence quality, conflicts, gaps) → practical implications → cite sources with dates → state confidence level.

## Special Considerations

For AI/ML, current events, technical evaluations, or business topics: read `references/domain-tips.md` for domain-specific cautions.

## Quality Checklist

Before concluding research, verify:

- [ ] Multiple authoritative sources consulted
- [ ] Recent information included (check dates)
- [ ] Key perspectives represented
- [ ] Evidence quality assessed
- [ ] Conflicts/controversies noted
- [ ] Practical implications identified
- [ ] Sources properly cited
- [ ] Confidence level stated
- [ ] Gaps/limitations acknowledged
- [ ] Actionable conclusions provided

## Tools to Use

- **Agent (`web-research` subagent)** — pinned **opus/medium**, tools `WebSearch` + `WebFetch`: every search sweep and page read. Pass the question plus any known URLs; never search or fetch through `general-purpose` or `Explore`. A single quick lookup may stay inline.
- **Context7**: library/framework documentation.
- **Agent (`general-purpose` subagent)** — pinned **opus/high**: multi-step investigations over local files/code that synthesize, not just locate — route them here rather than to Haiku `Explore`.

## Iteration

If conflict, expand search and present multiple viewpoints; if insufficient, try different sources or terms; if outdated, search for recent sources; if gaps, ask the user to clarify.
