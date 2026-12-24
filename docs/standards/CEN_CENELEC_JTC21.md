# Note for CEN-CENELEC JTC 21 (standards for the EU AI Act)

The public enquiry for the drafts on logging (prEN 18229-1) and human oversight (prEN 18229-3) is over, and comments go through the national standards bodies of European countries. So this is a short note for the [task group on inclusiveness](https://www.cencenelec.eu/areas-of-work/cen-cenelec-topics/artificial-intelligence/), or for somebody in a national body who wants to use it. **The drafts are not public, and I have not read them.** If they already say this, so much the better.

---

Dear task group,

two short points on prEN 18229-3 (human oversight) and prEN 18229-1 (logging), from tests with AI agents.

**1. A stop button has to be judged by effects.** Article 14(4)(e) of the AI Act asks for a stop button or a similar procedure that brings the system to a halt in a safe state. In five popular agent frameworks, stopped in the way that each one documents, three still produced an effect after the end of the run in 89 to 94 of 100 runs, and one had not ended two seconds later in 98 of 100. (First described by S. Khan, arXiv:2607.14166, 2026; my runs confirm it.) A provider who tests only that the button *reports* a halt will not notice. I suggest: the halt is confirmed only after no action is open and no program of the agent is alive; what cannot be confirmed is said; the test is made at random moments and often enough to give a limit (0 of 1,000 bounds the true rate below 0.3 % with 95 % confidence).

**2. A person who approves is not a safeguard by herself.** In a test with 949 attacks and an agent that obeys every injected text, questions to an attentive person stopped every unwanted change or sending. With a person who says yes to everything, 915 of 949 got something done, exactly as without any oversight. I suggest that a standard on human oversight asks for evidence on how people decide, limits the number of questions, and treats no answer as no.

For the log: an action should be written down before it takes effect, not after it. Otherwise a crash leaves an effect without a record.

The test programs are open source (Apache-2.0). I am a private person in India. The programs and this text were made with the help of an AI system (Claude).

With kind regards,
[your name]
