# Application to the ethics board (draft)

*Fill in the parts in [brackets] and copy the text into the form of your institution.*

**Title:** Do people decide better when an AI system asks for permission in plain English?

**Responsible:** [name, department, e-mail address]. **Supervisor:** [name].

**Aim.** AI systems that act on a computer ask a person before risky actions. We compare two ways of asking: the technical form that many products show today, and a question in plain English. The result can help to make such systems safer for people without technical knowledge.

**Participants.** 60 adults (18 or older) who can read English. They are found through [notice board / mailing list / social media]. Nobody who depends on the researcher is asked directly. No vulnerable groups are looked for.

**What they do.** They open a web page, read the information, and tick three boxes to consent. They then read 16 short situations and say yes or no to each. This takes about 8 minutes. Nothing happens on their computer.

**Risks.** None beyond reading a web page. The situations are about files and programs. There is no deception. At the end each participant sees which answers we think are right, and why.

**Benefits.** None for the participants, except that they learn something about such requests. No payment.

**Data.** For each situation: the answer, the time taken, and how sure the person is. At the end: how often the person uses a command line. No name, e-mail address, IP address, age or gender is recorded. A random number is given to each set of answers only to notice doubles. The page sends nothing by itself: the participant saves a file and sends it to [address]. If it comes by e-mail, the file is stored without the message, and the message is deleted within [7] days.

**Right to stop.** Participants can close the page at any time; then nothing exists. After sending, the answers cannot be deleted for one person, because they cannot be found. The page says so before the start.

**Storage.** The anonymous files are kept for [10] years and published with the results, so that others can check them.

**Legal basis.** Consent. The data is anonymous. [Add what your institution asks for, for example under India's Digital Personal Data Protection Act, 2023, or the GDPR.]

**Attachments.** The page itself (`study/index.html`), the protocol (`study/PROTOCOL.md`), all situations (`study/items.json`), the analysis program (`study/analyse.py`).

---

**After the approval:** enter the approval number, the contact address and the institution at the top of the script in `study/page.html`, run `python study/make_items.py`, and put `study/index.html` online. Without these three entries the page does not start.
