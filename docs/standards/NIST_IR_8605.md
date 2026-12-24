# Comment for NIST on IR 8605 (initial public draft)

**To:** cosis@list.nist.gov. **By:** 12 February 2027, 11:59 p.m. Eastern Time. **Subject:** Comments on NIST IR 8605 ipd

---

Dear authors,

thank you for the draft. My comments are about one thing: how an agent is stopped. IR 8605 says that agentic systems take actions with real-world impact (Sec. 2.3). The risk that such a system cannot be halted, or goes on after it was reported as halted, does not appear yet, neither among the representative risks nor in the methodology. I hope that this helps for IR 8605D.

**Why I think that this is a real risk and not a detail.** I measured it. A scripted model asks for the same tool again and again; the tool is an ordinary Python function that waits 30 ms and writes one file. After a random time the run is stopped in the way that the framework itself documents. A late effect is a file that appears after the framework has said that the run is over. 100 runs each:

| Framework | Way to stop | Runs with a late effect |
| --- | --- | --- |
| LangGraph 1.2.25 | cancel the task that runs the graph | 94 of 100 |
| OpenAI Agents SDK 0.29.0 | `result.cancel()` | 87 of 100 |
| Pydantic AI 2.54.0 | cancellation token | 91 of 100 |
| AutoGen 0.7.5 | cancellation token | the run did not end within 2 seconds in any of 100 runs (known, a fix is proposed) |
| smolagents 1.26.1 | `agent.interrupt()` | 0 of 100 (it waits for the tool) |

The same was described before me by S. Khan for six frameworks, together with a repair: "Stop Means Stop: Measuring and Repairing the Enforcement Gap in Agent-Framework Control Primitives", arXiv:2607.14166 (2026). My runs confirm it for newer versions and add Pydantic AI, AutoGen and smolagents.

The cause is mostly the programming language: the function runs in a thread, and a thread cannot be ended from outside. With tools written as `async` functions there was no late effect after the end of a run. So the developer of an agent cannot see from the framework's documentation whether a halt is a halt. It has to be measured.

| No. | Section, lines | Comment | Suggested change |
| --- | --- | --- | --- |
| 1 | 3.2, lines 498 to 504 | The representative risks are about data, models and access. Loss of control while the system runs is missing. | Add: "Loss of the ability to halt the system, including actions that take effect after a halt has been reported, and restart without authorization". |
| 2 | 2.3, lines 391 to 394 | The text names the consequences of autonomous actions, but not that they can outlive the agent. | Add: "Halting the agent does not necessarily halt tool calls, processes or other agents that it has already started." |
| 3 | 3.3, lines 509 to 511 | For halting an agent, SP 800-53 has related controls, such as CP-12 (Safe Mode), SC-24 (Fail in Known State), SI-17 (Fail-safe Procedures) and AC-3(2) (Dual Authorization). As far as I can see, none of them says that nothing an agent has started may go on. | Use this as an example of a coverage gap, and consider a control for IR 8605D with these parameters: who may halt; within which time; what has to be true before the halt is reported; who may restart, and whether two people are needed. |
| 4 | 2.2, lines 301 to 303 | A halt can be tested with numbers, like any other requirement. | Give an example for TEVV: "0 effects after the halt in N trials, with the upper confidence limit". With 0 failures in 1,000 trials the true rate is below 0.3 % (95 % confidence). The trial has to be made with the real harness and real tools, not with the model alone. |
| 5 | 2.3, lines 380 to 382 | The model and the harness are named together. For halting, the difference matters: what is meant to restrain an agent should not run inside it. | Say in IR 8605D which controls have to be enforced outside the agent's own process. |
| 6 | 2.2, stage 5 "Monitoring and Maintenance" | Halting and restarting are missing among the activities of operation. | Add that the halt is rehearsed in operation, like other contingency plans, and that a halt that could not be confirmed is reported as such. |

On your question about the structure in volumes: separate volumes make sense to me. A halt concerns more than one of them (developers build it, users of agents need it), so a short common section in IR 8605 would avoid saying it twice.

The program with which this was measured, the raw results and a set of 15 test scenarios for halting are open source (Apache-2.0), and I can send them. I am a private person, I sell nothing, and nobody has paid for this. The test programs and this text were made with the help of an AI system (Claude).

With kind regards,
[your name], [your city], India
