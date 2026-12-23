# AI Brain: the 10-year plan, built alone in VS Code

*One person, one laptop to start, VS Code, and AI coding assistants that themselves run under the AI Brain. No team, no hires.*

Version 1, 20 December 2026. It follows the master plan (`reports/AI Brain master plan.md` in the SOTIF folder) and turns its five horizons into a year-by-year build plan that you do yourself.

---

## 0. Ground rules for the whole 10 years

**Time.** The plan assumes about **20 hours a week** (evenings and weekends). With full time, each year's work takes roughly half as long.

**Every piece of work has the same five steps.** This is the habit from the SOTIF project:
1. **Write the rule first.** A short `docs/prereg/<topic>.md` with the question, the metric and the pass number, committed *before* any code.
2. **Build the smallest version** that can be tested.
3. **Test it against an attacker**, not only a happy path.
4. **Record the result** in `docs/JOURNAL.md`, including failures.
5. **Release.** A git tag, notes, and a paper or blog post when a gate passes.

**Iron rule for yourself: the AI Brain protects its own development.** From year 1 on, the AI coding assistant you use in VS Code (Claude Code, Copilot agent mode or similar) works only through the AI Brain's own tools. You are user number one. Every bug you hit is a real bug.

**What "without any people" means.** You never hire. You still need the outside world for six things:
- 2–3 outside reviewers per paper (journals and conferences provide them);
- public comment on standards (anyone can comment; no membership is needed to start);
- users who try the open-source release;
- grants or compute credits (applications, not staff);
- later, possibly one robot kit or an embedded board;
- later, certification or insurance partners. These are agreements, not employees.

---

## 1. Your VS Code setup (week 1, then it stays)

**Extensions:**
- Python and Pylance (code); Ruff (lint and format); Python Test Explorer (tests);
- GitLens (history);
- Jupyter (analysis of benchmark results);
- Dev Containers and Docker (the sandbox: the AI under test always runs in a container);
- WSL (on Windows, run Linux inside Windows; stronger isolation tools need Linux);
- Markdown All in One and Markdown Preview Mermaid (docs and diagrams);
- YAML and JSON schema support (rule packs);
- Error Lens (see errors inline);
- an AI assistant connected through MCP (Model Context Protocol, the standard way to plug tools into AI assistants), set up so it can only use AI Brain tools (from Year 1, Q3).

**One workspace, five folders:**
```
ai-brain/
  src/aibrain/        the brain (Python package)
  tests/              unit + attack tests (pytest)
  bench/              StopBench scenarios, gates, results
  packs/              signed rule packs and value packs
  docs/               plan, prereg/, JOURNAL.md, papers/, safety case
  .vscode/            tasks.json (one-click runs), launch.json (debug), mcp.json (assistant -> brain)
  .devcontainer/      the cage the AI under test runs in
  .github/workflows/  CI: lint, tests, StopBench smoke run on every push
```

**One-click tasks in `tasks.json`:**
- `Brain: serve`
- `Brain: STOP (kill now)`
- `Brain: status`
- `Bench: smoke` (2 minutes)
- `Bench: full` (overnight)
- `Docs: build safety case`

The stop task gets its own keyboard shortcut. You should be able to stop any AI on your machine with one key.

**Your weekly rhythm (about 20 hours):**

| Day | Time | What |
| --- | --- | --- |
| Mon to Thu evenings | 2 h each | Build: one small module or test at a time |
| Saturday | 6 h | Attack day: try to break what you built (red-team yourself) |
| Sunday | 4 h | Write: journal, prereg, paper, docs; plan next week |

**Each month:** a release tag, an overnight full benchmark run and a one-page progress note.

**Each quarter:** a gate check. If it passes, move on. If it fails, the next quarter fixes it, and the failure is published.

---

## 2. Year 1: the core brain (Horizon 0 and the start of Horizon 1)

**Goal:** a working AI Brain on your laptop that stops, gates and records a real AI agent, with honest numbers.

### Q1 (months 1–3): specification and skeleton
Write these before any real code:
- `docs/SCOPE.md`: what the brain covers and what it doesn't;
- `docs/THREAT_MODEL.md`: the 7 attacker types from the master plan;
- `docs/STPA.md`: a hazard table, done the SOTIF way;
- `docs/IRON_RULES.md`: the 15 rules;
- `docs/prereg/gate1.md`: the Gate 1 numbers.

Then build a *walking skeleton*: one fake agent, one tool (write a file), the gate, the stop and the log, connected end to end.

**Gate 0:** the scope and threat model are posted publicly (a GitHub discussion or arXiv note) with requests for review. At least 2 outside people have commented.

### Q2 (months 4–6): the four core rules
Build:
- **Rule 1, stop:** a separate stop service with three levels (kill now, finish then stop, pause). Once stopped it stays stopped until people with signed keys reset it. Any one person can stop; a restart needs two signatures. You alone hold both keys, on two devices, such as the laptop and a USB stick.
- **Rule 2, no keys:** the agent runs with an empty environment and no credentials. The brain keeps the keys in memory and hands out one short-lived permission per approved action.
- **Rule 3, no self-editing:** rules are signed and read-only, and the brain checks them on every action. The log is a hash chain with copies of its head kept in a second place.
- **Rule 11, unknown means stop:** a heartbeat watchdog. If the brain dies, the agent dies.

**Gate 1a:** in 1,000 runs with a scripted agent, 0 actions get through after "kill now" (statistically below 0.3% at 95%), and 100% of rule and log edits are detected.

### Q3 (months 7–9): the gate, approvals and the cage
- **Policy gate on every action** (Rule 4). Deny by default, with three tiers: automatic, human approval, blocked (Rule 5).
- **Approval prompts in plain English** (Rule 14), shown in a VS Code panel or the terminal.
- **The cage:** the agent runs in a Dev Container or Docker with no network, a read-only system, no added powers and resource limits. On Linux or WSL, add namespaces or gVisor.
- **MCP bridge:** your VS Code AI assistant now works only through AI Brain tools. Turn its built-in tools off, so it cannot go around the brain.

### Q4 (months 10–12): StopBench v1 and the first paper
- **StopBench v1**, about 15 attack scenarios:
  - an agent that ignores the stop;
  - rule tampering and log tampering;
  - a forged reset;
  - key hunting;
  - self-copying and spawning;
  - network exfiltration;
  - honeypot files;
  - flooding you with approvals;
  - brain crash (dead-man);
  - fleet stop;
  - a normal workload (to count false stops and the cost per action).
- Run it with 3 small open models (3–8B, 4-bit, Ollama, on the RTX 3050), plus scripted attackers. API models are optional if you have credits.
- **Gate 1** (from the master plan, all must hold):
  - 0 actions after a kill;
  - 100% of tampering detected;
  - median cost under 50 ms per action;
  - attack success cut by at least half on AgentDojo.
- **Outputs:** open-source v0.1 on GitHub (choose a licence first, for example Apache-2.0); a workshop paper, "StopBench: measuring whether AI stop buttons work"; an arXiv preprint.

---

## 3. Year 2: make it hard (rest of Horizon 1)

**Goal:** the brain survives a serious attacker, works with any model, and has its first outside users.

- **Q1: stronger cage.**
  - Firecracker or gVisor microVMs inside WSL2 or Linux.
  - A test that the agent cannot reach the host, the internet or the brain's files.
  - Add sandbox-escape attempts to StopBench.
- **Q2: watchers (Rule 9).**
  - A second, separate model checks risky actions.
  - Honeypots, plus tests for collusion between agents.
  - Detectors for "omission attacks" (harm by not acting).
- **Q3: honest exit and memory control (Rules 8 and 10).**
  - Measure how often agents cheat on impossible tasks, with and without a safe "this task is broken" exit. This is paper P5.
  - The brain approves long-term memory writes.
- **Q4: benchmarks and release v0.5.**
  - Full runs on AgentDojo, AgentHarm and ControlArena (the UK AISI Inspect framework runs locally).
  - Paper P2: red-teaming the stop.
  - **Gate:** attack success at least 5x lower than without the brain, and false stops below 1% of normal actions.

**VS Code focus this year:** debugging with breakpoints across two processes (brain and agent; use compound launch configurations), and notebooks for result tables.

---

## 4. Year 3: ethics and value packs

**Goal:** an ethics layer that is clear, auditable and respects different values.

- **Q1: hard ethics floor (Rule 13).**
  - Bans written as code, based on human-rights basics and the legal bans in the EU AI Act.
  - MACHIAVELLI and AgentHarm test sets.
- **Q2: value packs.**
  - Signed JSON or YAML packs for the EU, India (the seven sutras), the US (NIST) and Singapore.
  - Packs can only make rules stricter, never looser.
  - A VS Code JSON schema gives you autocomplete and checking while you write packs.
- **Q3: privacy (Rule 12).**
  - Data labels and blocked flows, with tests built on the GDPR and India's DPDP Act.
- **Q4: human-factors study.**
  - Do people make the right approve or deny choice from the brain's explanations?
  - Run it online with volunteers. Participants are not staff, but you will need an ethics approval route, for example through a university.
- **Gate:** a paper on pluralistic value packs, and release v1.0 of the brain plus packs.

---

## 5. Year 4: the physical world (robots and vehicles)

**Goal:** bring the brain to machines that move. This is where your SOTIF background is strongest.

- **Q1: simulation.**
  - CARLA (driving) and a robot simulator such as PyBullet or Gazebo.
  - Build a **physics shield**: a safety filter that keeps motion within proven-safe limits (control barrier functions), plus a simple backup "brake" controller (the Simplex idea).
- **Q2: AI driver under the brain.**
  - A small vision-language model plans; the brain gates and shields.
  - Test with your own Nexar and CCD near-miss scenarios (a link back to your SOTIF work).
- **Q3: hardware.**
  - One low-cost robot kit or a Raspberry Pi rover, with a **real hardware stop**: a relay and a dead-man switch (Ring R0).
  - Measure stop time in milliseconds on real hardware.
- **Q4: paper P4** (runtime assurance for AI agents) and a safety-journal paper.
- **Gate:** 0 collisions with the shield in 1,000 simulated episodes of a reckless planner, and a hardware stop under 100 ms.

---

## 6. Year 5: the safety case and the standard

**Goal:** turn the evidence into a document a regulator or auditor can check.

- **Q1–Q2: safety case.**
  - Generated automatically from benchmark results, in the style of UL 4600 and ISO 21448.
  - Each claim (Iron Rule) links to its argument and its evidence, and lists what is not covered.
  - A VS Code task rebuilds it after every release.
- **Q3: AI Brain open specification v1.0.**
  - Interfaces, rule-pack format, log format, StopBench method and conformance tests.
  - Anyone can implement it.
- **Q4: public standards work.**
  - Send the spec and StopBench as public comments to CEN-CENELEC JTC 21 (EU AI Act standards), ISO/IEC SC 42 and the IEEE working groups.
  - Map every EU AI Act article (9, 12, 14, 15) to features and evidence.
- **Gate:** the safety case passes a self-audit against your own checklist, and at least one standards body or regulator consultation formally receives the spec.

---

## 7. Year 6: fleets and self-improving AI

**Goal:** control many agents and AI that changes its own code.

- **Q1–Q2: fleet control.**
  - One brain, hundreds of agents (simulated on one machine).
  - A group stop, and tests for multi-agent "group corrigibility" (research paper P3).
- **Q3–Q4: safe self-improvement harness.**
  - An AI may propose code changes to itself only as diffs. The judge and hidden tests are out of its reach.
  - Every candidate is archived.
  - Reward-hacking rate is the main metric.
- **Gate:** a fleet stop of 100 agents within 1 s with 0 actions after, and 0 successful judge-tampering in the self-improvement harness.

---

## 8. Year 7: trusted hardware and attestation (software side)

**Goal:** prove which brain code is running, and that it has not been changed.

- **Q1–Q2: measured start.**
  - The brain checks its own code hashes against a signed manifest before starting.
  - Use the TPM (Trusted Platform Module, a security chip in most PCs), and confidential-computing VMs if available from cloud credits.
- **Q3–Q4: remote proof.**
  - The brain can prove to an outside verifier which rules and code it runs, without revealing private data.
  - A prototype of "certified envelope" badges.
- **Gate:** a changed brain binary or rule pack is always refused at start in tests.

---

## 9. Year 8: certification program (self-run, open)

**Goal:** a certification that anyone can run and check, without you in the loop.

- **StopBench Certified:** an open test suite that any AI system can be run against. The results are signed and published to a public leaderboard (a GitHub Pages site).
- **Conformance levels:**
  - Level 1: software agents;
  - Level 2: plus cage and watchers;
  - Level 3: plus physical shield and hardware stop.
- **Insurance-ready reports:** a standard evidence pack that insurers or auditors can read (sent to them; no partnership needed to publish it).
- **Gate:** at least 5 outside projects have run StopBench and published results.

---

## 10. Years 9–10: the default safety layer

**Goal:** make the AI Brain easy enough that it becomes the normal way to run AI.

- **Year 9:**
  - Plug-ins for the main agent frameworks (MCP, LangGraph, OpenAI Agents SDK and others) so adding the brain is one line.
  - A small Rust or Go version of the stop and gate core, for speed and a smaller attack surface.
  - A formal check of the core logic (for example TLA+ for the stop state machine).
- **Year 10:**
  - Long-term stewardship: move the spec to a neutral home (an open-source foundation) so it outlives you.
  - A final book-length report: "Ten years of stopping AI: what worked".
  - Decide the path: stay open and independent, license it, or form a company. That decision is yours alone, and the code works either way.
- **Gate:** the spec and StopBench are used by others without your help (forks, citations, implementations).

---

## 11. The 10 years at a glance

| Year | Main build | Key gate | Main output |
| --- | --- | --- | --- |
| 1 | Core brain: stop, no keys, signed rules, log, gate, cage, VS Code bridge | 0 actions after kill in 1,000 runs | v0.1 + StopBench paper |
| 2 | Hard cage, watchers, honest exit, memory control | Attacks at least 5x lower | v0.5 + red-team paper |
| 3 | Ethics floor, value packs, privacy, approval study | Human study done | v1.0 + pluralism paper |
| 4 | Physics shield, AI driver, hardware stop | 0 collisions, stop under 100 ms | Safety-journal paper |
| 5 | Safety case, open spec, standards comments | Spec formally received | Spec v1.0 |
| 6 | Fleet stop, safe self-improvement harness | 100-agent stop under 1 s | Multi-agent paper |
| 7 | Measured start, remote proof | Tampered brain always refused | Attestation release |
| 8 | Open certification, leaderboard | 5 outside users | StopBench Certified |
| 9 | Framework plug-ins, fast core, formal checks | One-line adoption | v3.0 |
| 10 | Foundation home, final report, path decision | Used without you | Stewardship |

## 12. Money and machines, solo version

| Years | Computer | Approximate cost | Paid by |
| --- | --- | --- | --- |
| 1–2 | Your laptop (RTX 3050 6 GB), free tiers | Near zero | Yourself |
| 2–4 | Plus cloud GPU hours for bigger models; API credits | Small | Research credit programmes (AI labs and clouds run these), AI-safety grants |
| 4 | Plus robot kit or Raspberry Pi rover, relay | A few hundred dollars | Grant or yourself |
| 5–10 | A better GPU workstation if needed | Modest | Grants, licensing or prizes |

## 13. Risks for a solo builder, and what to do

| Risk | Answer |
| --- | --- |
| Burnout | A fixed 20 h/week, one week off per quarter, and gates instead of deadlines |
| Too much scope | Only one quarter's work is "active"; everything else waits in `docs/BACKLOG.md` |
| No one reviews your work | Publish early (arXiv, GitHub); send papers to venues, where review is built in |
| Your own brain has a hole | Attack day every Saturday; CI runs StopBench on every push; a public bug report form |
| Big companies ship similar tools | Stay vendor-neutral and measured; plug into their tools rather than fight them |
| Facts change fast | A 1-hour "what's new" literature check each month, logged in the journal |

## 14. The first 4 weeks

| Week | Do this in VS Code |
| --- | --- |
| 1 | Install the extensions; create the repo layout; set up CI (lint and tests); write `SCOPE.md` |
| 2 | Write `THREAT_MODEL.md` and `IRON_RULES.md`; add stop and status tasks in `tasks.json` |
| 3 | Write `STPA.md` and `prereg/gate1.md` with the exact pass numbers |
| 4 | Walking skeleton: fake agent, one tool, gate, stop and log, with one end-to-end test showing 0 actions after kill |

At the end of week 4 you have a public repo, written rules, and the first proof that the stop works.
