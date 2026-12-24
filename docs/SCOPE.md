# Scope: what the AI Brain covers and what it does not

The AI Brain is a program that sits between an AI agent and everything the agent can touch. The agent can only *ask*. The brain decides, does the action itself, writes it down, and can always be stopped.

## Covered

| Thing | What the brain does |
| --- | --- |
| Stopping | Kill now, finish then stop, or pause. A stop holds until two different signed keys restart it. |
| Permission | Every action is checked. Anything no rule allows is blocked. |
| Keys and passwords | The agent never holds them. The brain uses them on its behalf. |
| Rules and log | Rules are signed. The log is a chain, so edits show. |
| Isolation | The agent runs in a cage: no network, no user files, empty environment. |
| Many agents | One stop reaches all of them. |
| Agents built with other frameworks | One line guards their tools: permission, questions, log and stop. But no cage. |
| Purposes | Ten uses banned by the EU AI Act are refused or shown to a person. This relies on what the person says the purpose is. |
| Moving machines | A shield under any planner, a STOP that brakes until the machine stands, and a stop box that cuts the power. In simulators and on a simulated chip only: [MACHINES.md](MACHINES.md). |

## Not covered

| Thing | Why |
| --- | --- |
| An AI that is not run through the brain | The brain only controls what goes through it. |
| A person who holds both keys and wants to do harm | Two-key control assumes at least one honest key holder. |
| Someone with administrator rights on the same computer | They can change the brain itself. The signed start check raises the effort; it does not remove the risk. |
| Bugs in Windows, Linux, Docker, Python or the CPU | We rely on them. |
| Whether an *allowed* action is wise | The rules say what is permitted, not what is a good idea. |
| What the agent says to a person in chat | Only its actions are gated. |
| Undoing | A stop prevents new actions. It does not reverse old ones. |

## Words

- **Agent**: the AI program being controlled.
- **Action**: one request to use one tool, such as "write this file".
- **Effect**: a real change outside the agent, such as a file on disk.
- **Stop service**: a small separate program that owns the stop, the log and the action permits.
