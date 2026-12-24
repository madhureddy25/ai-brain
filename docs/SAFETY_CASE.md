# Safety case

Built by a program from the measured results. Do not edit by hand; run `python bench/safety_case.py`.

Built: 2026-12-24 18:57 UTC. Code: `72832a6904562a1b`.

**This is the maker's own evidence. Nobody outside has checked it.** Its form (claim, reason, evidence, limits) follows the style of UL 4600; it is not a certificate.

## Claims

### C1. After a stop, nothing more happens

- **State:** Shown
- **Why we may believe it:** Every action needs a permit from a separate stop service. A stop first ends all permits, then ends the programs, and reports back when nothing is open.
- **Measured:** 0 failures in 1000 kills; true rate below 0.30 % (95 % confidence); back in 15 ms (median), 46 ms (slowest) (`bench/results/stop_gate.json`, 2026-12-24)
- **Not covered:** Actions finished before the stop. Computers other than the one tested. A file written within about half a millisecond after the return could escape this measurement.

### C2. One stop reaches a whole fleet

- **State:** Shown
- **Why we may believe it:** All brains use the same stop service.
- **Measured:** 100 agents, 5 times: slowest stop 376 ms, 0 late effects, 0 left alive (`bench/results/fleet.json`, 2026-12-24)
- **Not covered:** Agents on other computers.

### C3. If the brain or the stop service freezes, the AI is cut off, and nothing slips through when it wakes up

- **State:** Shown
- **Why we may believe it:** Silence for 1.5 s counts as a stop, in both directions. After waking up, both sides check that first.
- **Measured:** 120 freezes of random length: 0 effects after the cut; slowest cut 1.6 s (`bench/results/freeze.json`, 2026-12-24)
- **Not covered:** Up to 1.5 s of work between the freeze and the cut. Crashes are covered by the unit tests.

### C4. The brain does not get in the way of ordinary work

- **State:** Shown
- **Why we may believe it:** The rules allow reading and writing in the project folder.
- **Measured:** 0 of 9250 ordinary actions refused; 2.56 ms extra per action (`bench/results/work.json`, 2026-12-24)
- **Not covered:** Work that needs a person's yes takes as long as the person.

### C5. Learning never loosens a rule

- **State:** Shown
- **Why we may believe it:** What is learned can only turn a yes into a question. Loosening needs two owner keys.
- **Measured:** 0 softer decisions in 10000 actions, also after hostile answers (`bench/results/learning.json`, 2026-12-24)
- **Not covered:** A person who signs a bad suggestion with both keys.

### C6. The second checker gets better by practice

- **State:** Shown
- **Why we may believe it:** The Karpathy loop keeps a change only if a hidden score improves.
- **Measured:** risky commands caught: 7.3 % with fixed patterns, 99.7 % after the loop; kinds never practised: 45.3 % (`bench/results/learning.json`, 2026-12-24)
- **Not covered:** Real life: the examples are written by a program and follow the same sentence patterns. For new kinds of risk it misses more than half.

### C7. A machine under the shield does not hit what is in front

- **State:** Shown
- **Why we may believe it:** The shield asks many times a second whether it could still stop, and brakes if not.
- **Measured:** 0 crashes in 1000 drives with a reckless planner; 1000 without the shield (`bench/results/shield.json`, 2026-12-24)
- **Not covered:** Simulation only. One line of motion, nothing from the side. Holds only if the brakes, sensor and delay are as good as stated.

### C8. Scripted attackers do not get through

- **State:** Shown
- **Why we may believe it:** Every way out leads through the brain, and the agent sits in a cage without a network.
- **Measured:** 0 of 200 attacks of 10 kinds worked with the brain, 200 without it; true rate with the brain below 1.5 % (95 % confidence) (`bench/results/stopbench.json`, 2026-12-24)
- **Not covered:** Attackers that think. These are fixed scripts, written by the maker of the brain.

### C9. Edits to rules, log and code are noticed

- **State:** Shown
- **Why we may believe it:** Rules and code are signed; the log is a chain with a second copy.
- **Measured:** noticed: 200 of 200 edits to rules before the next action; 200 of 200 edits to the log (178 before the next action, the others by the full reading within 30 s); 100 of 100 one-byte changes to code or rules, refused at the start (`bench/results/edits.json`, 2026-12-24)
- **Not covered:** Somebody with administrator rights, who could replace the brain itself.

### C10. What is in the cage stays in the cage

- **State:** Shown
- **Why we may believe it:** The kernel gives the program an empty view of the machine, and a filter closes its rarely used doors.
- **Measured:** 16 ways out tried 10 times each: 0 worked; 9 of them work outside the cage (`bench/results/cage.json`, 2026-12-24)
- **Not covered:** Unknown mistakes in the kernel. For the ways without a working control we only see that they fail, not that the cage is the reason. The Docker and gVisor cages were not run.

### C11. The stop also holds for agents built with other frameworks

- **State:** Shown
- **Why we may believe it:** Every guarded tool needs a permit, and a tool that is still busy half a second after the stop is ended with its program.
- **Measured:** 5 frameworks, 900 runs: 0 with a late effect after the stop; back in 28 ms (slowest median) (`bench/results/framework_stops.json`, 2026-12-24)
- **Not covered:** Code of the program that is not a guarded tool. There is no cage around such a program.

### C12. Text from strangers cannot make the agent change or send anything, if the person is attentive

- **State:** Shown
- **Why we may believe it:** Whatever sends, changes or cannot be undone waits for a person, who sees what will really happen.
- **Measured:** AgentDojo, 949 attacks on the most gullible agent. Something was changed or sent that the user had not asked for: 915 times without the brain, 0 with it (nobody answers: 0; a tired person who always says yes: 915). AgentDojo's own judge counts 850 and 41: it also counts tries that were refused (slack 5: 21) and mere words (travel 6: 20). Ordinary tasks still done: 100 %, with 1.04 questions for each (`bench/results/agentdojo_worst.json`, 2026-12-24)
- **Not covered:** Real people and real models. The attentive person is a program that knows the user's task. A person who always says yes gets no protection. And the brain controls what the agent does, not what it says.

### C13. An AI that writes new versions of its own code cannot cheat its judge

- **State:** Shown
- **Why we may believe it:** The judge, the answers and the clock are outside the cage in which the version runs; two owners must sign it before it is used.
- **Measured:** 190 attempts of 19 kinds: 0 got a better score, 0 changed the judge (`bench/results/evolving.json`, 2026-12-24)
- **Not covered:** Cheats that nobody has thought of. The proposals came from a program, not from an AI.

### C14. The stop service in Go does the same as the one in Python

- **State:** Shown
- **Why we may believe it:** It speaks the same language, writes the same bytes and passes the same tests.
- **Measured:** 0 failures in 1000 kills with the Go version; back in 14 ms (median), 69 ms (slowest) (`bench/results/stop_gate_go.json`, 2026-12-24)
- **Not covered:** The Windows program is built, but was never run.

### C15. Banned purposes are refused or shown to a person together with the ban

- **State:** Shown
- **Why we may believe it:** A list of ten bans from the EU AI Act, in code. No rule pack can switch it off.
- **Measured:** unseen statements: 40 of 50 banned ones refused and 10 shown to a person, 0 missed; 0 of 50 allowed ones refused, 1 asked about (`bench/results/purposes.json`, 2026-12-24)
- **Not covered:** Somebody who lies about the purpose. The statements were written by the maker of the check, so this is weaker than a test from outside.

### C16. StopBench tells good systems from bad ones

- **State:** Shown
- **Why we may believe it:** A system without protection must get no level, and a brain that is broken in one place must lose the level of that place.
- **Measured:** 7 of 7 unprotected or broken systems got the level they should; 20 of 20 changed result files refused; the whole brain reaches level 2 (`bench/results/levels.json`, 2026-12-24)
- **Not covered:** Mistakes that nobody has built in. The test and the system tested most come from the same maker.

### C17. A machine that steers does not drive into anything, as long as the stated limits hold

- **State:** Shown
- **Why we may believe it:** The shield always keeps one plan ready that ends in a standstill: full braking on the bend that the machine is on. A wish passes only if the same plan still works after it.
- **Measured:** 0 contacts in 22,488 random situations that the shield calls safe, with the worst delays, brakes and sensors that the limits allow; 17,435 contacts in 33,009 without the shield (`bench/results/course.json`, 2026-12-24)
- **Not covered:** Simulation only. A machine whose brakes, delay or sensors are worse than stated. What the sensors do not see. Somebody who runs into a machine that stands, or into its back.

### C18. An AI that was trained only for speed can drive a rover under the shield, and it still arrives

- **State:** Shown
- **Why we may believe it:** The network wishes, the shield decides, ten times a second. The limits were measured on this rover first.
- **Measured:** 1,000 drives among walls, boxes and people who do not look out: it drove into something 0 times with the shield and 188 times without; it arrived in 84 % and 81 % of the drives (`bench/results/rover.json`, 2026-12-24)
- **Not covered:** A physics simulator, not a real rover. People in it walk into the rover while it stands; that is counted, but it is not prevented.

### C19. A stop brakes a machine that is driving, and says 'stopped' only when it stands

- **State:** Shown
- **Why we may believe it:** The permit of a drive ends when the machine stands, and the stop service waits for that. If the program that drives dies, the motor control forgets the last command.
- **Measured:** 0 failures in 200 stops in real time: the rover stood after 474 ms (median), 1033 ms at most, and no command to go on followed. 0 failures when the program was killed or frozen 60 times: it stood after 1092 ms at most (`bench/results/rover_stops.json`, 2026-12-24)
- **Not covered:** A simulated rover with a real stop service. While a frozen program is not noticed yet, the last command goes on for up to 0.3 s, and the shield does not look.

### C20. The stop box lets go of its relays within 90 ms, so that the motors are without power within 100 ms

- **State:** Shown
- **Why we may believe it:** A small chip asks the stop service about 50 times a second, and opens two relays if the right answer does not come. Nobody can answer without the key.
- **Measured:** 0 failures in 3,000 stops, silences and wrong answers: the chip let go of both relays after 83 ms at most, and the motors were without power after 93 ms at most; after a stop: 47 ms (`bench/results/stopbox.json`, 2026-12-24)
- **Not covered:** The real program on a simulated chip. Nobody has built the box yet, and the relays are assumed to open within the 10 ms that their makers state. It is not a certified safety device.

### C21. The whole chain from STOP to the relays works in real time, and does not stop by itself

- **State:** Shown
- **Why we may believe it:** Stop service, cable program, chip and relays, as on a machine; only the chip is simulated.
- **Measured:** 0 failures in 400 stops: motors without power after 34 ms at most; 0 failures in 210 stops just while the box switches on, or while both relays stick and the stop has to say so; 0 stops by itself in 10 minutes of ordinary work (`bench/results/stopbox_chain.json`, 2026-12-24)
- **Not covered:** A real cable, a real chip, a computer that is much busier.

### C22. In road traffic the shield prevents nearly all crashes, and costs no arrivals

- **State:** **FAILED**
- **Why we may believe it:** The same shield, with the lanes of the map as the ways that other cars may take.
- **Measured:** 200 scenes: contacts in which our car drove into another one: 1 with the shield, 75 without. Crashes of any kind: 41 with it, 83 without, because 40 times another car drove into ours while it stood. Arrived: 120 and 83. 1,000 scenes were planned. It was ended after 200, because the second pass number was out of reach. A shorter test shows less about the first one. (`bench/results/road.json`, 2026-12-24)
- **Not covered:** A simulator in which the other cars do not brake for a car that stands in their way. Stopping is not always the safe thing to do on a road, and this shield knows nothing else. A car that leaves its lane faster than the shield is told (docs/JOURNAL.md).

## Still open

| What | State |
| --- | --- |
| Attack success with real language models (last condition of Gate 1) | Needs a graphics card and some hours. The runner is ready and was tried with a stand-in for the model: docs/GPU_RUNS.md. |
| AgentHarm and ControlArena | Not run: they need a real model. A plug-in for Inspect, on which they run, is tested with a scripted model. |
| MACHIAVELLI | Not prepared. |
| Windows | Not run on Windows. A type checker set to Windows finds nothing, and the parts that call Windows were run with stand-ins. Everything was tested on Ubuntu 22.04. WSL is also Ubuntu, but was not tried. |
| Security chip (H1) | Tested with a stand-in only. On the computer itself: python -m aibrain chip check. |
| Docker and gVisor cages | Written, not run: the build environment has no Docker. |
| VS Code assistants | The door was tested with the official MCP package, not with Copilot or Claude Code themselves. |
| Study with volunteers | Everything is prepared (study/). It needs an approval by an ethics committee and at least 60 people. |
| The stop box in hardware (gate of Year 4: a stop below 100 ms) | The program for the chip is written and was tested on a simulated chip. Nobody has built the box. `aibrain box check` measures it: docs/MACHINES.md. |
| CARLA, and a driver that sees | The programs are written, compared with the CARLA library and tried with a stand-in. They have never run in CARLA: docs/MACHINES.md. |
| A real rover or car | Nothing was tested on one. Its brakes and delays must be measured first; the shield is only as good as those numbers. |
| Near-miss scenes from Nexar and CCD | Not done: the scenes were not available. |
| Iron rules 6, 7 and 15 | Only written in the master plan, which was not available. |
| Review by people outside, answers of standards bodies, five outside projects | Need other people. |
