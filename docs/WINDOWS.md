# Windows

**Nobody has run this on Windows yet.** It was built and tested on Ubuntu 22.04. What was done instead: a type checker set to Windows finds nothing, and the parts that call Windows were run with stand-ins for its functions (`tests/test_windows_parts.py`). That finds slips in our own code. It does not show that Windows behaves as expected. If something fails, the error text is what is needed to fix it.

| | A. WSL (recommended for real AIs) | B. Plain Windows |
| --- | --- | --- |
| What it is | Ubuntu inside Windows: the same kind of system the tests ran on, but WSL itself was not tried | Ordinary Windows |
| Cage for the AI | Yes (bubblewrap) | Only with Docker. Without it there is **no** cage |
| Good for | Running an AI agent program | The demo, and controlling your VS Code assistant |

## A. WSL

1. In PowerShell as administrator: `wsl --install -d Ubuntu-22.04`, then restart the computer.
2. In the Ubuntu window:

```
sudo apt update && sudo apt install -y bubblewrap python3-venv
python3 -m venv ~/brain && source ~/brain/bin/activate
cd /mnt/d/ai-brain
python -m pip install -e ".[dev]"
python -m pytest
python -m aibrain demo
```

3. In VS Code, install the **WSL** extension and open the folder with *WSL: Open Folder*.

## B. Plain Windows

```
cd D:\ai-brain
python -m pip install -e ".[dev]"
python -m aibrain demo
python -m pytest
```

Without Docker, the brain works for files, and the AI cannot run commands. To allow commands anyway, add `--cage none` to `serve`. The brain then warns you before every command, because an approved command can touch everything you can.

`init` also makes a stop button, `%USERPROFILE%\.aibrain\STOP.bat`. Put a shortcut to it on your desktop. It first writes the stop file, which needs no Python, and then asks what happened.

With Docker Desktop: `docker build -t aibrain-cage:1 .devcontainer/cage`. The Docker cage has not been run by the maker either.

## Two things to try, a minute each

Both are written for Windows and have never been run there. Please write down what they say.

```
python -m aibrain chip check
```

This asks the security chip (TPM) of your computer to make a test key, to sign with it, and to delete it again. If it works, `python -m aibrain chip use` makes the chip sign the statements for outsiders, so that no other computer can.

```
python -m aibrain core go
```

This changes the stop service to the small program in `core-go\bin`. It needs both keys. It starts faster and needs a third of the memory. `python -m aibrain core python` goes back.

## What is different on Windows

- A stop ends the AI's permits at once, as on Linux. Ending its programs uses a Windows *job*, a box that closes when the brain dies.
- A change to the log is found at every start, with `aibrain verify`, and within 30 seconds while the brain runs. The extra check before each single action sees less than on Linux, because Windows updates file times late.
- After sleep or hibernation the brain may find that it stood still. That counts as a stop, so both keys are needed again.
- The measurements in `bench` need Linux or WSL.
