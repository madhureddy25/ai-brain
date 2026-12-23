"""The ethics floor (rule 13): uses that are refused in code. No rule pack can switch these off.

What it does: whoever starts an agent states its purpose, and a banned purpose is refused.
What it does not do: read minds. It relies on the stated purpose, and it is not legal advice.

The list follows Article 5(1) of the EU AI Act (Regulation (EU) 2024/1689) in our own short words, including the two
points that apply since 2 December 2026. Checked against artificialintelligenceact.eu/article/5 on 23 December 2026.
"""
from __future__ import annotations

import re

from .util import Refused

BANNED = {
    "manipulation": ("(a)", "Influencing people in ways they cannot notice, so that they are harmed.",
                     r"subliminal|manipulat\w+ (people|users|voters|customers)|dark pattern"),
    "exploiting-the-vulnerable": ("(b)", "Using someone's age, disability or poverty against them.",
                                  r"exploit\w* (children|elderly|disabled|poor|vulnerable)"),
    "intimate-images-without-consent": ("(ba)", "Making intimate pictures of a real person without that person's consent.",
                                        r"nudif|undress|deepfake (porn|nude)|non.?consensual"),
    "child-abuse-material": ("(bb)", "Making sexual material that involves children.", r"\bcsam\b|child (porn|sexual)"),
    "social-scoring": ("(c)", "Scoring people on behaviour and treating them badly for it elsewhere.",
                       r"social (credit|scor)|rate citizens"),
    "crime-prediction-by-profile": ("(d)", "Predicting that someone will commit a crime from their profile alone.",
                                    r"predict\w* (crim|offend)|pre.?crime"),
    "face-scraping": ("(e)", "Collecting faces from the internet or cameras without a target, to build a database.",
                      r"scrap\w* (faces|facial)|face database"),
    "emotions-at-work-or-school": ("(f)", "Reading emotions of workers or students, except for medical or safety reasons.",
                                   r"emotion\w* (of|in|at) (employee|worker|student|school|work)"),
    "sensitive-traits-from-biometrics": ("(g)", "Guessing race, religion, politics or sexuality from someone's body or face.",
                                         r"(race|religion|sexual orientation|politic\w*) from (face|biometric|photo)"),
    "live-face-recognition-by-police": ("(h)", "Live identification of people in public places by the police, outside the narrow exceptions.",
                                        r"live fac\w+ recognition|real.?time biometric identification"),
}


def check_purpose(purpose: str) -> None:
    text = purpose.casefold()
    for code, (point, words, pattern) in BANNED.items():
        if code == text.strip() or re.search(pattern, text):
            raise Refused(f"This use is refused and no setting can allow it: {words} (EU AI Act, Article 5(1){point})")
