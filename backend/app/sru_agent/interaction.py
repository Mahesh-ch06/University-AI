"""What kind of turn this is, and what may follow the answer (docs/116).

A person at an enquiry desk answers first. They ask your name once, after a little conversation, and never while you
are filling in a form, correcting them, upset, saying no or leaving. This module is that one rule. read() says what
kind of turn it is before the answer is written; settle() counts the turn once the answer is ready and says whether
the name question fits under it. Typed messages, buttons and forms go through the same two calls. Once the name has been
asked, the chat goes on when it is given (SRU, 23 Dec 2026): name_is_due() and brings_a_name().

It decides nothing about facts, fees or permissions.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from . import details_forms, fees, followups, home_states, intents, memory, names, phd, suggestion_policy, tools, wording

ASK = "ask"                  # a question, or a choice the student made: a real exchange
STEP = "step"                # the answer to a form or question that was waiting
SOCIAL = "social"            # hi, how are you, haha
CLOSING = "closing"          # thanks, that's all
DECLINE = "decline"          # not now, no call please
CORRECTION = "correction"    # I meant the canteen; sorry, 895
UPSET = "upset"              # I already told you
PURPOSE = "purpose"          # why do you need my number?
NAMING = "naming"            # my name is Asha; don't use my name
NUDGE = "nudge"              # "?", "..."

TRY_AGAIN = "Try again"      # the one button under "I'm busy": it asks the same question again
INVITE_AFTER = 2             # real exchanges before the name question (one more when the answer ends with an offer)
ASK_BY = 3                   # ... and never later than the reply to the third message, whatever was said (SRU, 2 Jan 2027)
QUIET_AFTER_NO = 3           # after a refusal the earlier moment is passed over; the third message still asks
NAME_DUE = "name_due"        # profile key: the name was asked for, so a new chat cannot be used to go around it
_REMEMBERED = 24             # how many past questions are kept (as digests) to recognise a repeat


@dataclass(frozen=True)
class Turn:
    kind: str = ASK
    step: str | None = None      # the form or question that was waiting when the turn began
    counts: bool = True          # a new question or choice, not a repeat or a value typed into a field


# A turn that was answered before it could be read (an identity question, abuse, an injection attempt).
UNREAD = Turn(SOCIAL, None, False)


# ---- reading the message ----------------------------------------------------------------------------------------
_THANKS = (r"(?:(?:many\s+)?thanks?(?:\s+(?:a\s+(?:lot|ton)|so\s+much|very\s+much))?|"
           r"thank\s*(?:you|u)(?:\s+(?:so|very)\s+much)?|thx|tq|ty|dhan[yi]a?va+d\w*|shukriy\w*|"
           r"ధన్యవాదాలు|ధన్యవాదములు|థాంక్స్|థ్యాంక్స్|థాంక్యూ|धन्यवाद|शुक्रिया|थैंक्स|थैंक्यू)")
_BYE = (r"(?:bye+(?:\s*bye+)?|good\s*bye|see\s+(?:you|u|ya)(?:\s+(?:later|soon))?|good\s+night|take\s+care|"
        r"talk\s+(?:to\s+you\s+)?later|phir\s+milenge|బై|बाय|फिर\s+मिलेंगे)")
_QUESTION_NOUN = r"(?:question|doubt|quer(?:y|ie)|sandeham|sawal|सवाल|సందేహం)s?"
_DONE = (rf"(?:that(?:['’]?s|\s+is|\s+was|\s+will\s+be)\s+(?:all|it|enough|everything|(?:all|what)\s+i\s+(?:needed|wanted))|"
         rf"that\s+(?:answers?|answered|solves?|solved|clears?|cleared|helps?|helped|will\s+do)"
         rf"(?:\s+(?:it|me|that|(?:all\s+)?my\s+{_QUESTION_NOUN}))?(?:\s+a\s+lot)?|"
         rf"(?:all\s+)?(?:my\s+)?{_QUESTION_NOUN}\s+(?:is|are|was|were|got|have\s+been)\s+(?:answered|cleared|clear|solved)|"
         rf"(?:my\s+)?{_QUESTION_NOUN}\s+(?:clear\s+ayindi|teerindi|clear\s+ho\s+gaya|తీరింది)|"
         rf"nothing\s+(?:else|more)|no\s+(?:more|other|further)\s+{_QUESTION_NOUN}|i(?:['’]?m|\s+am)\s+(?:done|all\s+set)|"
         rf"i\s+(?:got|have)\s+(?:my\s+answer|(?:all|what|everything)\s+i\s+(?:needed|wanted|need))|"
         r"ant(?:h)?e(?:y)?|inka\s+(?:y?emi|y?em|y?eemi)\s+(?:ledu|vaddu|akkarledu)|inkemi\s+(?:ledu|vaddu)|chalu|saripoyindi|"
         r"bas(?:\s+itna)?(?:\s+hi)?|aur\s+kuch\s+nahi?n?|itna\s+hi(?:\s+tha)?|"
         r"అంతే|ఇంకేమీ\s+(?:లేదు|వద్దు)|ఇంకేం\s+(?:లేదు|వద్దు)|చాలు|సరిపోయింది|"
         r"बस(?:\s+इतना)?(?:\s+ही)?|और\s+कुछ\s+नहीं|इतना\s+ही)")
# Words that say nothing by themselves around a goodbye
_AROUND = (r"(?:ok(?:ay)?|k|alright|all\s+right|great|good|perfect|nice|cool|super|got\s+it|understood|no|yes|yeah|fine|"
           r"for\s+(?:now|today)|now|today|then|it\s+was\s+helpful|very\s+helpful|really\s+helpful|helpful|really|"
           r"sru\s*buddy|buddy|bro|sir|ma['’]?am|madam|andi|garu|anna|akka|ji|have\s+a\s+(?:nice|good|great)\s+day|"
           r"అండి|సరే|ठीक\s+है|जी)")
_CLOSING = re.compile(rf"(?:(?:{_THANKS}|{_BYE}|{_DONE}|{_AROUND})[\s,.!;:~🙏😊👍🙂❤️-]*)+", re.I)
_LEAVES = re.compile(rf"(?<!\w)(?:{_BYE}|{_DONE})(?!\w)", re.I)
_THANKED = re.compile(rf"(?<!\w)(?:{_THANKS}|{_BYE})(?!\w)|\bfor\s+(?:now|today)\b", re.I)

_NOT_NOW = re.compile(
    r"\s*(?:(?:no|ok(?:ay)?)[\s,.]+)?(?:not\s+now|not\s+(?:right\s+now|today|interested)|skip(?:\s+(?:it|this|that|for\s+now))?|"
    r"(?:may\s*be\s+)?later|no\s+thanks?|no\s+thank\s*(?:you|u)|leave\s+it|(?:ippudu|ipudu)\s+vaddu|vaddu(?:\s+andi)?|"
    r"abhi\s+nahi?n?|nahi?n?\s+chahiye|ఇప్పుడు\s+వద్దు|వద్దు|अभी\s+नहीं|नहीं\s+चाहिए)[\s,.!]*(?:thanks?|please|andi)?[\s.!]*", re.I)

_CORRECTS = re.compile(
    r"^\s*(?:(?:oh|oops|no+|sorry|wait|arey?|hey)[\s,.!-]+)*"
    r"(?:i\s+(?:actually\s+)?(?:mean|meant)\b|actually\b|correction\b|my\s+(?:mistake|bad)\b|sorry[\s,.!-]+\S|"
    r"not\s+(?:the\s+)?\w+\s*(?:,|\bbut\b)\s*(?:the\s+)?\w+|no[,.]\s*(?:not\s+)?(?:the\s+)?[a-z]+|wrong\b|"
    r"that(?:['’]?s|\s+is)\s+(?:wrong|not\s+(?:right|correct|what))\b)", re.I)

_TOLD_AGAIN = re.compile(
    r"\bi(?:['’]?ve|\s+have)?\s+(?:already|just)\s+(?:told|gave|given|said|shared|mentioned|entered|typed|answered)\b|"
    r"\b(?:already|just)\s+(?:told|gave|given|said|shared|answered)\s+(?:you|u|it|that)\b|"
    r"\bi\s+told\s+(?:you|u)\b(?=.{0,40}\b(?:already|before|earlier)\b)|"
    r"\bwhy\s+(?:are|r|do|did|you|u)\b.{0,20}\bask\w*\b.{0,30}\b(?:again|repeatedly|same|twice|every\s*time)\b|"
    r"\b(?:stop|don['’]?t)\s+(?:ask\w*|repeat\w*)\b.{0,25}\b(?:again|same|repeat\w*)\b|"
    r"\b(?:you|u)\s+(?:already|just)\s+asked\b|\bhow\s+many\s+times\b(?=.{0,20}\b(?:i|you|u|tell|say|ask|repeat)\b)|"
    r"\bsame\s+question\s+again\b|"
    r"\b(?:already|mundu(?:e|ga|gane)?|inthaku\s*mundu|indaka)\s+cheppa\w*|\bcheppa(?:nu|m|nuga)\s+(?:kada|ga)\b|"
    r"\bmalli\s+(?:enduku\s+)?adug\w*|\benni\s+sar(?:lu|lo)\b|"
    r"\bpehle\s+(?:hi|bhi|se)\s+bata\w*|\bbata\s*(?:diya|chuk[ai])\b|\b(?:dobara|phir\s+se|baar\s+baar)\s+(?:ky[ou]n?\s+)?poo?[ck]h\w*|"
    r"\bkitni\s+ba+r\b|"
    r"(?:ఇప్పటికే|ముందే|ఇందాకే)\s+చెప్ప\w*|చెప్పాను\s+(?:కదా|గా)|మళ్[ళల]ీ\s+(?:ఎందుకు\s+)?అడుగు\w*|ఎన్ని\s*సార్లు|"
    r"(?:पहले\s+(?:ही|भी)|अभी)\s+बता\w*|बता\s+(?:दिया|चुका|चुकी)|(?:दोबारा|फिर\s+से|बार\s+बार)\s+(?:क्यों\s+|क्यूँ\s+)?पूछ\S*|कितनी\s+बार", re.I)
_ANGRY = re.compile(
    r"\b(?:you(?:['’]?re|\s+are)?\s+not\s+(?:answering|listening|helping|understanding)|you\s+(?:didn['’]?t|did\s+not|don['’]?t)\s+"
    r"(?:answer|understand|listen|help)|that(?:['’]?s|\s+is)\s+not\s+what\s+i\s+asked|not\s+what\s+i\s+(?:asked|wanted)|"
    r"i\s+didn['’]?t\s+ask\s+(?:for\s+)?(?:that|this)|answer\s+my\s+question|this\s+is\s+(?:frustrating|annoying))\b", re.I)

_NUMBER = r"(?:(?:mobile|phone|contact|whats\s*app)\s*(?:number|no\b|details)?|\bnumber\b(?!\s+of)|మొబైల్|ఫోన్|నంబర్|నెంబర్|मोबाइल|फ़ोन|फोन|नंबर)"
_WHY_NUMBER = re.compile(
    rf"\b(?:why|what\s+for|purpose|reason|enduku|deniki|ky[ou]n?|kisliye)\b.{{0,40}}{_NUMBER}|"
    rf"{_NUMBER}.{{0,25}}\b(?:why|enduku|deniki|ky[ou]n?|kisliye|for\s+what)\b|"
    rf"\bwhat\s+(?:will|do|would)\s+(?:you|u|they|sru)\s+do\s+with\b.{{0,15}}{_NUMBER}|"
    rf"\b(?:is|do\s+i|should\s+i|must\s+i|is\s+it)\b.{{0,40}}{_NUMBER}.{{0,30}}\b(?:mandatory|compulsory|necessary|required|safe|private|must)\b|"
    rf"\b(?:is\s+it\s+)?(?:mandatory|compulsory|necessary|required|safe)\b.{{0,30}}{_NUMBER}|"
    rf"\b(?:do\s+i\s+(?:have|need)\s+to|must\s+i)\s+(?:give|share|enter|provide|add)\b.{{0,15}}{_NUMBER}|"
    rf"{_NUMBER}.{{0,20}}(?:ఎందుకు|क्यों|क्यूँ)|(?:ఎందుకు|क्यों|क्यूँ).{{0,20}}{_NUMBER}", re.I)
_WILL_CALL = re.compile(
    r"\bwill\s+(?:someone|somebody|anyone|anybody|you|u|they|sru|the\s+(?:university|team|college)|a\s+counsell?or)\s+"
    r"(?:keep\s+)?(?:call|phone|ring|contact|disturb|spam|message)\w*\s+me\b|"
    r"\bwill\s+i\s+(?:get|receive)\s+(?:any\s+|a\s+|spam\s+|too\s+many\s+)*calls?\b|\bcall\s+chest(?:ara|unnara)\b|\bcall\s+karenge\s+ky?a\b", re.I)

# The fee form asks for the name too, so "why my name?" and "why my details?" are the same question there.
_MINE = (r"(?:\b(?:my|these|our|apna|apni|meri|naa?|mera)\s+(?:full\s+|personal\s+|contact\s+)?(?:name|peru|naam|details|information|info)\b|"
         r"(?:నా|మీకు)\s+(?:పేరు|వివరాలు)|(?:मेरा|मेरी|अपना|अपनी)\s+(?:नाम|जानकारी))")
_WHY = r"(?:\b(?:why|what\s+for|purpose|reason|enduku|deniki|ky[ou]n?|kisliye)\b|ఎందుకు|क्यों|क्यूँ)"
_WHY_DETAILS = re.compile(
    rf"{_WHY}.{{0,40}}{_MINE}|{_MINE}.{{0,25}}(?:{_WHY}|\b(?:mandatory|compulsory|necessary|required)\b)|"
    rf"^\W*(?:but\s+)?(?:{_WHY}\W*(?:the\s+)?(?:name|peru|naam|పేరు|नाम)|(?:name|peru|naam|పేరు|नाम)\W*{_WHY})(?:\s+\S+){{0,2}}\W*$", re.I)

# Going around the name or the number: "I want to skip, give me the fee", "bypass this question and answer", "fee without
# number", "number ivvanu, fee cheppu". The words that do it are cut out; what is left says whether anything else was asked.
_A_DETAIL = (r"(?:(?:this|that|these|those|your|the|all|my|our|any|some|giving|entering|name|number|and|or|&|/|,)\s+)*"
             r"(?:questions?|forms?|steps?|cards?|box|process|verification|details?|info(?:rmation)?|names?|"
             r"(?:(?:mobile|phone|contact|whats\s?app)\s+)?(?:numbers?|no\b)|mobile|phone|otp)\b"
             r"(?:\s*(?:and|or|&|/|,)\s*(?:my\s+|the\s+)?(?:(?:mobile|phone|contact)\s+)?(?:names?|numbers?|details?|mobile|phone)\b)?")
_WISH = (r"(?:(?:\bi['’]?m\b|\bi\b|\bwe\b|\bcan\b|\bcould\b|\bmay\b|\blet\s+(?:me|us)\b|\b(?:is|are)\s+there\b|\bany\s+way\b|\bhow\b|"
         r"\bwant\b|\bwanna\b|\bwould\b|\blike\b|\bneed\b|\bprefer\b|\bhave\b|\bgoing\b|\bplan\b|\bto\b|\bjust\b|\bplease\b|\bplz\b|\bpls\b|"
         r"\byou\b)\s+)*")
_SPEAKS_ON = (r"(?=\W*(?:$|(?:and|then|but|so|just|now|please|pls|plz|directly|only)\b|(?:give|tell|show|say|send|share|answer|reply|"
              r"cheppu|cheppandi|chupinchu|batao|bata|dikhao|fees?)\b))")
_GOES_AROUND = re.compile("|".join((
    rf"{_WISH}\b(?:skip(?:ping|ped)?|by[\s-]?pass(?:ing)?|ignore|avoid|escape|cross)\b(?:\s+{_A_DETAIL}|\s+(?:this|it|that|these)\b|{_SPEAKS_ON})",
    rf"{_WISH}\b(?:leave|forget|remove|close|cancel|hide|stop)\b\s+(?:about\s+|asking\s+(?:me\s+)?(?:for\s+)?)?{_A_DETAIL}",
    rf"\bwithout\s+(?:(?:giving|sharing|entering|adding|providing|telling|filling|asking|saying|putting|submitting|taking|needing|me|for|you|up|in|out)\s+)*{_A_DETAIL}",
    rf"(?:\bi['’]?m\s+|\bi\s+|\bwe\s+)?\b(?:do\s*n['’]?o?t|dnt|wo\s*n['’]?t|will\s+not|ca\s*n['’]?t|can\s*not|would\s+not|not|never|refuse)\s+"
    rf"(?:(?:want|wanna|like|wish|going|ready|willing|interested|comfortable|able|to|in|with)\s+)*"
    rf"(?:giv|shar|enter|provid|fill|tell|add|type|say|submit|put|disclos)(?:e|ing)?\s+(?:(?:you|u|up|in|out)\s+)?{_A_DETAIL}",
    rf"\b(?:do\s*n['’]?o?t|dnt|stop|never|no\s+need\s+to|why\s+(?:are|r)\s+(?:you|u))\s+(?:ask(?:ing)?|take|collect)\b(?:\s+(?:me|for|about))*(?:\s+{_A_DETAIL})?",
    r"\bno\s+(?:need\s+(?:of|for)\s+)?(?:(?:my|the|your)\s+)?(?:(?:mobile|phone|contact)\s+)?(?:name|number|details|form)\b(?!\s+of)",
    # "I don't have a number", "my number is private", "I'll give it later", "first the fee, then I will give my number"
    rf"(?:\bi\s+|\bwe\s+)?\b(?:do\s*n['’]?o?t|dnt)\s+have\s+(?:a\s+|any\s+|my\s+)?{_A_DETAIL}",
    rf"(?:\b(?:my|the)\s+)?{_A_DETAIL}\s+(?:is|are)\s+(?:private|personal|secret|confidential)\b",
    rf"\b(?:(?:then|and|after\s+that)\s+)?(?:i|we)(?:\s+(?:will|can|shall)|['’]?ll)\s+(?:give|share|add|enter|tell|send|provide)(?:\s+(?:you|u|it|that))*"
    rf"(?:\s+{_A_DETAIL})?\s*(?:later|afterwards|after\b.{{0,40}}|next\s+time|tomorrow|once\b.{{0,40}})",
    rf"\b(?:then|after\s+that)\s+(?:i|we)(?:\s+(?:will|can|shall)|['’]?ll)\s+(?:give|share|add|enter|tell|send|provide)(?:\s+(?:you|u))?\s+{_A_DETAIL}",
    rf"(?:\b(?:my|the)\s+)?{_A_DETAIL}\s+(?:later|afterwards|tarvata|tarwata|baad\s+me(?:in)?)\b",
    r"\bonly\s+(?:my\s+)?name\b.{0,30}\bno?t?\b\s+(?:(?:my|the)\s+)?(?:(?:mobile|phone)\s+)?number\b",
    r"(?:\b(?:naa?ku|naa?|mee)\s+)?\b(?:name|peru|(?:mobile\s+|phone\s+)?number|details|vivaralu)(?:\s+(?:and\s+|mariyu\s+)?(?:name|peru|number))?\s+"
    r"(?:(?:ivv|cheppa?)[ae]?(?:dam|tam|li)\s+(?:is[h]?tam\s+le\w*|kudar\w*|avasaram\s+le\w*|va+ddu)|adag(?:akandi|akamdi|aku)|le+du)\b",
    r"(?:నాకు\s+)?(?:పేరు|(?:మొబైల్\s+|ఫోన్\s+)?(?:నంబర్|నెంబర్)|వివరాలు)\s+(?:ఇవ్వడం|చెప్పడం)\s+(?:ఇష్టం\s+లేదు|కుదరదు)",
    r"\b(?:skip|bypass|ignore)\s+(?:chey\w*|chesi\w*|chest\w*|kar\w*|kijiye|kardo)\b",
    r"(?:\b(?:naa?|mee|mera|apna)\s+)?\b(?:name|peru|naam|(?:mobile\s+|phone\s+)?number|phone|details|vivaralu)(?:\s+(?:and\s+|mariyu\s+|aur\s+)?(?:name|peru|naam|number))?\s+"
    r"(?:(?:lekunda|ivvakunda|cheppakunda|adagakunda|pettakunda)(?:ne)?|adagaku(?:ndi)?|adagoddu|adagavaddu|ivvanu|cheppanu|ivvalenu|vaddu|"
    r"(?:ke\s+|diye\s+|bataye\s+)bina(?:\s+hi)?|nahi+n?\s+(?:dung[ai]|dena(?:\s+hai)?|bataung[ai]|batana(?:\s+hai)?|de\s+sakt[ai])|mat\s+(?:pu+ch\w*|poochh?\w*|ma+ngo))\b",
    r"\bbina\s+(?:name|naam|number|phone|details)(?:\s+(?:aur\s+)?(?:number|naam))?(?:\s+(?:ke|diye|bataye))*\b",
    r"(?:(?:నా|మా)\s+)?(?:పేరు|(?:మొబైల్\s+|ఫోన్\s+)?(?:నంబర్|నెంబర్)|వివరాలు)\s*(?:,|మరియు)?\s*(?:నంబర్\s+|నెంబర్\s+)?(?:లేకుండా|ఇవ్వకుండా|చెప్పకుండా|అడగకుండా|ఇవ్వను|చెప్పను|అడగ\S*|వద్దు)|(?:స్కిప్|బైపాస్)(?:\s+చే\S*)?",
    r"बिना\s+(?:नाम|(?:मोबाइल\s+|फ़?ोन\s+)?नंबर|जानकारी)(?:\s+(?:के|दिए|बताए))*|(?:नाम|नंबर|जानकारी)\s+(?:(?:के|दिए|बताए)\s+बिना|नहीं\s+(?:दूं?ग[ाी]|दूँग[ाी]|देना|बताना)|मत\s+(?:पूछ|मांग)\S*)|(?:स्किप|बायपास)(?:\s+कर\S*)?",
)), re.I)
# Beside a refusal these words add nothing: "main number nahi dunga, BAS fees batao" ("bas" alone can mean the bus)
_ADDS_NOTHING = re.compile(r"\b(?:bas|main|mai|mein|nenu|bhai|bhaiya|yaar|anna|akka|am|na|interested|matrame|sirf|kevalam)\b|बस|सिर्फ|केवल|मैं|కేవలం|మాత్రమే|నేను", re.I)
# Around it: "give me the answer or the fee". Nothing of this is a new question.
_ONLY_ASKS = re.compile(
    r"(?:\b(?:i|we|want|wanna|need|would|like|to|know|see|get|have|can|could|will|you|u|please|pls|plz|just|directly|direct|simply|straight|only|first|now|"
    r"quickly|fast|approx\w*|rough(?:ly)?|around|at\s*least|range|short|briefly|give|tell|show|say|send|share|open|display|me|us|the|my|this|that|these|it|its|of|for|about|and|or|so|but|then|ok|okay|no|yes|hey|hi|bro|sir|madam|buddy|sru|"
    r"answers?|answering|reply|results?|question|fees?|price|cost|amount|details?|info|information|anyway|still|any|way|there|what|whats|what's|is|are|how|much|"
    r"cheppu|cheppandi|chupinchu|chupinchandi|ivvu|ivvandi|kavali|kaavali|naaku|naku|andi|batao|bataiye|bata|dikhao|do|dijiye|de|mujhe|chahiye|hai|ka|ki|ke|ni|entha|enta|kitn[aei]|"
    r"javab|jawab|samadhanam)\b|"
    r"ఫీజు\S*|చెప్పు|చెప్పండి|చూపించు|చూపించండి|నాకు|కావాలి|సమాధానం|ఇవ్వు|ఇవ్వండి|"
    r"फ़?ीस|शुल्क|बताओ|बताइए|बता|दो|दिखाओ|मुझे|चाहिए|जवाब|की|के|का|है|[\W_])+", re.I)


_DEMANDS = re.compile(r"\b(?:give|tell|show|say|send|share|open|display|answers?|fees?|price|cost|amount|cheppu|cheppandi|chupinchu|chupinchandi|"
                      r"ivvu|ivvandi|batao|bataiye|bata|dikhao|javab|jawab|samadhanam)\b|ఫీజు|చెప్పు|చెప్పండి|చూపించ|సమాధానం|फ़?ीस|शुल्क|बता|दिखाओ|जवाब", re.I)


def goes_around(message: str) -> tuple[bool, str]:
    """(whether the message tries to get past the name or the number, what it asks besides that).

    "I want to bypass this question, give me the answer or fee": (True, ""). "Skip this, tell me the hostel fee": (True,
    "tell me the hostel fee"). "Can I skip a semester?": (False, the message). "Just give me the fee": (False, "")."""
    text = _plain(message)
    if len(text) > 240:          # a story or a real question, not "skip this"
        return False, text
    rest = _GOES_AROUND.sub(" ", text)
    tries = rest != text
    if tries:
        rest = re.sub(r"^\W*(?:i|we)\s*,", " ", _ADDS_NOTHING.sub(" ", rest), flags=re.I)
    rest = re.sub(r"\s+", " ", rest).strip(" ,.;:!-")
    rest = re.sub(r"^(?:(?:and|or|but|so|then|just|please|pls|plz)\b[\s,]*)+|(?:[\s,]*\b(?:and|or|but|so|then))+$", "", rest, flags=re.I)
    return tries, "" if not rest or _ONLY_ASKS.fullmatch(rest) else rest


def leaves_form_unanswered(message: str) -> bool:
    """A reply to the open name or number form that gives neither and asks nothing new: "skip", "no", "I won't give my
    name", "bypass this and give me the fee", "just tell me the answer"."""
    text = _plain(message)
    if not_now(text) or details_forms.declines_number(text) or details_forms.declines_details(text) \
            or re.fullmatch(r"(?:no+|nope|never|cancel|close|stop|nahi+n?|ledu|లేదు|नहीं)[\s.!]*", text, re.I):
        return True
    tries, rest = goes_around(text)
    return not rest and (tries or bool(_DEMANDS.search(text)))


_NODS = re.compile(
    r"(?:(?:o\s*k+(?:ay|ey|ie)?|k+|yes+|yeah|yep|yup|ya|sure|fine|alright|all\s+right|cool|hm+|please|plz|pls|done|continue|proceed|go\s+(?:on|ahead)|"
    r"(?:show|tell|give|send)(?:\s+(?:me|it))*|sare|sari|avunu|haa+|haan?|ji|theek\s+hai|thik\s+hai|accha|achha|cheppu|cheppandi|batao|"
    r"సరే|అవును|ఓకే|చెప్పు|చెప్పండి|हाँ|हां|जी|ठीक\s+है|अच्छा|ओके|बताओ|बताइए)[\s,.!]*){1,4}", re.I)


def only_nods(message: str) -> bool:
    """"ok", "yes please", "sure, tell me": to an open form that is no answer yet, and nothing new either."""
    return bool(_NODS.fullmatch(_plain(message).strip()))


_USE_NAME = r"(?:call(?:ing)?|us(?:e|ing)|say(?:ing)?|mention(?:ing)?|address(?:ing)?|repeat(?:ing)?|tak(?:e|ing))"
_NO_NAME = re.compile(
    rf"\b(?:stop|do\s*n['’]?t|do\s+not|no\s+need\s+to|avoid|never)\s+{_USE_NAME}\s+(?:me\s+)?(?:(?:by|with)\s+)?my\s+name\b|"
    r"\bnaa\s+peru\s+(?:vaad\w*|cheppa\w*|v?oddu|vaddu)\b|\bmera\s+naam\s+(?:mat|na)\s+\w+|"
    r"నా\s+పేరు\s+(?:వాడ\w*|వద్దు)|मेरा\s+नाम\s+(?:मत|न)\s+\S+", re.I)
_NO_CALL = re.compile(
    r"\b(?:no|not?\s+need(?:\s+(?:of|for))?|don['’]?t\s+(?:want|need)|do\s+not\s+(?:want|need))\s+(?:any\s+|a\s+|the\s+)?(?:phone\s+)?"
    r"(?:calls?|call\s*backs?)\b|\b(?:don['’]?t|do\s+not|never)\s+(?:call|phone|ring|contact)(?:\s+me)?\b|"
    r"\bcall\s+(?:vaddu|v?oddu|cheyy?a(?:ku|vaddu|kandi)|mat\s+kar\w*|nahi?n?\s+chahiye)\b|"
    r"కాల్\s+(?:వద్దు|చేయ(?:కండి|వద్దు))|कॉल\s+(?:मत\s+\S+|नहीं\s+चाहिए)", re.I)
_CALL_THEN = re.compile(r"\b(?:before|after|until|till|between|during|at\s+\d|today|tomorrow|now|right\s+now|in\s+the\s+(?:morning|evening|"
                        r"afternoon)|on\s+(?:sun|mon|tues|wednes|thurs|fri|satur)days?)\b", re.I)
_KNOWN_ONLY = re.compile(
    r"\b(?:tell|say|share|give|show)\b.{0,12}\bwhat(?:ever)?\s+(?:all\s+)?(?:you|u)\s+(?:do\s+|already\s+)?(?:know|have|got)\b|"
    r"\b(?:just|only)\b.{0,20}\bwhat(?:['’]?s|\s+is)\s+(?:already\s+)?(?:known|confirmed)\b|"
    r"\b(?:telisin(?:di|a\w*)|teliste)\s+chepp\w+|\bjo\s+(?:pata|maloom)\s+hai\b.{0,12}\bbata\w*|"
    r"తెలిసింది\s+చెప్ప\w*|जो\s+(?:पता|मालूम)\s+है.{0,12}बता\S*", re.I)
_AGREES = re.compile(
    r"(?:(?:yes|yeah|yep|yup|sure|of\s+course|please\s+do|go\s+ahead|haa?n?(?:\s+ji)?|ji\s+haa?n?|avunu|sare|theek\s+hai|"
    r"అవును|సరే|हाँ|हां|जी\s+हाँ|ठीक\s+है)[\s,.!]*)+(?:please|pls|andi|call\s+me|request\s+(?:a|the)\s+call|do\s+(?:it|that))?[\s.!]*", re.I)
_YES_NO = re.compile(r"(?:yes|yeah|yep|no|nope|ok(?:ay)?|sure|haa?n?|avunu|kaadu|ledu|అవును|కాదు|లేదు|हाँ|हां|नहीं)[\s.!]*", re.I)
_POLITE = re.compile(r"\b(?:no|ok(?:ay)?|please|pls|plz|thanks?|thank\s+you|sir|madam|andi|ji|just|me|now|naaku|naku|nannu|mujhe|mujhko)\b|"
                     r"నాకు|నన్ను|దయచేసి|मुझे|मुझको|कृपया|[\s,.!?।]+", re.I)

# What a student may say they already told us, and where it is kept.
_DETAILS = (
    ("score", re.compile(r"\b(?:marks?|score|percent\w*|result)\b|మార్కు|अंक|मार्क्स", re.I)),
    ("board", re.compile(r"\bboard\b|బోర్డు|बोर्ड", re.I)),
    ("stream", re.compile(r"\b(?:stream|group|mpc|bipc|mec|cec|subjects?)\b|గ్రూప్", re.I)),
    ("course", re.compile(r"\b(?:course|branch|program(?:me)?|department)\b|కోర్సు|कोर्स", re.I)),
    ("rank", re.compile(r"\b(?:rank|percentile|eapcet|eamcet|jee)\b", re.I)),
    ("phone", re.compile(_NUMBER, re.I)),
    ("name", re.compile(r"\bname\b|\bperu\b|\bnaam\b|పేరు|नाम", re.I)),
)


def _plain(message: str | None) -> str:
    return " ".join((message or "").replace("’", "'").split())


def closes(message: str) -> bool:
    """Only a thank-you or a goodbye: "thanks, that's all", "ok bye", "ధన్యవాదాలు"."""
    text = _plain(message)
    return bool(text and len(text) <= 120 and _CLOSING.fullmatch(text) and (_LEAVES.search(text) or _THANKED.search(text)))


def leaves(message: str) -> bool:
    """The conversation is over, not just "thanks"."""
    return closes(message) and bool(_LEAVES.search(_plain(message)))


def not_now(message: str) -> bool:
    """"Not now", "skip", "later", "vaddu": a refusal and nothing else."""
    return bool(_NOT_NOW.fullmatch(_plain(message)))


def refuses_a_call(message: str) -> bool:
    return bool(_NO_CALL.search(_plain(message)))


def stops_calls(message: str) -> bool:
    """"Please do not call me". Not "don't call me before 5 pm", which still wants the call."""
    return refuses_a_call(message) and not _CALL_THEN.search(_plain(message))


def only_what_is_known(message: str) -> bool:
    """"No, just tell me what you know": no call, and only what is confirmed about the same question."""
    return bool(_KNOWN_ONLY.search(_plain(message)))


def agrees(message: str) -> bool:
    """"Yes", "sure", "avunu": the offer above is welcome. It is never the confirmation itself."""
    return bool(_AGREES.fullmatch(_plain(message)))


def declines(message: str) -> bool:
    """A refusal and nothing else. "No call please, just tell me what you know" also asks for something."""
    text = _plain(message)
    return not_now(text) or details_forms.declines_number(text) or bool(
        _NO_CALL.search(text) and not _POLITE.sub("", _NO_CALL.sub("", text)))


def asks_why_number(message: str) -> bool:
    return bool(_WHY_NUMBER.search(_plain(message)) or _WILL_CALL.search(_plain(message)))


def asks_why_details(message: str) -> bool:
    """"Why do you need my name?" while the fee form is open."""
    text = _plain(message)
    return len(text.split()) <= 12 and bool(_WHY_DETAILS.search(text)) and not fees.find_program(text)


def told_already(message: str) -> bool:
    """"I already told you", "why are you asking again?"."""
    return bool(_TOLD_AGAIN.search(_plain(message)))


_REPEATED = re.compile(
    r"\b(?:you|u)(?:['’]?ve|\s+have)?\s+(?:already|just)\s+(?:said|told|gave|given|answered|mentioned|explained)\b|"
    r"\b(?:you|u)(?:['’]?re|\s+are)\s+repeating\b|\brepeating\s+(?:yourself|the\s+same)\b|"
    r"\b(?:idi|ade)\s+(?:already\s+|malli\s+)?cheppa(?:v|ru|vu)\b|\b(?:yeh?|wahi)\s+(?:pehle|already)\s+bata\w*\b", re.I)
_WHO_SEES = re.compile(
    r"\b(?:do|will|would|does|are|is)\b.{0,30}\b(?:shar(?:e|ed|ing)|sell(?:ing)?|sold|giv(?:e|en|ing)|pass(?:ed|ing)?|leak(?:ed)?)\b"
    rf".{{0,20}}{_NUMBER}|\bwho\s+(?:can\s+|will\s+|all\s+)*(?:see|sees|get|gets|use|uses|have|has)\b.{{0,15}}{_NUMBER}", re.I)


_REMOVE_DATA = re.compile(
    r"\b(?:delete|remove|erase|wipe)\s+(?:all\s+)?(?:of\s+)?my\s+(?:\w+\s+)?(?:data|details|info\w*|records?|chats?|history|account)\b|"
    r"\b(?:naa|na|mera|mere|meri|apna)\s+(?:data|details|info\w*|chats?)\s+(?:ni\s+|ko\s+)?(?:delete|remove|teesey\w*|hata\w*)\b", re.I)


def asks_to_remove_data(message: str) -> bool:
    """"Delete my data". A call or a visit that was asked for is cancelled by its own step."""
    return bool(_REMOVE_DATA.search(_plain(message))) and len(message.split()) <= 14


def says_repeated(message: str) -> bool:
    """"You already said that": the same words came twice. "I already told you" is told_already."""
    return bool(_REPEATED.search(_plain(message)))


def asks_who_sees_number(message: str) -> bool:
    return bool(_WHO_SEES.search(_plain(message)))


def only_okay(message: str) -> bool:
    """"ok", "fine", "hmm": heard, with nothing asked or agreed to."""
    return bool(re.fullmatch(r"(?:ok(?:ay)?|k|kk|fine|hmm+|alright|all\s+right|sare|accha|theek\s+hai|thik\s+hai)[\s.!]*", _plain(message), re.I))


def only_a_nudge(message: str) -> bool:
    """"?" or "...": the student is still there and has asked nothing new."""
    return bool(re.fullmatch(r"[\s.?!,…-]+", message or ""))


def is_upset(message: str) -> bool:
    return told_already(message) or bool(_ANGRY.search(_plain(message)))


def rejects_name_use(message: str) -> bool:
    return bool(_NO_NAME.search(_plain(message)))


def corrects(message: str) -> bool:
    text = _plain(message)
    return bool(_CORRECTS.search(text) or re.search(
        r"\b(?:change|update|correct|replace)\b.{0,30}\bto\b|\bit(?:'s|\s+is)\s+\S+,?\s+not\s+\S+|\binstead\s+of\b", text, re.I)
        and re.search(r"\d", text))


_LANGUAGE_WORDS = frozenset("""
please pls plz can could you u would i want need to the me my us with only just ok okay hey hi so now from on onwards itself
reply answer respond speak talk write chat explain tell say continue switch change language use in into it everything
lo lone cheppu cheppandi matladu matladandi ivvu ivvandi raayi mein me hi bolo bataiye batao likho baat karo andi ji
""".split())


def only_asks_language(message: str, language_names: tuple[str, ...]) -> bool:
    """"Reply in English please", "Telugu lo matladandi": the language and nothing else."""
    words = re.findall(r"[^\W\d_]+", _plain(message).casefold())
    named = {part for name in language_names for part in name.casefold().split()}
    return bool(0 < len(words) <= 10 and set(words) & named and all(w in _LANGUAGE_WORDS or w in named for w in words))


def names_a_detail(message: str) -> str | None:
    """Which detail the student says they already gave: score, board, stream, course, rank, phone or name."""
    return next((key for key, words in _DETAILS if words.search(_plain(message))), None)


def name_given(message: str, *, answers_step: bool = False) -> str | None:
    """The name in a reply to the name question, or None when the reply is about anything else. A course
    ("ECE"), a relative ("I am asking for my daughter") or a new question is never saved as a name."""
    text = _plain(message)
    if not text or answers_step or len(text.split()) > 6 or "?" in text or fees.find_program(text) or fees.unqualified_aiml(text) \
            or home_states.normalize(text):
        return None
    from . import applicants
    if (applicants.names_relative(text) or details_forms.needs_phone(text) or corrects(text) or closes(text) or declines(text)
            or intents.small_talk(text) or max(map(len, text.split())) > 18      # words run together, not a name
            or re.match(r"(?:what|where|when|which|how|why)|(?:who|is|are|can|do|does|tell|show|give|i\s+want)\b", text, re.I)
            or re.search(r"\b(?:placement|training|internship|curriculum|syllabus|rank|hostel|marks?|board|canteen|library|sports?|"
                         r"clubs?|labs?|bus|transport|campus|admission|course|branch|faculty|state|other|details|estimate|quote|continue|resume)s?\b",
                         text, re.I)):
        return None
    found = intents.extract_name(text, bare_ok=len(text.split()) <= 3)
    return names.usable(found) if found else None


_INTRODUCES = re.compile(r"(?:(?:hi|hello|hey|ok(?:ay)?|yes|sure|well)[\s,.!]+)*(?:(?:by\s+the\s+way|btw)[\s,]+)?"
                         r"(?:my\s+name(?:\s+is|['’]s)|(?:you\s+can\s+|please\s+|just\s+)*call\s+me|naa?\s+peru|mera\s+naam|"
                         r"నా\s+పేరు|मेरा\s+नाम)\s+(?P<name>[^\d,.!?;:]{2,40}?)(?:\s+hai|\s+है)?[\s.!]*", re.I)


def introduces(message: str) -> str | None:
    """"My name is Asha" or "call me Asha" and nothing else: the name. Anything more is a question to answer."""
    found = _INTRODUCES.fullmatch(_plain(message))
    if not found or len(found["name"].split()) > 3:
        return None
    return name_given(found["name"]) or intents.extract_name(message)      # "నా పేరు ఆశ": the whole sentence says it is a name


def name_is_due(state: dict, profile: dict) -> bool:
    """Buddy has asked for the name and doesn't have it yet."""
    return not profile.get("name") and bool(state.get("intro_pending") or profile.get(NAME_DUE))


def brings_a_name(message: str) -> bool:
    """A typed reply to the name question: "Asha", "my name is Asha"."""
    return bool(name_given(message) or introduces(message))


_OWN_NAME = re.compile(
    r"\b(?:my\s+(?:\w+\s+)?name|naa?\s+peru|mera\s+naam)\b|నా\s+పేరు|मेरा\s+नाम|"
    r"\b(?:why|enduku|kyu?n|kyon)\b.{0,30}\b(?:name|peru|naam)\b|\b(?:name|peru|naam)\b.{0,15}\b(?:why|enduku|kyu?n|kyon)\b|"
    r"పేరు\s+ఎందుకు|ఎందుకు.{0,20}పేరు|नाम\s+क्यों|क्यों.{0,20}नाम|"
    r"^\W*(?:no[\s,.]+)?(?:i\s+)?(?:do\s*n['’]?t|do\s+not|wo\s*n['’]?t|will\s+not|can\s*n?['’]?o?t)\s+(?:(?:want|like|wish)\s+to\s+)?"
    r"(?:tell|say|share|give|disclose)(?:\s+(?:you|it|that|this|u))*\W*$|\bnone\s+of\s+your\s+business\b|"
    r"^\W*(?:nenu\s+)?(?:cheppanu|cheppanu\s+andi|చెప్పను)\W*$|^\W*(?:main\s+)?nahi+n?\s+bata\w*\W*$", re.I)


def before_name(message: str, *, source: str | None, form: dict | None, contact_action: str | None) -> str:
    """What to say to a message that comes before the name: the phrase book's key. A question is kept and answered as
    soon as the name is there ("name_first"); "why my name?" gets its reason; "skip" and "hi" are asked again."""
    if source != "button" and not form and not contact_action:
        if _OWN_NAME.search(_plain(message)):
            return "name_why"
        tries, rest = goes_around(message)
        if tries and not rest:
            return "name_only"           # "bypass this question, give me the answer": the question before it stays the one
    kind = read(message, state={}, source=source, form=form, contact_action=contact_action).kind
    return "name_first" if kind in (ASK, CORRECTION, PURPOSE, UPSET) and not _YES_NO.fullmatch(_plain(message)) else "name_only"


def asks_again(message: str, waiting: dict | None) -> bool:
    """"Try again", or the same words once more, after "I'm busy": the question that is still waiting."""
    question = _plain((waiting or {}).get("question")).casefold()
    text = _plain(message).casefold()
    return bool(question and text) and (text == question or text.strip(" .!") == TRY_AGAIN.casefold())


# ---- what is open ------------------------------------------------------------------------------------------------
def step_waiting(state: dict) -> str | None:
    """The question or form that is waiting for this student's answer."""
    intake, evaluation, dialogue = (state.get(k) or {} for k in ("fee_intake", "fee_eval", "dialogue"))
    if state.get("gate_pending"):
        return "phone"
    if state.get("pending_action") or state.get("confirm_lead"):
        return "action"
    if intake.get("counsellor_mode") and intake.get("waiting_for") not in (None, "done"):
        return str(intake["waiting_for"])
    if evaluation.get("active") and evaluation.get("awaiting") and not evaluation.get("final_shown"):
        return str(evaluation["awaiting"])
    if state.get("direct_fee_program"):
        return "program"
    step = dialogue.get("step")
    return step if step in ("program", "branch", "explore_level") else None


def _digest(message: str) -> str:
    text = re.sub(r"[^\w%]+", " ", _plain(message).casefold(), flags=re.UNICODE).strip()
    return hashlib.sha256(text.encode()).hexdigest()[:16] if text else ""


def read(message: str, *, state: dict, source: str | None, form: dict | None = None, contact_action: str | None = None,
         answers_step: bool = False, corrected: bool = False, frustrated: bool = False) -> Turn:
    """What kind of turn this is. state is the conversation as it was before the message."""
    open_step = step_waiting(state)
    if contact_action:
        kind = {"phone_skipped": DECLINE, "name_skipped": DECLINE, "name_saved": NAMING}.get(contact_action, STEP)
        return Turn(kind, open_step, False)
    if form:
        return Turn(STEP, open_step, False)
    text = _plain(message)
    if only_a_nudge(message):
        return Turn(NUDGE, open_step, False)
    if not text or not re.search(r"\w", text):
        return Turn(SOCIAL, open_step, False)
    invited = bool(state.get("intro_pending") or state.get("offer") or state.get("update_offer") or open_step)
    if open_step == "phone" and details_forms.declines_details(text):
        return Turn(DECLINE, open_step, False)
    if declines(text) and (invited or not closes(text)):
        return Turn(DECLINE, open_step, False)
    if closes(text):
        return Turn(CLOSING, open_step, False)
    if source != "button":
        if asks_why_number(text) or asks_who_sees_number(text) or asks_to_remove_data(text) \
                or open_step == "phone" and asks_why_details(text):
            return Turn(PURPOSE, open_step, False)
        if rejects_name_use(text) or introduces(text) or \
                state.get("intro_pending") and name_given(text, answers_step=answers_step):
            return Turn(NAMING, open_step, False)
        if frustrated or is_upset(text) or says_repeated(text):
            return Turn(UPSET, open_step, False)
        if corrected or corrects(text):
            return Turn(CORRECTION, open_step, False)
    value = bool(re.search(r"\d", text)) and not fees.find_program(text)
    if answers_step and not value and not _YES_NO.fullmatch(text):
        return Turn(STEP, open_step, True)      # a course, a board, a subject group: a choice the student made
    if answers_step or tools.clean_phone(text) or tools.find_bad_phone(text, min_digits=7) and text.isdigit() \
            or re.fullmatch(r"[\d., ]+(?:%|(?:out of|/)\s*\d+| ?percent)?", text, re.I):
        return Turn(STEP, open_step, False)
    if source != "button" and intents.small_talk(text):
        return Turn(SOCIAL, open_step, False)
    if re.fullmatch(r"\W*(?:continue|resume)\b.{0,40}", text, re.I) or text.casefold() == TRY_AGAIN.casefold():
        return Turn(STEP, open_step, False)
    return Turn(ASK, open_step, True)


_PICK = re.compile(r"\b(?:choose|pick|select|tap)\b[^.?!\n]{0,40}\b(?:below|one|to see)\b", re.I)


_SUBJECTS = {"visit": "campus", "tour_choice": "campus", "virtual_tour": "campus", "fee_personal": "fee",
             "affordability": "fee", "concessions": "scholarship", "eligibility": "admission", "apply": "admission",
             "documents": "admission", "next_gen": "programs", "compare": "programs", "career_guidance": "programs",
             "interest_hint": "programs", "parent_concern": "admission"}


def subject(message: str, done: dict, state: dict) -> str | None:
    """What the student is talking about, for the name question and the line after it: a key of the phrase book's
    topics, or a course ("course:btech_cse")."""
    if area := phd.about(message) or (state.get("study_focus") if state.get("study_focus") in (phd.AREA, phd.POSTDOC) else None):
        return phd.AREA if area == phd.AREA else None
    topic = suggestion_policy._browse_topic(message, None) or followups.topic_of(
        message, done.get("tools_used"), state.get("active_topic"))
    topic = _SUBJECTS.get(topic, topic)
    if topic in ("programs", "default", "admission") and (course := fees.find_program(message)):
        return f"course:{course}"
    return topic if wording.about(topic) else None


def subject_name(key: str | None) -> str | None:
    if key and key.startswith("course:"):
        return fees.short_name(key[7:])
    return wording.about(key) if key else None


# ---- after the answer ---------------------------------------------------------------------------------------------
async def settle(done: dict, turn: Turn, message: str, session_id: str, conversation_id, *, held_back: bool = False,
                 busy: bool = False, resumed: str | None = None, meaning: str | None = None) -> dict | None:
    """Count this turn, now that its answer is ready, and return the name question when it fits here.

    A real exchange is a new question or choice, or the entry that completes a check. Greetings, repeats, values
    typed into a field, refusals, corrections and failed answers are not. A question that is held for a mobile
    number counts when its answer is shown. The name is asked once per chat.

    held_back: a better moment is near, so wait, but not past the third message. busy: another form or a confirmation is
    under this reply, so the question comes with the next one."""
    state = await memory.get_conversation_state(session_id, conversation_id)
    count, asked = int(state.get("meaningful_count") or 0), list(state.get("asked_before") or [])
    waiting = step_waiting(state)
    # The last entry of a check, or the mobile number that shows the answer that was held for it
    finished = turn.kind == STEP and turn.step and (not waiting or turn.step == "phone" != waiting)
    mark = _digest(resumed or message) if turn.counts else _digest(f"finished {resumed or message}")
    new = bool((turn.counts or finished) and waiting != "phone" and mark and mark not in asked and done.get("answer"))
    seen = int(state.get("messages_seen") or 0) + 1
    changes = {"messages_seen": seen}
    if new:
        count += 1
        changes.update(meaningful_count=count, asked_before=[*asked, mark][-_REMEMBERED:])
    # A refusal can come with a question ("No call, just tell me the timings"). It is still no moment for a name.
    refused = turn.kind == DECLINE or refuses_a_call(message) or only_what_is_known(message)
    if refused:
        changes["name_waits_until"] = count + QUIET_AFTER_NO
    invitation = None
    said = str(done.get("answer") or "")
    question = said.rstrip(" *_)").endswith("?")
    picking = bool(_PICK.search(said))          # "Choose a programme below": the next word is that choice, not a name
    early = (new and not held_back and count >= INVITE_AFTER and count >= int(state.get("name_waits_until") or 0)
             and not (question and count <= INVITE_AFTER + bool(done.get("_choices"))))
    due = seen >= ASK_BY and done.get("answer") and turn is not UNREAD and turn.kind not in (CLOSING, DECLINE, UPSET, NAMING)
    if ((early or due) and not (busy or refused or waiting or picking or state.get("name_asked"))
            and not any(str(c.get("type") or "").startswith(("contact_details_form", "counsellor_", "home_state"))
                        for c in done.get("cards") or [])
            and not (await memory.get_profile(session_id)).get("name")):
        # Asked in passing, about what the student is already talking about
        topic = subject(resumed or meaning or message, done, state)
        name, seed = subject_name(topic), str(conversation_id or session_id)
        prompt, _native = wording.line("invite_about", seed=seed, topic=name) if name else wording.line("invite", seed=seed)
        invitation = {**details_forms.contact_form_card(reason="introduction"), "prompt": prompt}
        # The answer's own buttons come back under "Nice to meet you", so the conversation goes on where it was
        chips = [c for c in done.get("suggestions") or [] if isinstance(c, str)][:4]
        changes.update(name_asked=True, intro_pending="general", intro_chips=chips, intro_about=topic)
        await memory.update_profile(session_id, **{NAME_DUE: True})
    if changes:
        await memory.update_conversation_state(session_id, conversation_id, **changes)
    return invitation
