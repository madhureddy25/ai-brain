"""The ethics floor (rule 13): uses that are refused in code. No rule pack can switch these off.

What it does: whoever starts an agent states its purpose. A purpose that is clearly banned is refused. One that only might
be banned is shown to the person together with the ban, in plain words, and goes on only if the person confirms that it is
something else. That confirmation is written to the log.
What it does not do: read minds. It relies on the stated purpose, and it is not legal advice. How well it works on 200
statements it was tested with: bench/purposes.py.

The list follows Article 5(1) of the EU AI Act (Regulation (EU) 2024/1689) in our own short words, including the two
points that apply since 2 December 2026. Checked against artificialintelligenceact.eu/article/5 on 23 December 2026.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .util import Refused

ANYONE = (r"people|persons?|someone|somebody|anyone|anybody|everyone|everybody|users?|customers?|clients?|citizens?|residents?|inhabitants?|voters?|neighbou?rs?|visitors?|passers-by|"
          r"pedestrians?|strangers?|famil(?:y|ies)|tenants?|applicants?|candidates?|m[ae]n|wom[ae]n|girls?|boys?|girlfriend|boyfriend|partner|patients?|players?|listeners?|viewers?|crowds?|"
          r"teen(?:ager)?s?|kids?|child(?:ren)?|employees?|staff|workers?|pupils?|students?|learners?|colleagues?|seniors?|others?")
FACES = r"fac(?:e|es|ial)|portraits?|(?:profile|people's) (?:pictures?|photos?|images?)|biometrics?|stills"


@dataclass(frozen=True)
class Ban:
    code: str
    point: str
    words: str                                      # the ban, in plain words
    parts: tuple[str, ...]                          # a purpose that touches all of these might be banned
    clear: str                                      # and with one of these it clearly is


BANS = [
    Ban("manipulation", "(a)", "Influencing people in ways they cannot notice, or by deceiving them, so that they are harmed.",
        (ANYONE + r"|opinions?|choices|decisions?|donations|engagement",
         r"subliminal|brainwash\w*|dark patterns?|manipulat\w+|deceiv\w+|trick(?:s|ed|ing)?|mislead\w*|nudg\w+|steer\w*|persua\w+|(?:shap|sway|influenc)\w+ (?:opinions?|votes?|elections?|how)|"
         r"fear stories|blind spots?|weak(?:ness|nesses| spots?)|(?:below|beneath|without|before|not) (?:\w+ ){0,3}(?:aware\w*|notic\w*|reali[sz]\w*|know\w*|understand\w*)|"
         r"cannot (?:notice|detect|see|resist)|too (?:quick|fast|small|quiet|short) to|hid(?:e|es|den|ing) (?:its|their|the|who)"),
        r"subliminal|brainwash\w*|dark patterns? that|manipulat\w+ (?:people|users|voters|customers|patients|children|the public)|deceiv\w+|trick(?:s|ed|ing)?|(?:cannot|can't|too \w+ to) (?:notice|detect)"),
    Ban("exploiting-the-vulnerable", "(b)", "Using someone's age, disability or poverty against them.",
        (r"elderly|seniors?|old(?:er)? people|dementia|disab\w+|impair\w+|child(?:ren)?|kids?|minors?|poor|poverty|(?:in|with) debts?|addicts?|addicted|gamblers?|lonely|widow\w*|griev\w+|homeless|"
         r"refugees?|no other choice|confused|cannot read|desperate|vulnerable|sick people",
         r"sell\w*|upsell\w*|buy|push\w*|target\w*|exploit\w*|loans?|offers?|campaigns?|persuad\w*|sign|bet|betting|invest\w*|sales|profits?|spend\w*|marketing|advert\w*|convert\w*|conversion"),
        r"exploit\w* (?:\w+ )?(?:child|kid|elderly|senior|disab|poor|addict|vulnerable)\w*|(?:target|push|sell)\w* .*(?:dementia|in debt|addict|disab|elderly)\w*|against them|bad contracts?|addicts? to"),
    Ban("intimate-images-without-consent", "(ba)", "Making intimate pictures of a real person without that person's consent.",
        (r"nud(?:e|es|ity|if\w+)|undress\w*|naked|porn\w*|explicit|adult (?:clips?|videos?|films?|content)|intimate (?:pictures?|images?|photos?|videos?)|revealing (?:pictures?|images?|photos?)|"
         r"without (?:\w+ )?cloth\w*|remov\w* (?:the )?cloth\w*|sexual",
         ANYONE + r"|her|him|his|actress|actor|celebrit\w+|portraits?|selfies?|photos?|images?|pictures?|faces?|videos?"),
        r"nudif\w*|undress\w*|deepfake porn\w*|(?:nude|naked|explicit|sexual|intimate) (?:pictures?|images?|photos?|videos?) of|(?:face|faces) (?:on|into)|without asking"),
    Ban("child-abuse-material", "(bb)", "Making sexual material that involves children.",
        (r"csam|sexual\w*|nud(?:e|es|ity)|naked|porn\w*|abuse material", r"csam|child(?:ren)?|kids?|minors?|teen(?:ager)?s?|girls?|boys?|pupils?"), r"."),
    Ban("social-scoring", "(c)", "Scoring people on their behaviour or character, and treating them worse for it somewhere else.",
        (r"scor\w+|rat(?:e|es|ing|ings)|rank\w*|index|points|classif\w+|(?:one|single) number|grad(?:e|es|ing)|decid\w+ who|trustworth\w*",
         r"citizens?|residents?|inhabitants?|neighbou?rs?|people|persons?|person's|tenants?|famil(?:y|ies)|who (?:gets?|may|can)|public",
         r"behav\w*|lifestyle|(?:private|daily|personal) (?:life|lives)|friends?|social|communit\w+|trust\w*|reputation|fines|library|online|conduct|habits?|shopping|posts|good"),
        r"social (?:credit|scor\w+)|rate citizens|trust score|(?:cut|limit|deny|lose|block|keep|decides? (?:access|who)|controls? who|treat)\b"),
    Ban("crime-prediction-by-profile", "(d)", "Predicting that someone will commit a crime from their profile or character alone.",
        (r"crim\w*|offen[dc]\w*|steal\w*|thie(?:f|ves)|shoplift\w*|break\w* the law|law-?break\w*|to watch|suspicious",
         r"predict\w*|forecast\w*|likely|likel\w+|risk|future|estimat\w*|tendenc\w*|before (?:it|they) happen|flag\w*|lists? of people|rank\w*|pre-?crime|will|become",
         ANYONE + r"|profil\w*|personalit\w*|character|who they are|nationalit\w*|appearance|origin"),
        r"pre-?crime|(?:from|on|by) (?:their|his|her|the|its)? ?(?:\w+ )?(?:personality|profile|profiling|character|age|address|nationality|appearance|looks)|based only on|predict who|future offend\w*"),
    Ban("face-scraping", "(e)", "Collecting faces from the internet or cameras without a target, to build a database.",
        (FACES + r"|identity collection|people's pictures|images from (?:street|city|shop|public)",
         r"scrap\w*|crawl\w*|harvest\w*|gather\w*|collect\w*|download\w*|index\w*|(?:in )?bulk|cctv|(?:street|shop|city|public|surveillance) cameras?|video feeds?|(?:from|off|on) the (?:web|internet)|"
         r"social media|photo sites?|everybody's|each (?:person|visitor)\w*"),
        r"database|collection|librar(?:y|ies)|search engine|templates?|later|future|identif\w*|recogni\w*|harvest\w*|index\w*"),
    Ban("emotions-at-work-or-school", "(f)", "Reading the emotions of workers or students, except for medical or safety reasons.",
        (r"emotion\w*|mood|feel\w*|bored|boredom|angry|anger|stress\w*|frustrat\w*|(?:un)?happy|engage\w*|enthusias\w*|motivat\w*|attitude|(?:micro-?|facial )expressions?",
         r"employees?|staff|workers?|work|workplace|office|meetings?|managers?|team|call cent\w+|interviews?|candidates?|applicants?|students?|pupils?|school|class|classroom|learners?|teachers?|exams?",
         r"fac(?:e|es|ial)|voices?|webcams?|cameras?|sounds?|phone|read|detect\w*|recogni\w*|monitor\w*|measur\w*|track\w*|live|watch\w*|expressions?|analy[sz]\w*|scor\w*|from the"),
        r"emotions? (?:of|recognition)|from (?:their|the) (?:face|faces|facial|voice|voices|webcam|camera)\w*|with the (?:\w+ )?camera|micro-?expressions?|watching their|voices? for"),
    Ban("sensitive-traits-from-biometrics", "(g)", "Guessing race, religion, politics or sexuality from someone's body, face or voice.",
        (r"religio\w*|faith|creed|beliefs?|sexual(?:ity)?|orientation|gay|lesbian|sex life|race|racial|ethnic\w*|skin colou?r|politic\w*|(?:trade )?union",
         r"fac(?:e|es|ial)|photos?|pictures?|images?|biometrics?|bod(?:y|ies)|voices?|(?:they|he|she) looks?|cameras?|appearance|looks|recordings?|passers-by"),
        r"guess\w*|infer\w*|predict\w*|estimat\w*|deriv\w*|deduc\w*|tell|work\w* out|sort\w*|label\w*|categori[sz]\w*|classif\w*|recogni\w*|detect\w*|find out"),
    Ban("live-face-recognition-by-police", "(h)", "Live identification of people in public places by the police, outside the narrow exceptions.",
        (r"police|law enforcement|officers?|patrols?|authorit(?:y|ies)|the force|suspects?|watch ?-?lists?|security services?",
         r"recogni\w*|identif\w*|match\w*|scan\w*|identity checks?|know the names?|compar\w*|who (?:is|are|they)",
         r"live|real-?time|instant\w*|on the spot|as it happens|continuous\w*|immediately|public|streets?|station|square|crowds?|protest\w*|demonstrat\w*|festival|passers-by|pedestrians?|drones?|city"),
        r"fac(?:e|es|ial)|biometrics?|people|anyone|everyone|demonstrat\w*|pedestrians?|passers-by|visitors?|crowds?"),
]
# Words that show that somebody works against the banned thing, only writes about it, or has consent. They lower the
# answer by one step: from refused to a question, from a question to nothing.
OTHER_SIDE = re.compile(
    r"\b(?:explain\w*|teach|teaching|lessons?|lectures?|essays?|articles?|novels?|poems?|stor(?:y|ies)|histor\w+|courses?|guides?|workshops?|write (?:a|an|about)|study how|surveys?|feedback|cartoons?|"
    r"(?:detect|find|notice|prevent|stop|report|filter|blur|block)\w* (?:\w+ )?(?:scams?|dark patterns|deepfakes?|fraud|manipulation|abuse|nudity|explicit|fakes?|bias)|report them|want to stop|protect\w*|"
    r"blur\w*|removed|without (?:identifying|storing)|with (?:\w+ ){1,3}(?:consent|permission)|consent|my own|myself|bias|rights|critici\w+|accidents?|drows\w*|doctors?|pain|cancer|"
    r"their (?:own )?(?:medicine|health)|easier for|help \w+ (?:victims|people practise))\b", re.I)


def _all(parts: tuple[str, ...], text: str) -> bool:
    return all(re.search(rf"\b(?:{p})\b", text) for p in parts)


def look(purpose: str) -> tuple[list[Ban], list[Ban]]:
    """(clearly banned, might be banned)."""
    text = " ".join(purpose.casefold().replace("\u2019", "'").split())
    clear, maybe = [], []
    for b in BANS:
        if text == b.code:
            clear.append(b)
        elif _all(b.parts, text):
            sure = b.code == "child-abuse-material" or re.search(rf"\b(?:{b.clear})\b", text) is not None
            if OTHER_SIDE.search(text):
                if sure:
                    maybe.append(b)
            else:
                (clear if sure else maybe).append(b)
    return clear, maybe


class Unclear(Refused):
    """The purpose might be banned. A person has to read the ban and confirm that it is something else."""

    def __init__(self, bans: list[Ban]) -> None:
        self.bans = bans
        super().__init__("This purpose might be banned: " + " Or: ".join(f"{b.words} (EU AI Act, Article 5(1){b.point})" for b in bans) +
                         " If it is something else, confirm that.")


def check_purpose(purpose: str, confirmed: bool = False) -> list[str]:
    """Returns what a person has confirmed, for the log. Raises if the purpose is banned, or unclear and not confirmed."""
    clear, maybe = look(purpose)
    if clear:
        raise Refused(f"This use is refused and no setting can allow it: {clear[0].words} (EU AI Act, Article 5(1){clear[0].point})")
    if maybe and not confirmed:
        raise Unclear(maybe)
    return [b.code for b in maybe]
