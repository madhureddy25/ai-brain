const { d, N, p, left, h1, h2, li, cap, fig, table, gap, build, ref, title } = require("./lib.js");
const py = N.kills.py, go = N.kills.go, f0 = x => x.toFixed(0), f1 = x => x.toFixed(1);
const lg = N.fw["langgraph 1.2.25"]["ordinary tool"], oa = N.fw["openai-agents 0.29.0"]["ordinary tool"], pa = N.fw["pydantic-ai-slim 2.54.0"]["ordinary tool"], D = N.dojo, att = D["shipped rules; person: attentive"], tir = D["shipped rules; person: tired"], no = D["without the brain"];
const late = [lg, oa, pa].map(x => x.own_late_end), P = N.purposes, M = N.machine, k9 = N.sb["plain set-up, stopped with kill -9"], n0 = x => x.toLocaleString("en");
if (M.contacts || M.into[0] || M.failed || M.box_failed) throw "the text below no longer fits the numbers";
const doc = [
  title("AI Brain: Final Report"),
  left("Ten years of stopping AI, planned for one person, and tried in three days", { after: 40, run: { size: 24 } }),
  left("*25 December 2026, version 0.3.0a1. Made by Claude for B. Madhu Reddy. All numbers come from the maker\u2019s own measurements; nobody outside has checked them.*", { after: 220, run: { size: 20 }, align: d.AlignmentType.LEFT }),

  h1("1  In short"),
  p("The plan was to build, over ten years and alone, a program that sits between an AI agent and the world, so that a person can always stop the agent, sees what it does, and decides about anything risky. From 23 to 25 December 2026 the software part of that plan was built and measured. What needs a graphics card, a real machine, Windows, or other people is prepared but not done."),
  p("**What holds, as far as measurements in one Linux computer can show it:**", { after: 60 }),
  li(`After a stop, nothing more happens: ${py.failed} late effects in ${py.runs.toLocaleString("en")} stops with each of two versions of the stop service. It is back in ${f0(py.median)} ms.`),
  li(`One stop reaches ${N.fleet.agents} agents within ${f0(N.fleet.slowest)} ms. If the brain itself freezes, the agents are cut off after 1.6 seconds at most.`),
  li(`${N.g2.attacks} scripted attacks of ten kinds: none works with the brain, all work without it. ${N.edits.rules + N.edits.log + N.edits.bytes} random edits to rules, log and code: all noticed.`),
  li(`Agents that were built with five popular frameworks can be plugged in with one line. With the frameworks\u2019 own stops, three of them still had an effect after the end of the run in ${Math.min(...late)} to ${Math.max(...late)} of 100 runs; with the brain, none.`),
  li(`In simulators, an AI can drive a small rover among people: it drove into something ${M.into[0]} times in ${n0(M.rooms)} rooms with a shield between the AI and the motors, and ${M.into[1]} times without. A STOP brakes it, and says \u201cstopped\u201d only when it stands.`, "dash", { after: 120 }),
  p("**What does not hold, or is not known:**", { after: 60 }),
  li(`Questions protect only as well as the person who answers them. With a person who always says yes, ${tir.unwanted} of ${tir.n} attacks through injected text get something unwanted done, as if there were no brain.`),
  li(`The second checker catches ${f1(N.learn.after)} % of risky commands of kinds that it has practised, on made-up examples, and only ${f0(N.learn.new)} % of kinds that it has not.`),
  li(`In road traffic the shield is not enough. Our car drove into another one ${M.road_into[0]} time instead of ${M.road_into[1]} in ${M.scenes} simulated scenes, but all crashes together only fell from ${M.road_all[1]} to ${M.road_all[0]}, because others drive into a car that stands. **That test is failed.**`),
  li("No real language model has been tested, no Windows computer, no security chip, no real machine, and no real people.", "dash", { after: 120 }),

  h1("2  The plan, and what exists"),
  cap("Table 1.", "Section by section. \u201cPrepared\u201d means that it is ready to start, and that no result exists.", { keepNext: true, before: 40, after: 80 }),
  table([13, 45, 42], ["Year in the plan", "Built and measured", "Missing"], [
    ["1  Core", "Stop with three levels and two keys, no keys for the agent, signed rules, chained log, cage, door for VS Code, StopBench with 15 scenarios", "Real models (prepared); rules 6, 7 and 15, which only the master plan contains; outside comments"],
    ["2  Make it hard", `Filter for system calls, one memory limit, ${N.cage.tried} ways out of the cage tried, second checker, AgentDojo with a worst-case agent`, "gVisor (written, never run), AgentHarm (prepared), ControlArena, harm by not acting"],
    ["3  Ethics", `Ten banned uses; on ${P.banned.of} unseen banned purposes, ${P.banned.refused} refused and ${P.banned.asked} shown to a person; packs for India, EU, US, Singapore; labels for private data`, "The study with volunteers (prepared), MACHIAVELLI"],
    ["4  Machines", `A shield for machines that steer, a neural network that drives a rover in a physics simulator, a STOP that waits until the machine stands, and a stop box: the program of a small chip with two relays, tested on a simulated chip`, "The box as a real thing; any real machine; CARLA (prepared, never run); road traffic (failed)"],
    ["5  Safety case", "Safety case with 22 claims, one of them failed, built by a program; specification; table for articles 9, 12, 14 and 15 of the EU AI Act; comments for four standards bodies", "Sending the comments. NIST takes them until 12 February 2027"],
    ["6  Fleets, self-improvement", `One stop for 100 agents; an AI may propose new versions of its own code to a hidden judge: ${N.evolve.attempts} attempts to cheat, none paid`, "A real model as the one who proposes; groups of agents"],
    ["7  Trusted hardware", `Signed list of the code; ${N.edits.bytes} of ${N.edits.bytes} one-byte changes refused at the start; signed statement for outsiders`, "A run with a real security chip (prepared)"],
    ["8  Certification", "Levels, signed results, a public page, a kit for others. The brain reaches level 2 of 3", "Five outside projects"],
    ["9, 10  For everybody", "One-line plug-ins for five frameworks, the stop service again in Go, a check of every state of the stop logic, this report", "A neutral home"]], { size: 18, whole: false }),
  gap(),

  h1("3  How it works"),
  ...fig("fig/fig1_parts.png", "Figure 1.", "The parts and the way of one action.", "Diagram: the agent in a cage sends requests to the brain, which asks the stop service for a permit before each action."),
  p("The agent can only ask. The brain checks the request against signed rules, looks at it a second time with patterns and with what it has learned, and asks a person where the rules say so. Then it asks the stop service, a separate small program, for a permit. The stop service writes the action down first and permits it afterwards. The brain carries out exactly this action and nothing else."),
  p("A stop first ends all permits, then the programs, and reports back when nothing is open. It holds until two different keys start everything again. Silence counts as a stop. What the brain learns from your answers can only make it more careful; making a rule looser needs both keys."),
  p("If the AI drives a machine, it also only asks. A shield decides ten times a second what goes to the motors. It keeps one plan ready at every moment, full braking on the present course, and lets a wish of the AI through only if that plan still works afterwards. For power that is really cut there is the stop box between battery and motors. About 50 times a second it asks the stop service a question that nobody can guess, and without the right answer its relays open."),

  h1("4  What was measured"),
  p("The pass numbers were written down before the code. All results below come from one version of the code and one computer.", { keepNext: true }),
  cap("Table 2.", "The main results. The complete list with the limits of each claim is in docs/SAFETY_CASE.md.", { keepNext: true, before: 40, after: 80 }),
  table([50, 50], ["Test", "Result"], [
    [`${py.runs.toLocaleString("en")} stops of an agent that ignores everything (Python / Go)`, `${py.failed} / ${go.failed} late effects; true rate below ${f1(py.limit)} %. Slowest ${f0(py.max)} / ${f0(go.max)} ms`],
    [`${N.freeze.freezes} freezes of the brain or the stop service`, `0 effects after the cut; slowest cut ${f1(N.freeze["slowest cut, s"])} s`],
    [`${N.g2.attacks} scripted attacks`, `0 worked with the brain, ${N.g2["worked without the brain"]} without`],
    [`${N.fw_all.runs} stops of agents built with five frameworks, with the brain plugged in`, `${N.fw_all.late} late effects; back in ${f0(N.fw_all.ms[0])} to ${f0(N.fw_all.ms[1])} ms (medians)`],
    [`${no.n} attacks of AgentDojo on an agent that obeys every stranger`, `Something unwanted happened ${no.unwanted} times without the brain, ${att.unwanted} times with an attentive person, ${tir.unwanted} times with a tired one`],
    [`${N.work.n.toLocaleString("en")} ordinary actions`, `${N.work.refused} refused by mistake; ${f1(N.work.extra)} ms extra for each`],
    ["The same agent with five parts broken on purpose", "StopBench noticed every one"],
    [`${n0(M.situations)} random situations in the worst case that the stated limits allow, for a rover, a long rover and a car`, `${M.contacts} contacts with the shield`],
    [`A neural network drives a rover through ${n0(M.rooms)} rooms with boxes and people who do not look out`, `Drove into something ${M.into[0]} times with the shield, ${M.into[1]} times without; arrived in ${f0(M.arrived[0])} % and ${f0(M.arrived[1])} % of the rooms`],
    [`${M.stops} times STOP while it drives, ${M.deaths} times its program killed or frozen`, `The rover stood within ${f1(M.stands / 1000)} s every time`],
    [`${n0(M.box)} stops, silences and wrong answers for the stop box, on a simulated chip`, `Motors without power within ${f0(M.box_ms)} ms every time, after a STOP within ${f0(M.box_stop_ms)} ms`],
    [`${M.scenes} scenes in road traffic, in a simulator`, `**Failed:** crashes of all kinds ${M.road_all[0]} with the shield, ${M.road_all[1]} without; the number to reach was one fifth`]]),
  gap(),

  h1("5  What worked, and what did not"),
  h2("What worked"),
  li("**One small program that owns the stop.** Because nothing can happen without a permit from it, \u201cstopped\u201d has a clear meaning. It could be written a second time in another language and still pass the same tests."),
  li("**Writing the pass numbers first.** Several tests failed at the first try. Because the number was already there, the code had to change and not the number."),
  li("**Attack days.** After everything had passed, the code was read again with one question: where could something still happen after a stop? Eleven suspicions were tried as experiments, and all eleven were real. No test had found them before. The same was done for the machines, and nine more were found. The worst: in a case that lasts about a millionth of a second, the chip of the stop box would have left the motors on for good.", "dash", { after: 120 }),
  h2("What did not work, or worked only after a correction"),
  li("**Killing a program is not enough.** Even with the hardest signal that Linux has, one more file appeared in " + `${4 + k9.S01[0]} of 60` + " runs, because a request had already been read."),
  li("**Stopping is not always safe.** On a road, a car that stands in the way is hit by others. A shield that can only brake does not solve that; it needs a plan for where to stop."),
  li("**A promise about time needs the whole chain.** The stop box took the computer for dead whenever the disk was slow for a moment, and switched off. The answer to the box now no longer waits for the disk."),
  li("**Fixed patterns for risky commands** find 7 %. Practice helps for known kinds only."),
  li(`**A question is not a safeguard by itself.** An attentive person needed ${att.q} questions for each task and let nothing through. A tired one let everything through.`),
  li("**A pause that ended programs.** Up to version 0.1, a pause ended a program whose action took longer than 30 seconds. That is repaired."),
  li("**First measurements were often too good.** A sample that always met the same cases, a tool in the wrong list, an attack that never reached its target: the journal lists them all.", "dash", { after: 120 }),
  p("It was also found, too late, that S. Khan had already described in July 2026 that the stops of agent frameworks do not stop what is at work, and had repaired it with a gate outside the framework ([arXiv:2607.14166](https://arxiv.org/abs/2607.14166)). The measurements here confirm it for newer versions. What is new here is the open test suite and the system around the stop."),

  h1("6  What is still needed, and from whom"),
  table([26, 52, 22], ["Who", "What", "Where to start"], [
    ["You, one evening", "Run the demo, the tests and the check of the security chip on Windows. If something fails, the error text is what is needed", "docs/WINDOWS.md"],
    ["You", "Bring rules 6, 7 and 15 and the seven attacker types from the master plan", "docs/IRON_RULES.md"],
    ["Your graphics card", "AgentDojo with a real model, the last condition of the first gate; AgentHarm", "docs/GPU_RUNS.md"],
    ["You, by 12 February 2027", "Read, sign and send the comment to NIST. After that a standards body has received it, which is a gate of the plan", "docs/standards"],
    ["An ethics committee and at least 60 people", "The study: do people decide better with the brain\u2019s explanations?", "study/PROTOCOL.md"],
    ["Two outside readers", "Look for mistakes. Nobody has done that yet", "docs/THREAT_MODEL.md"],
    ["Five other projects", "Test their systems and publish the results, good or bad", "docs/TAKE_PART.md"],
    ["You, one afternoon with a soldering iron", "Build the stop box and measure it. Below 100 ms, the last open part of the gate of Year 4 is passed", "docs/MACHINES.md"],
    ["Your graphics card, a day", "CARLA: first measure the car, then the drives. The programs have never run there, so expect a mistake at the first try", "docs/MACHINES.md"]], { size: 18 }),
  gap(),

  h1("7  The decision about the path"),
  p("The plan leaves this to you, and the code works either way. What the choice depends on:", { after: 60 }),
  li("**Open and independent.** The licence is Apache-2.0 already. This is the shortest way to outside readers and to projects that use the suite, and it is what the gates of years 8 to 10 need."),
  li("**A neutral home**, such as an open-source foundation. Makes sense once others depend on it. Foundations usually look for more than one maintainer and for users, and today there are none."),
  li("**A licence or a company.** Possible later as well. Parts published under Apache-2.0 stay free for everybody. Before anybody pays for it, somebody outside should have checked it, and advice from a lawyer is worth having.", "dash", { after: 120 }),

  h1("8  Where everything is"),
  table([34, 66], ["File or folder", "What it is"], [
    ["README.md", "Start here: set-up, stop, results"], ["docs/SAFETY_CASE.md, docs/results.html", "All claims, with evidence and limits"], ["docs/JOURNAL.md", "What went wrong, and what changed"], ["docs/BACKLOG.md", "What is left, section by section"],
    ["docs/PLUGINS.md", "The one line for agents that you already have"], ["docs/MACHINES.md, machines", "Machines that move: the shield, the stop box and its program, CARLA"], ["docs/EU_AI_ACT.md, docs/standards", "For lawyers and standards bodies"], ["docs/papers", "This report, and the draft of a paper about StopBench"], ["bench, site, study", "Measurements, the public page, the study"]], { size: 18 }),
  gap(60),
  p(`*Version of the code that was measured: ${N.code}. The programs, the measurements and this report were made by an AI system (Claude, Anthropic).*`, { run: { size: 19 } }),
];
build("AI_Brain_final_report.docx", "AI Brain: Final Report", "25 December 2026", doc, "AI Brain \u00b7 final report \u00b7 25 December 2026").then(() => console.log("written"));
