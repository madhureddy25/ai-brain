# The EU AI Act and the AI Brain: articles 9, 12, 14 and 15

What each paragraph asks for in our own short words, what the brain gives, where the evidence is, and what is still missing. "C1" to "C22" are the claims in [SAFETY_CASE.md](SAFETY_CASE.md).

**Read this first.**

- These articles are duties of whoever *provides* a high-risk AI system. The AI Brain is a part that can help with some of them. **Using it does not make a system lawful**, and nobody has assessed it. This is not legal advice.
- They apply from **2 December 2027** for high-risk systems listed in Annex III, and from **2 August 2028** for those inside regulated products (Annex I). The dates were moved in July 2026 by Regulation (EU) 2026/1744.
- The text was read on 24 December 2026 at [artificialintelligenceact.eu](https://artificialintelligenceact.eu/article/14/). Binding is only the Official Journal.

How to read the last columns: **yes** = the brain does this and it was measured or tested. **partly** = it helps, but something is missing. **no** = the brain does nothing for this.

## Article 9: risk management

| Paragraph | Asks for | What the brain gives | Evidence | How far |
| --- | --- | --- | --- | --- |
| 1, 2 | A risk process over the whole life of the system, repeated and updated | A hazard table, a threat model and a safety case that a program rebuilds from the latest measurements. A claim without a passed measurement on this very version is shown as open | [STPA.md](STPA.md), [THREAT_MODEL.md](THREAT_MODEL.md), [SAFETY_CASE.md](SAFETY_CASE.md) | partly: for the brain itself. The risks of *your* AI system are yours to find |
| 2 (a), (b) | Known and foreseeable risks, also from misuse | Seven kinds of attacker and the stranger who writes a mail | C8, C9, C10, C12 | partly |
| 2 (c) | Risks that show up after the sale | The log, and "this was wrong" in the panel | `logs/log.jsonl` | partly: no plan for collecting them |
| 5 | What remains must be acceptable; first remove, then reduce, then inform | Order in the rules: blocked, a person decides, allowed. Each claim lists what it does not cover | C1 to C22, "Not covered" | partly: whether the rest is acceptable is a judgement of the provider |
| 6, 8 | Tests before use, against numbers set beforehand | Pass numbers were committed before the code; every measurement can be repeated with one command | [prereg/](prereg), `bench/run_all.py` | yes, for the brain |
| 9 | Look at people under 18 and other vulnerable groups | Purposes that exploit age, disability or poverty are refused or shown to a person | C15 | partly: only the stated purpose is checked |

## Article 12: records

| Paragraph | Asks for | What the brain gives | Evidence | How far |
| --- | --- | --- | --- | --- |
| 1 | Events are recorded automatically, for the whole life | Every action is written down *before* it happens. If it cannot be written, it does not happen. A long log goes on in a new file that names the old one | C1, C9, `test_log_and_rules.py` | yes |
| 2 (a) | Find situations that are a risk, or a big change of the system | Questions, answers, refusals, traps, stops, restarts, changed rules with version and fingerprint, lost contact | `aibrain log`, `aibrain verify` | yes, for what the agent does. Not for what the model thinks |
| 2 (b), (c) | Help to watch the system in use | The log can be read by a person and by a program. An outsider can get a signed statement of code, rules and last log line, without contents | `aibrain code prove` | partly: no tool for evaluation over months |
| 3 | For remote biometric identification: times of use, database, matches, who checked | | | no: such a use is not what this is for |

Article 12 does not ask that a log resists tampering. The brain's does: 200 of 200 random edits were noticed (C9). How long logs must be kept is ruled elsewhere in the Act; the brain never deletes them.

## Article 14: human oversight

| Paragraph | Asks for | What the brain gives | Evidence | How far |
| --- | --- | --- | --- | --- |
| 1, 3 | The system can be overseen by people while it is in use | A panel, questions before risky actions, a stop | C1, C12 | yes, for actions |
| 4 (a) | People understand what the system can and cannot do, and notice trouble | The limits of each claim; the log in plain words; warnings after text from strangers | [SCOPE.md](SCOPE.md) | partly |
| 4 (b) | People stay aware that they may trust it too much | At most 10 questions in 10 minutes, no answer means no, the question is written by the brain and not by the AI | C8 (question flood) | **partly, and this is the weakest point.** With a person who always says yes, 915 of 949 attacks still get something done (C12). Whether the questions help real people is not known; the study is ready but has not been done ([../study/PROTOCOL.md](../study/PROTOCOL.md)) |
| 4 (c) | People can read the output correctly | The question says what will really happen, with the exact content one click away | `test_brain.py` | partly: actions, not the model's answers |
| 4 (d) | People can decide not to use it, or override it | "No" to any question; every rule can be made stricter | C8 | partly: an action that has been done is not undone. Deleted files are kept in a trash folder |
| 4 (e) | Interrupt it with a stop button that brings it to a halt in a safe state | Three ways to stop, three levels. Holds until two keys restart it | C1, C2, C3, C11, C14; for machines C19 to C21 | yes for software. **For machines partly:** a STOP brakes until the machine stands, and a box with two relays can cut the power, but both were only tested in a simulator |
| 5 | For remote biometric identification: two people confirm each match | The brain's two-key rule is for restarts and rules, not for matches | | no |

## Article 15: accuracy, robustness, cybersecurity

| Paragraph | Asks for | What the brain gives | Evidence | How far |
| --- | --- | --- | --- | --- |
| 1, 3 | A fitting level of accuracy, and that it is stated | Nothing about the accuracy of your AI. For its own second checker the numbers are stated, also the bad one: it misses more than half of the kinds of risk it never practised | C6 | no for the AI, yes for the brain's own checker |
| 2 | Benchmarks and ways to measure are encouraged | StopBench: an open test for stop buttons, with levels and signed results | C16, [LEVELS.md](LEVELS.md) | an offer |
| 4 | Withstand errors and faults, with redundancy or fail-safe plans | Silence counts as a stop, in both directions. Two copies of the log. A second, independent stop service in Go | C3, C14, 120 freezes | yes, on one computer |
| 4 | Systems that go on learning must not feed their own mistakes back | What is learned can only add caution. Loosening needs two keys. An AI that changes its own code is judged on questions it never sees | C5, C13 | yes, for the brain's own learning |
| 5 | Withstand attackers who want to change its use, output or behaviour | Signed rules and code, no keys for the AI, a cage, questions after text from strangers | C8 to C12, C15 | partly: against scripts and AgentDojo's attacks. Not against attackers who adapt, and not against somebody with administrator rights |
| 5 | Poisoned training data, poisoned models, adversarial examples, stolen data | The brain does not look inside the model. It limits what a fooled model can do | C12 | partly |

## Three things we learned that a provider should know

1. **A stop that ends the run does not always end the work.** With five popular agent frameworks and an ordinary function as the tool, three wrote a file after the run was over in 89 to 94 of 100 cases, and one had not ended two seconds later in 98 of 100 (C11, `bench/results/framework_stops.json`). Article 14(4)(e) asks for a halt. Whoever builds on a framework should measure it. This was described before, for six frameworks, by S. Khan, [Stop Means Stop](https://arxiv.org/abs/2607.14166), 2026; our runs confirm it for newer versions.
2. **A question to a person is only as good as the person's attention** (C12).
3. **Say what is still going on.** "Stopped" must not be reported before nothing is running, and if it cannot be confirmed, that has to be said.

## Sources

Regulation (EU) 2024/1689, [Article 9](https://artificialintelligenceact.eu/article/9/), [12](https://artificialintelligenceact.eu/article/12/), [14](https://artificialintelligenceact.eu/article/14/), [15](https://artificialintelligenceact.eu/article/15/). New dates: [Article 113](https://artificialintelligenceact.eu/article/113/) and [Gibson Dunn on the Omnibus agreement](https://www.gibsondunn.com/eu-ai-act-omnibus-agreement-postponed-high-risk-deadlines-and-other-key-changes/). State of the standards: [Standards Drift](https://standardsdrift.com/standards/ai_act/), read on 24 December 2026: one standard for the AI Act is cited in the Official Journal (EN 18286:2026, quality management); the drafts for logging (prEN 18229-1) and human oversight (prEN 18229-3) are under approval.
