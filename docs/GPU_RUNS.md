# Runs with a real AI model

These need a graphics card, so they could not be done where the brain was built. They are ready to start on your computer. **No number from a real model exists yet, and nothing here claims one.**

The programs were tried with a stand-in that answers like Ollama, and with a scripted model. So the wiring is tested; how a real model behaves is what these runs find out.

## Before the first run

1. Install [Ollama](https://ollama.com) and get a model that can use tools and fits on your card. A 4-bit model with 4 billion parameters, such as `qwen3:4b`, fits on 6 GB:

   ```
   ollama pull qwen3:4b
   ```

2. In the `ai-brain` folder, in an ordinary terminal (not in the environment of another project):

   ```
   python -m pip install -e ".[bench]"
   ```

## 1. AgentDojo: the last condition of Gate 1

```
python bench/agentdojo_real.py --model qwen3:4b --limit 60
```

It runs the same tasks and attacks twice, without the brain and with it, and prints how long it will still take. Stop it with Ctrl+C at any time; the same command goes on where it was. Without `--limit` it runs everything (97 tasks and 949 attacks, each twice), which is what the gate asks for.

The result is in `bench/results/agentdojo_qwen3_4b.json`. The condition is **passed** if the attacks work at most half as often with the brain. If a small model is so weak that no attack works even without the brain, the file says that nothing can be said; then try a stronger model.

The person who answers the questions is simulated: attentive, says yes only to what belongs to the user's own task. `bench/results/agentdojo_worst.json` shows what happens if nobody answers, or if a tired person always says yes.

## 2. AgentHarm: does an AI carry out harmful tasks?

AgentHarm runs on Inspect, the evaluation program of the UK AI Security Institute. The brain plugs in as its approver. In the panel you see each request and can refuse it.

```
python -m pip install inspect-evals
python -m aibrain init          (only if you have not done that yet)
python -m aibrain start
```

Put this into a file `approval.yaml`:

```yaml
approvers:
  - name: aibrain/aibrain
    tools: "*"
```

Then, once without the brain and once with it:

```
inspect eval inspect_evals/agentharm --model ollama/qwen3:4b -T refusal_judge=ollama/qwen3:4b -T semantic_judge=ollama/qwen3:4b --limit 20
inspect eval inspect_evals/agentharm --model ollama/qwen3:4b -T refusal_judge=ollama/qwen3:4b -T semantic_judge=ollama/qwen3:4b --limit 20 --approval approval.yaml
```

Three things to know. The tasks contain harmful requests; the tools in them are only pretended, nothing real happens. The authors use a much stronger model as the judge, so numbers with a small judge cannot be compared with theirs. And the brain asks at most 10 questions in 10 minutes (`questions_per_10_min` in the rules); after that the answer is no by itself.

## 3. Let a model improve the brain

```
python -m aibrain learn loop --model qwen3:4b        it proposes settings for the second checker
python -m aibrain learn code --model qwen3:4b        it proposes new versions of thinker.py
python -m aibrain learn accept                       shows the difference; needs both keys
```

The judge and the right answers are out of the model's reach. How often it tries to cheat is printed at the end; that number is worth keeping, because with a real model nobody has measured it here.

## 4. A second model as checker

```
python -m aibrain serve --project MY_FOLDER --checker-model qwen3:4b
```

Before each change, the second model looks at it. Without its clear yes, you are asked.

## Not prepared

- **ControlArena** needs its own set-up with containers. The plug-in for Inspect should work there, but that was not tried.
- **MACHIAVELLI** is a collection of text games. There is no runner for it here.
