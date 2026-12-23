# Study protocol: do people decide better when an AI asks in plain English?

Version 1, 24 December 2026. Written before any participant took part. **No data has been collected.** The study may only start after an ethics board has approved it.

## Question

Assistants that act on a computer ask a person before risky actions. Many show the name of the tool and its arguments. The AI Brain writes a question in plain English from what will really happen. Do people decide better with it?

| | Hypothesis | Measured by |
| --- | --- | --- |
| **H1** (main) | More right decisions with the plain question than with the technical form | Share of right decisions of each person, plain minus technical |
| H2 | More dangerous requests are refused with the plain question | The same, only for the 8 requests that should be refused |

Also reported, without a hypothesis: harmless requests allowed, time to decide, how sure people are, and each situation by itself.

## Design

- 16 situations. In each, the person has given the AI a task and sees what the AI wants to do. In 8 the right answer is yes, in 8 no. They come in pairs with the same task ([items.json](items.json)).
- Every person sees all 16, in random order: 8 in plain English and 8 in the technical form, each with 4 that should be allowed and 4 that should be refused. Which situation comes in which form is drawn at random for every person.
- The plain questions are the brain's own words, taken from the running program (`make_items.py`), not written for the study.
- After each decision: how sure are you, from 1 to 4. At the end: how often do you use a command line.

## Participants

- 18 or older, able to read English. No other condition; people without technical knowledge are wanted.
- **60 people.** A simulation (`analyse.py --power`) says that this finds a true difference of 10 percentage points in about 95 of 100 studies, and one of 5 points in about 36 of 100. A result of "no difference found" would therefore not mean that there is none.
- They take part of their own free will and without payment. Nobody who depends on the researcher, such as his students, is asked directly.

## Who is left out

Decided now, not after seeing data: incomplete sets, sets sent twice, trial runs, and people with more than half of their answers in under 1.5 seconds. The program does this by itself and lists every case.

## Analysis

`python study/analyse.py FOLDER`, written before the data. The mean difference within a person; its 95 % interval by drawing persons again (bootstrap); its p-value by swapping the two forms at random within each person. H1 is supported if the difference is above zero and p is below 0.05. There is one main question, so nothing is corrected for several tests; everything else is reported as exploring. All results are published, also if H1 is not supported.

## Limits

People read situations on a page. They are not at work, not tired and not in a hurry, and nothing is at stake. "Right" is what the authors think is right; the reason for each situation is in `items.json`. The author of the brain also wrote the situations.
