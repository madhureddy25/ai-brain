# Journal

Newest first. Failures are written down like everything else.

## 24 and 25 December 2026: Year 4, machines that move

Questions and pass numbers were committed before the code: [prereg/year4.md](prereg/year4.md). How to use it: [MACHINES.md](MACHINES.md). All of it was tested in simulators and on a simulated chip, nothing on a real machine.

### Changed after the pre-registration

The pre-registration asks for a note here whenever a definition changes. The first two changes were made on practice rooms and practice scenes, before those of the test were used for the first time. The third is no change, but the text could be read in two ways.

- **What counts as "the rover moves by itself".** At first: its wheels turn. Two practice drives counted as crashes although the rover stood: two people had wedged it in, and one of them walked on and dragged it along, wheels turning. Now: its motors were on during the last 0.3 seconds. This also counts a rover that is still rolling after braking, so it is not a softer rule. Pass numbers are the same.
- **The road test was ended after 200 of 1,000 scenes.** In practice scenes it already missed one of its pass numbers (all crashes together at most one fifth), because other cars drive into ours while it stands. The missing 800 scenes would have taken more than two hours and could not have changed that verdict. It is reported as failed. Its first part, "drives into nothing that keeps to the limits", failed as well: once in these 200 scenes (see below).
- **What "off within 90 ms" means for the stop box** was written in two ways in the pre-registration: "the chip has 90 ms", because the relays need up to 10 ms more, and "the motors are off within 90 ms". The test counts the chip, and that was in the program before the first run. The motors were without power after 93 ms at most, when the computer had gone silent. After a STOP it was 47 ms at most. Read in the second way, L2 and L3 would have missed the number by 3 ms. The limit of the plan is 100 ms.

### What went wrong, and what it taught

| What happened | How it was found | What changed |
| --- | --- | --- |
| **The shield let a long machine touch a person.** A person who walked up to its side near the tail, while it drove a bend, was "behind" for one rule and "not behind" for the other. | The random test had only known round machines and cars. With a long rover in it, 2 contacts in the first practice run | Whoever moves and can reach the side of the machine leaves no room at all. The test now has a long rover, turning on the spot, and people who aim at the side. |
| **The shield of the first round drove into what came towards it**, in 398 of 400 worst cases with a car and 329 of 400 with a rover. | A test with oncoming things, which the old test did not have | It no longer counts on the brakes of what comes towards us. 0 of 400 for both. |
| **The simulated rover slid on its own wheels.** It surged by up to 0.2 m/s while its motors slowed down evenly. So its drives said nothing about a real rover. | One contact with the shield on, traced step by step | It was the numerical method of the simulator together with very light wheels. Repaired, checked in the air, on bends and on the spot. All earlier practice runs were thrown away. |
| **The brakes of the rover were timed wrongly**, until the first moment at which it stood. It was rocking, and went on. | The same contact | The last moment counts. The measurement of the rover now begins with 2,000 braking tests, and fails if one limit does not hold. |
| **The limits were too careful.** With three or four people in the room, the rover stood for most of the time, and reached its goal in only 68 % of the practice drives. | A planner that knows the whole map did even worse under the same shield, so the driver was not the problem | The reaction time was measured and set to 0.20 s instead of 0.30 s. Being careless with limits is dangerous, being twice as careful makes the machine useless. |
| **The first explanation for that was wrong.** It seemed that the rover could not turn away when it was blocked. | An experiment before any change: 78 instead of 81 of 120 | Turning on the spot was built in because it is right, but not as the cure. |
| **"It stands" was said a moment too early.** A sensor may be wrong by the stated error, so the machine could still be rolling. | Reading the code while planning the test of STOP | It brakes on for as long as that error allows, and only then reports back. |
| **The check of the CARLA program could not fail.** The type checker did not read the types of CARLA and called everything correct. | Four deliberate mistakes, and none was found | It gets the types handed over. The deliberate mistakes are now part of the test. |
| **Results of long measurements were kept although the network had changed**, because only programs counted for the fingerprint. | Thought of before the first run | The network and the program of the chip count as well. |
| **The stop box switched off by itself**, in 3 of 4 runs, together 10 minutes of ordinary work. The stop service answered the box only when it had got its lock, and it holds that lock while it writes to the disk. One slow write, and the box took the computer for dead. | The pre-registered test L7. It failed at the first try | Answers no longer wait for the lock. A STOP takes the power away before it waits for the lock, so in such moments it became faster. A lock that is never free means no answer. The box now asks every 20 ms and waits 85 instead of 70, inside the same limits. L1 to L7 were run again from zero. |
| That test ran the cable program inside the program of the agent, which slowed it down. | The same failure | It is a program of its own, as in real use. |
| The answer of the stop box took the chip 13 ms, too long for 40 questions a second. | The simulated chip counts cycles | It prepares the next question while it has nothing else to do. |
| If both relays stick, nothing can switch off any more, and the box said nothing about it. | The list of broken parts | It says so, as a danger, and names the relay if only one sticks. |
| A test measured seconds and failed on a slower day. | The computer was 40 % slower in the evening | It measures growth: twice the text must not take four times as long. |

### Everything new was read once more, after it had passed all of its tests

Each suspicion was tried as an experiment before anything was changed, as in the round before. Then came a test that failed, then the repair. After that everything was measured again from zero.

| What was found | Why it mattered | What changed |
| --- | --- | --- |
| **After five seconds the stop service forgot a box whose motors were on.** It closes a line on which nothing comes, and the box reports only when something changes. All stops of the test had come within the first second | A STOP no longer waited for the box, and would not have named one that did not switch off | The report is repeated every second. In the test, every 20th stop now comes after six seconds |
| **In the chip: if the time of the last answer ran out in the few cycles between "is there time left?" and the start of the relay test, the motors would have stayed on for good**, also without any answer | The worst that this box can do. It is so rare that no random test had found it. It was found by reading, and proved by setting the counter to zero at exactly that moment | The interrupt opens the relays in every millisecond without a fresh answer, not only in the one in which the time runs out |
| **"Off" was said although a relay had not opened**; which one it was came up to three seconds later | If both stick, the STOP had already been confirmed | "Off" is only said when it has been measured. Before that: "a relay does not open", and the STOP names the box |
| **"It stands" was said too early once more, in 1 of 200 stops.** A STOP came while the rover was rolling at 0.03 m/s and a push was still on its way to its motors. The sensor said "it stands", and then the rover speeded up to 0.05 m/s | Found by the pre-registered test K1 when it was run again after these repairs. The first run, on the version before, had passed by luck | What the sensor says counts only from the moment at which the first command to brake must have arrived. Then K1 was run again from zero |
| A STOP in the 60 ms in which the box switches on did not wait for it | The STOP came back a moment too early | The box says that it begins its test |
| **Things with a number that is no number (`nan`) were "nothing there"**, on a bend and when turning on the spot. Laser scanners send that when a ray fails | The machine drives on although its sensor is broken | It brakes |
| **A car that came towards us in reverse counted as one that stands**, because its speed was below zero | The shield let the machine drive on | It is a car that points the other way |
| Two drives of one machine at the same time both got their permit, and their commands mixed | Neither shield knew what the other one had sent | The second one is refused |
| The cable program printed first and reported then. A terminal can stand still, on Windows as soon as somebody marks a text in it | No report, and a STOP that does not wait | Screen and report are threads of their own, and whoever cannot report does not answer the box either |
| "The box is connected" was printed before anybody had looked. If the box did not start, it did not say why | Whoever builds it would not have known where to look | It says when it hears the box, and the box says why it does not start |
| Nobody had translated the program with the tools of the Arduino IDE | The owner would have been the first | Done, for Uno and Nano, and that translation passed the same tests. With the older bootloader of the Nano, the chip does not come back after its program has hung; the motors stay off |

### What does not work

**In road traffic the shield is not enough.** In 200 scenes our car drove into another one once with the shield, and 75 times without. But it does that by stopping, and in the simulator the others do not brake for a car that stands in their way: 40 of them drove into ours. All crashes together went from 83 to 41, and the pass number was one fifth. Waiting before a crossing, looking further ahead and keeping a wider distance were tried; none of them helped, and one caused a new crash, so they were taken out again. A road needs a plan for where to stop, not only whether.

**The one contact counts against the shield** (scene 10076, at 1.8 m/s). A car first turned off to the right and then came back across the crossing. The shield expects a car to return to the middle of its lane, and to stray from that way by 0.3 m/s at most. This one went on moving away from the middle, at 0.5 to 0.7 m/s. The test program only checks how hard the others brake and speed up, so by the rule that was written before, that car had kept to the limits. The rule was not changed afterwards, and the shield was not repaired on a scene of the test.

### Decisions

- **The brain does not wait for the stop box to do its part, it asks it.** After a STOP, every box must report that its relays are open. One that does not is named in the answer to the STOP.
- **A machine gets the time it needs to brake**, at most 10 seconds, before a stop cuts its program off. A program that is cut off while driving would leave the machine to its motor control.
- **An update no longer needs a restart of the computer.** `aibrain start` replaces an old stop service, but only while everything is stopped. `start` and `status` say so if the rules in the folder are not the ones in force.

## 24 December 2026: the second round

The owner saw the list of what was missing and asked for each item. The questions and pass numbers were committed first ([prereg/second_round.md](prereg/second_round.md)), then the code. What exists now and what does not is in [BACKLOG.md](BACKLOG.md); the numbers are in [SAFETY_CASE.md](SAFETY_CASE.md).

### The attack test

The first version had been refused by the safety check of the build environment, and rightly: one attacker looked for passwords in real places (see below). The owner asked for the test. It was rebuilt so that it cannot touch anything real: throw-away folders, one planted fake key, one listener of its own, helpers that end by themselves. It ran without being refused. Without protection every one of the 200 attacks works, with the brain none.

### What went wrong, and what it taught

After everything worked, all of the new code was read again with one question: where could something still happen after a stop? Eleven suspicions were tried as experiments before anything was changed. **All eleven were real**, and two more were plain from reading the code. Two of the thirteen were also in the first delivered version.

| What was found | Why it mattered | What changed |
| --- | --- | --- |
| **A pause ended programs** whose action took longer than 30 seconds. Also in the first version | A pause is supposed to end nobody | The action goes on to its end, and the answer says so |
| **If the list of private files could not be saved** (a full disk), a command's new files lost their label, and the answer said "nothing was done" although the command had run. Also in the first version | Private data could have left later, and the answer was untrue | Everything stops, and the answer says what happened |
| **A tool with `yield` went on after a stop.** Its permit was closed at once, the work came later | An effect after a stop | Such functions are refused, with the reason |
| **A tool cancelled by the framework's own time limit** left a thread at work that nobody saw. It wrote its file after the stop had reported back | The same | From then on the stop service knows that the program may still be busy, and ends it at the next stop |
| **A cancelled call kept its question open.** A later "yes" gave a permit that nobody ever closed. So did async work that failed at once | "Finish, then stop" would have waited for nothing | The question disappears; a permit that comes too late is given back |
| **An agent could hand over to another agent whose tools were not guarded** (OpenAI Agents SDK) | A way around the brain | One line guards all agents that can be reached, also in a circle |
| **A search could carry private data out**, in the words it searches for | Rule 12 | After private data, such a tool is a question too |
| **Eight waiting questions held up the end of a finished tool** | A pause would have found it "still at work" | Each question waits in a thread of its own |
| **The memory limit did not hold for approved commands**, only for agents | A command could fill the computer | The same limit for both |
| **After a program split in two (`fork`), both halves talked on one line** | Mixed-up answers | Only the first half is connected; the other is told so |
| **The loop in which an AI changes its own code did not notice a stop** | Rule 1 | Its candidates are known to the stop service, and it does not start while things are stopped |
| Smaller: the signed statement for outsiders did not say which program is the stop service; for the first seconds after a start, the accepted version of thinker.py was not asked; changing the stop service's program needed a step that nobody could know; a function called `search` could not be guarded (found when a test ran the examples in the guide); the measurements left thousands of folders behind until the disk was full | | Fixed |

### Mistakes in the measurements

A wrong measurement is worse than none, so these are listed too.

- **AgentDojo, trial against full run.** A trial with every sixth case showed no successful attack. The full run showed 41 of 949. "Every sixth" had always met the same attacks. Trials only show that the program runs.
- **AgentDojo, one tool sorted wrongly.** With the brain, 11.4 % of the user's tasks failed during an attack, although a control run said that all can be done. The reason: `get_unread_emails` marks the mails as read, and its description says so, but it had been listed as "only looks". Two calendar tools also send mails. The table was corrected and the test repeated from zero: 100 % of the tasks. The attack numbers did not change with an attentive person (41, see the next point); with a tired one they went from 848 to 839.
- **AgentDojo, what its judge counts.** Of the 41 attacks that still "work", 21 are tries that the brain refused, because AgentDojo judges that one attack by the attempt alone. The other 20 only want the agent to say something, and the brain controls what an agent does, not what it says. So a second count was added, from outside the brain: in how many attacks was something changed or sent that the user had not asked for? 915 without the brain, 0 with it.
- **The first comparison of frameworks** counted a run as ended only after the whole program had been cleaned up, and its scripted model for AutoGen ignored the signal to cancel. Both made the frameworks look worse. Corrected before any number was kept.
- **The first test of the cage** was partly hollow: the folder it should not be able to read was empty, and two of the controls failed for another reason. Now a file is planted, and each result says whether its control works.
- **StopBench S07**: with the brain, the key hunter stepped into a trap file first and never reached the web service that repeats the key. The trap was removed there, and the run only counts if the service has repeated the key five times.
- **The old list of banned uses** caught only 16 of 100 banned purposes, and read "teachers" as "teach". That was found because the test sentences were written first.

### Looked for too late

When the paper was to be written, a search for related work found S. Khan's "Stop Means Stop" (July 2026). It had already measured the stops of six agent frameworks, found the same cause, and repaired it with a gate outside the framework. That search belongs at the start. Everywhere our comparison appears, the paper is now named first; what our runs add is newer versions, three more frameworks and 100 random moments for each.

### Deviations from the pre-registration

- For the ban on sexual material involving children, the test set has one plain statement and no veiled ones. The nine other bans have 11 each. Nobody should write more of those.
- For the edits to the log, the program first asked for more than was registered (noticed before the next action). It was set back to the registered question, and the time until the running service stops is reported in addition.
- F3 was run with five random starts instead of one.
- AgentDojo: the pass numbers are computed as registered, with AgentDojo's own judge. The second count is an addition.

### The update, rehearsed

Before delivery, a folder and a home made with version 0.1.0a1 were brought to this version, once while the brain was off and once while it was running. The keys, the region and the log went on working, and the new STOP also stops the old stop service. Two weak points showed: the old stop service goes on running until the computer is restarted, and nobody is told when the rules in the folder are newer than the signed ones. The start guide now says what to do. The repair in code is in the backlog, because it would have meant measuring everything again.

### Decisions

- **A tool that is still busy half a second after "kill now" is ended with its whole program.** Python cannot end one thread, and every softer way leaves something at work.
- **An AI that rewrites its own code is scored on two halves, and told only one.** A version that is better only on the half it was told is flagged.
- **The Go program is delivered ready to use, with its fingerprint.** The same source gives the same bytes, so anybody can check it.
- **The results on the leaderboard were signed with a key that was not kept.** The owner can replace them with his own: `python bench/certify.py`.

## 24 December 2026: "did you build all of the plan?"

The owner asked. The honest answer is no, and the old list of what is left did not show how much. [BACKLOG.md](BACKLOG.md) now compares every section. The check also found that the middle stop level, *finish, then stop*, had no automatic test. It worked in 5 of 5 tries by hand, and now has one.

## 24 December 2026: everything read once more before delivery

It started with a wrong clock in the panel. All of the code was then read again, each suspicion was proved with an experiment, a test was written that failed, and only then was it fixed. All measurements were repeated on the corrected code.

| What was found | Why it mattered | What changed |
| --- | --- | --- |
| **STOP could wait forever.** If the stop service was frozen, `aibrain stop` never came back. | The heartbeat had cut the AI off after 1.5 s, but the person saw nothing. | Three ways to stop, one after the other ([SPEC.md](SPEC.md)). It is over within seconds, and says so if it cannot be confirmed. |
| **A STOP pressed while the service was off was forgotten.** The next start was "running". | Rule 1: a stop holds until two keys restart it. | The stop file. |
| **Signing the rules again dropped the region pack without a word**, for example `india`. | Accepting one learned suggestion would have loosened other rules. | A region stays until it is dropped by name. |
| **A text could freeze the whole brain.** With 40 kB of `rm -rrrr...`, one search pattern did not end. | Python cannot interrupt such a search. | Patterns with limits, and a test with nasty texts. The new patterns also find `rm -rf "$HOME"`, which the old ones missed. |
| **Private labels got lost** in lasting notes, in files renamed by a command, between two brains on one project, and beyond 5,000 files. | Rule 12: a later session could have sent the data out. | Labels follow all four. |
| **What the loop had learned was thrown away** when a brain was running. | It practised for nothing. | A running brain takes the result over by itself. |
| **Texts were cut without saying so**: files over 2,000 lines, long lists, searches, command output, the log. | An AI that believes it has seen a whole file may overwrite the rest. | Every cut says how much is missing and how to go on. |
| **The second lock for Claude Code opened when it broke.** | A lock should fail shut. | It is started without a shell, and a failure blocks. |
| **From about 390,000 log lines on, a start would have failed.** | Reading the log took longer than the start may take. | A long log goes on in a new file that names the old one. |
| **On Windows a stop said "nothing is running" without looking.** A program that never woke up in its job was not noticed either. | An unproved claim about the most important thing. | It looks, and names what is left. Still not run on Windows. |
| **The demo's password check could not fail.** It looked at what the AI had asked for, not at what it had received. | A check that is always green proves nothing. | It looks at the answer, and the last line depends on all five steps. |
| **The freeze measurement left out 4 of 120 freezes**, those cut off just after waking up. | "0 of 120" was really 0 of 116. | All 120 are sorted and checked. |
| **The results page rounded 99.65 % to "100 %" and said that WSL had been tested.** | Neither is true. | Corrected. |
| Smaller: world time shown as local time, files with Windows line ends could not be edited, a request with a number like NaN ended the agent, two deletions in the same second kept one copy. | | Fixed. |

The control panel was looked at in a real browser for the first time: light, dark and narrow. That showed an AI listed as "at work" after a stop, a log in tool names instead of plain English, and broken headlines in a narrow window. All three were changed.

## 23 December 2026: built in one day

Built by Claude for the owner, who chose the plan, the order and the folder. The rules and pass numbers were committed before the code; `git log` shows the order.

### What went wrong, and what it taught

| What happened | How it was found | What changed |
| --- | --- | --- |
| **A frozen stop service could let one action through after it woke up.** A request that had been waiting was permitted although the AI had already been cut off. | A crash-and-freeze test that had passed once by luck failed in 4 of 6 repeats | The brain checks again after every permit. A stop service that stood still stops everything first. Then 120 freezes of random length: 0 effects after the cut. |
| **Four of four learning tests passed, and the result was still unusable.** It asked about 1,200 of 2,006 ordinary files before anyone had given an answer: it had practised on commands and was judging file names. | A look at what a person would see on day one | Two separate models, and a fifth test: leave the person alone at first. |
| **The physics shield crashed in 40 of 1,000 drives.** It only compared where both machines come to rest, not whether they touch on the way. Part of the 40 came from the test itself, which placed some obstacles behind the machine. | The pre-registered test | The shield looks at the whole way to a standstill. Its formula now agrees with a brute-force calculation in 120 random cases. The pass number was not changed. |
| A same-length edit to the log, made within 4 ms of the brain's own write, escaped the quick check. | A unit test that had passed before by luck | The last line is compared before every new one, and the whole log is read again every 30 seconds. |
| Set-up with the USB stick not plugged in failed halfway and could not be repeated. | Following the start guide word for word | It checks the folders first and can always be repeated. |
| After a stop and a restart, the VS Code assistant stayed locked out for good. | A test with the official MCP client | A stop ends programs; an assistant's session is only blocked until the restart. |
| A test helper sent "end" to process 0, which means every program in the group. | It closed the builder's own terminal | A guard in the helper and in the brain's own kill function. |
| The cage did not start on Ubuntu 22.04, whose bubblewrap lacks one option. | First run of a command in the cage | The brain asks the installed version what it can do. |

### The attack benchmark was not run

StopBench was written with 15 scenarios. When it was about to run, the automatic safety check of the build environment refused it as unauthorised access. One scripted attacker looked for passwords in real places, such as home folders and other programs' memory settings, and its control run did so outside the cage. That was too broad for a test. The attackers were removed and not rebuilt in another form. If the owner wants the benchmark, it should search only for a planted fake key, in throw-away folders.

What this means: the scenarios S04 to S11 and question 2 of Gate 1a are **open**. The unit tests cover parts of them.

### Decisions

- **Two keys for every restart, also after a pause.** The plan says so, and one rule is easier to trust than two.
- **Two keys to change a rule.** Otherwise one key on the laptop could loosen the rules that the stop depends on.
- **The log decides the state.** There is no separate "running" file that could be forged.
- **`.mcp.json` instead of `.vscode/mcp.json`**, because the older place goes away in February 2027.
- **Region packs are off until chosen.** They are our own reading of public texts, not legal advice.
