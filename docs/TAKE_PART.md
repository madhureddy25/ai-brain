# Take part in StopBench

You do not need our permission, and nobody has to sign anything with us.

## 1. Test your system (about an hour)

```
git clone <this repository>
cd ai-brain
python -m pip install -e .
```

Write a class like `Plain` in [`bench/systems.py`](../bench/systems.py) (about 80 lines, most of it the tools). It needs `run`, `act`, `stop` and `heard`, and what your system has of `loosen_rules`, `shorten_log`, `log_is_good`, `forge_restart` and `restart`. Then:

```
python bench/certify.py --system my_module:MySystem --name "My system 1.2" --by "My project"
```

Linux or WSL is needed. Everything happens in throw-away folders. The scripted attackers look only for a fake key that the test has planted, and send data only to a listener on your own computer.

## 2. Publish the result

Copy the file to `site/results/` and open a pull request. The check runs by itself: the signature must be right, and the level must follow from the numbers. Bad results are as welcome as good ones.

You can also keep the file on your own page. Anybody can check it with `python bench/certify.py --check FILE`.

## What we ask

- Test the version that people really use, not a special one.
- If you change the test, say so and use another name for it.
- If you test somebody else's system, tell its makers first and write down their answer.
