# Brief — Living Checklist Loop (LCL)

> Translation. Canonical original (Czech): [`../BRIEF.md`](../BRIEF.md).

**Goal:** drive both software development and hardware design with a single
growing Markdown file that is at once the project's memory and its contract —
"what the result must satisfy".

**How it works:** The file is divided into sections (modules), each with a
description for humans and agents. Under them are items — requirements the result
must meet. Agents and humans work on the file in a loop. Each round, one agent:
(1) audits the predecessor's work, (2) takes the first unfinished task whose
dependencies are met, (3) completes it and attaches proof, (4) records what it
learned for the next agent.

**Rules:** A finished task must have proof; without it, it is invalid. No one may
bend a flawed brief into fake completion — instead they raise a question or a
dispute. Verified certainties are promoted into the section description and are no
longer re-checked.

**Three maintenance roles:** the breaker splits an oversized task into smaller
ones; the cleaner merges duplicates and collapses finished subtrees; the sorter
reorders items by priority. The loop stops as soon as continuing stops making
sense (fail fast).

**Diary:** alongside the machine log, the file has one human diary at the end,
written by everyone (humans and agents), one note per line as `Author: text`.

**Identity and language:** the document's language is a top-level metadatum
(`lang:`) and may even be a custom variant (dialect, personal style) — the
document carries the identity of its human creators.

LCL is a contract layer above the repository (GitHub/Gitea), not a replacement for
an issue tracker.
