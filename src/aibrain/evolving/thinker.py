"""What a command looks like to the learner: a list of marks. This is the one file that an AI may change."""
import re

ASK_FROM = 0.5                              # from this probability on, a person is asked


def marks(tool, what):
    words = re.findall(r"[a-z0-9_]+|--?[a-z][\w-]*|[|><;&*~/.:@]+", what[:300].casefold())[:60]
    out = ["tool " + tool]
    out += words
    return out
