"""Questions about the Ph.D. and post-doctoral fellowships at SR University (docs/125).

The facts were sent by SR University on 29 Dec 2026 and are in knowledge_base/verified_facts.json (fact.phd.*). This module
reads the question and answers it from them: which part of the Ph.D. is asked, full-time or part-time, which fellowship,
which subject. A question whose every word is understood gets the checked answer. A question with something more in it is
written by the model from the same facts (brief(), checked by faults()).

Two rules hold everywhere:
* a Ph.D. question is sent to the PhD office and a post-doctoral one to the PDF office, never to the admissions helpline
  (own_office() is the last check on every reply);
* the Ph.D. fee is a price like any other: it waits for a saved mobile number (fee_access.py). A fellowship is paid to the
  scholar and is public.

What the Ph.D. regulations say (coursework, thesis, plagiarism) stays with the handbook; note() adds the facts and the right
office to that answer.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace

from app.services.prompt_service import load_prompt

from . import fact_service
from .focused_answers import Reply
from .lingo import normalize as lingo_normalize

AREA, POSTDOC = "phd", "postdoc"
PROMPT = "phd_reply_v1"
_IDS = {"programme": "fact.phd.programme", "fellowships": "fact.phd.fellowships", "fees": "fact.phd.fees",
        "contacts": "fact.phd.contacts", "research": "fact.phd.research"}
_CSAI = "School of Computer Science & Artificial Intelligence"

# ------------------------------------------------------------------------------------------ reading the question
_POSTDOC = re.compile(
    r"\bpost[\s-]*doc(?:s|toral|torate|torial)?\b(?: fellow\w*)?|"
    r"(?<!syllabus )(?<!brochure )\bpdf (?:office|cell|fellow\w*|program\w*|positions?|vacanc\w*|admissions?|research\w*|scholars?|stipend)\b|"
    r"\b(?:apply|applying|eligib\w*|join|admission) (?:for|to|in) (?:a |an |the )?pdf\b(?! (?:file|format|copy|version))|"
    r"పోస్ట్ ?డాక్\w*|पोस्ट ?डॉक\w*", re.I)
_NAME = re.compile(
    r"\b(?:[a-z]{2,8})?ph\.?\s?d\.?['’]?s?(?=\b|program|parttime|fulltime|fee|scholar|admission|\W|$)|\bdoctora(?:te|l)\b|\bdoctor of philosophy\b|"
    r"పీ? ?హెచ్\W? ?డీ?|పి ?హెచ్\W? ?డి|డాక్టరేట్|पी\.? ?एच\.? ?डी\.?|पीएच\.?डी|डॉक्टरेट|பி\.? ?எச்\.? ?டி|ಪಿ\.? ?ಎಚ್\.? ?ಡಿ|പി\.? ?എച്ച്\.? ?ഡി|পি\.? ?এইচ\.? ?ডি", re.I)
_FELLOWSHIP_NAME = re.compile(r"\bchancell?or(?:['’]?s)? (?:ph\.?d\.? )?fell?ow\s?ship\w*|\bcphd\b|\bphd office\b", re.I)
_ANY_FELLOWSHIP = re.compile(r"\bfell?ow\s?ships?\b|ఫెలోషిప్\w*|फ[ेै]लोशिप", re.I)      # SR University has fellowships only for these two
_AMOUNT = r"(?:₹ ?|rs\.? ?)?(?:40,?000|40 ?k|1,?00,?000|(?:1|one) lakh)\b"
_STIPEND_OF = re.compile(rf"\b{_AMOUNT}[^?.]{{0,25}}\bstip+[ea]nds?\b|\bstip+[ea]nds?\b[^?.]{{0,25}}{_AMOUNT}", re.I)       # "Is the 40000 stipend taxable?"
_DEGREE = (r"(?:b\.?\s?tech|m\.?\s?tech|b\.e\.?|m\.e\.?|mba|mca|bba|bca|b\.?\s?sc|m\.?\s?sc|m\.?\s?phil|m\.?\s?com|b\.?\s?com|m\.a\.?|bachelor\w*|master\w*|"
           r"(?:post[\s-]?)?graduat\w+|p\.?g|u\.?g|degree)")
_BACKGROUND = re.compile(
    rf"\b(?:after|completed?|complet(?:ing)|finish\w*|done|did|have|having|has|with|hold\w*|pursuing|studying|passed|got|scored|my|in|of|from|for|a|an|direct\w*)\s+(?:my |a |an |the |his |her |only |just )*"
    rf"{_DEGREE}\b(?:\s+(?:degree|student|graduate|holder|cse|ece|eee|mechanical|civil|agriculture|physics|chemistry|maths?)s?)?|\b{_DEGREE}\s+(?:students?|graduates?|holders?|degree|tarvata|tarwata|taruvata|"
    rf"ke baad|completed|with|lo|mein|me|hai|kiya|ki hai|undi|chesanu|chesaanu|chesina|aipoyindi|ayindi)\b|\b(?:mera|meri|naa|naadi)\s+{_DEGREE}\b", re.I)
_COURSE = re.compile(r"\b(?:[bm]\.?\s?tech|bba|mba|mca|bca|[bm]\.?\s?sc|b\.?com|b\.?des|polytechnic|diploma|intermediate|inter|10\+2)\b", re.I)
# Not about joining the Ph.D.: the handbook (regulations, library) or another part of the chat knows these.
_ELSEWHERE = re.compile(
    r"librar|plagiar|turnitin|drill ?bit|shodh|\bthes[ie]s\b(?! (?:and viva\S* )?fees?)|dissertation|synopsis|journal|repositor|software|e-?resources?|\bieee\b|delnet|j-?gate|publication|"
    r"\b(?:research|conference|q1|scopus) papers?\b|\bcourse ?work\b|\bcredits?\b|comprehensive|\bviva\b(?!\S* fees?)|\bhostel|accommodation|\bmess\b|\bfood\b|canteen|\bplacements?\b(?! support)|"
    r"\bbus(?:es)?\b|transport|\bsports?\b|\bgym\b|\brank(?:ing|ed|s)?\b|\brefund|\bloans?\b|\bnaac\b|\bnirf\b|\bteaching (?:load|hours)\b|\bugc\b(?![\s/-]*(?:csir[\s/-]*)?net)|\bapprov(?:ed|al)\b|\brecogni[sz]ed\b|\baccredit|\bvalid\b|\bconver(?:t|sion)\b|\bextension\b|"
    r"\b(?:faculty|teachers?|professors?|staff|lecturers?|hod|dean|chancellor|registrar|director)\b[^?.]{0,30}\b(?:have|has|hold|holds|with|are|is|got)\b(?! (?:the |a )?(?:phd )?(?:fellowship|office))|"
    r"\bhow many\b[^?.]{0,20}\bfaculty\b|\bvice[\s-]chancellor\b|\bguide allot|హాస్టల్|हॉस्टल", re.I)

_FIELDS: tuple[tuple[str, str, str], ...] = (          # what is written, the subject's name, its school
    (r"\bartificial intelligence\b|\bai\b(?!/)|\bai ?(?:/|&|and) ?ml\b|\bmachine learning\b|\bdata science\b", "Artificial Intelligence", _CSAI),
    (r"\bcomputer science(?: (?:and|&) engineering)?\b|\bcse?\b|\bcomputers?\b|\bcomputing\b", "Computer Science and Engineering", _CSAI),
    (r"\bmath(?:s|ematics)?\b|గణితం|गणित", "Mathematics", _CSAI),
    (r"\bstat(?:s|istics)\b", "Statistics", _CSAI),
    (r"\bmechanical(?: engineering)?\b|\bmech\b", "Mechanical Engineering", "School of Engineering"),
    (r"\bcivil(?: engineering)?\b", "Civil Engineering", "School of Engineering"),
    (r"\bece\b|\belectronics(?: (?:and|&) communications?)?(?: engineering)?\b|\bvlsi\b", "Electronics and Communication Engineering", "School of Engineering"),
    (r"\beee\b|\belectrical(?: (?:and|&) electronics)?(?: engineering)?\b", "Electrical and Electronics Engineering", "School of Engineering"),
    (r"\bengineering\b", "", "School of Engineering"),
    (r"\bmanagement\b|\bbusiness(?: administration)?\b|\bcommerce\b|\bfinance\b|\bmarketing\b|\bhuman resources?\b", "Management", "School of Business"),
    (r"\bphysics\b", "Physics", "School of Sciences and Humanities"), (r"\bchemistry\b", "Chemistry", "School of Sciences and Humanities"),
    (r"\benglish\b", "English", "School of Sciences and Humanities"),
    (r"\bsciences?\b|\bhumanities\b", "", "School of Sciences and Humanities"),
    (r"\bagronomy\b", "Agronomy", "School of Agriculture"), (r"\bhorticulture\b", "Horticulture", "School of Agriculture"),
    (r"\bagricultur\w*\b|\bagri\b", "", "School of Agriculture"),
)

_FEE = (r"(?<!cof)fees?(?=\b|structure|details?)|\bfess\b|\bfeez\b|\btuition\b|\bcosts?\b|\bcharges?\b|\bpric(?:e|ing)\b|\bpayable\b|\b(?:out of|from) (?:my |our |own )*pocket\b|\binstal+ments?\b|\bkharch\w*|\bshulk\w*|"
        r"\bhow much (?:do|does|should|will|to|is) (?:i|we|it|the|pay|a)\b(?: (?:need to |have to )?pay)?|ఫీజు\w*|ఫీస్\w*|ఖర్చు\w*|फीस|फ़ीस|शुल्क|खर्च|கட்டண\w*|ಶುಲ್ಕ|ഫീസ്")
# In reading order: what an earlier line takes is not read again by a later one ("last date to apply" is about a date).
_KINDS: tuple[tuple[str, re.Pattern], ...] = tuple((name, re.compile(pattern, re.I)) for name, pattern in (
    ("exempt", r"\b(?:ugc|csir)[\s/-]*(?:ugc|csir)?[\s-]*net\b(?:[\s/-]*jrf)?|\bnet(?:[\s/-]+jrf)?\b|\bcsir\b|\bgate\b(?: (?:score|rank|qualified|exam))?|\bceed\b|\bjrf\b|\bslet\b|\bexempt\w*|\b(?:without|skip) (?:an? |the )?(?:entrance|exam|test)\w*(?: (?:test|exam))?"),
    ("experience", r"\b(?:\d+|one|two|three|four|five)\+? ?(?:years?|yrs?) (?:of )?(?:full[\s-]?time )?(?:work|working|teaching|industry|industrial|job|research)?\s*experience\b|\b(?:work|working|teaching|industry|industrial|job|professional)\s*experience\b|\bexperience\b|\bfreshers?\b|అనుభవం|अनुभव"),
    ("dates", r"\b(?:last|closing|due|start(?:ing)?|opening|end|final|exam|test|interview|admission|application|entrance(?: test| exam)?)\s*(?:date|day)s?\b(?:\s+(?:to|of|for)\s+(?:the\s+)?(?:apply\w*|appl\w+|admissions?|registration|submi\w+))?|\bdead ?lines?\b|"
              r"\bwhen\b(?:(?! and )[^?.]){0,60}|\bnotification\b|\bresults?\b|\b(?:applications?|admissions?|registrations?) (?:are |is )?(?:still |now )?(?:open|opened|closed|started)\b|\b(?:are|is) (?:the )?(?:applications?|admissions?|registrations?) (?:still |now )?(?:open|closed|started)\b|"
              r"\bstill open\b|\bschedule\b|\bnext (?:batch|intake|session)\b|\bdates?\b|\beppudu\b|\bkab\b|చివరి తేదీ|ఎప్పుడు|अंतिम (?:तिथि|तारीख)|लास्ट डेट|कब"),
    ("seats", r"\b(?:how many |number of |no\.? of |total )?(?:seats?|vacanc\w*|positions|openings?|slots?)\b|\bintake\b|సీట్లు|सीट\w*"),
    ("documents", r"\b(?:documents?|certificates?|marks ?(?:memos?|sheets?))\b(?: (?:are |is )?(?:required|needed|necessary))?|\brequired documents?\b|పత్రాలు|दस्तावेज़?"),
    ("contact", r"\bwho(?:m)?\b(?: (?:should|do|can|to|all|shall)\b(?: (?:i|we))?)? (?:contact|call|talk|speak|ask|reach|meet)\b(?: to| with)?|\bcontacts?\b|\bphone\b|\b(?:mobile |phone |contact |helpline |office )?numbers?\b(?! of)|\bmobile\b|\bcall\b|\bhelp ?(?:line|desk)\b|"
                r"\btalk\b|\bspeak\b|\breach\b|\b(?:phd |ph\.d\.? )?(?:office|cell)\b|\be-?mail\b|\bwhats ?app\b|నంబర్|నెంబర్|కాంటాక్ట్|ఫోన్|नंबर|नम्बर|संपर्क|फोन"),
    ("eligibility", rf"\b(?:in)?eligib\w*|\beligb\w*|\belgib\w*|\bcriteria\b|\brequire(?:d|ments?)\b|\bqualif(?:y|ied|ications?)\b|\bwho (?:can|all can)\b(?: (?:apply|join|do))?|"
                    rf"\bcan (?:i|we|someone|anyone|my \w+|an? \w+(?: \w+)?|(?:\w+ )?(?:students|graduates|holders|candidates|people|professionals)|{_DEGREE}(?: \w+)?)\s+(?:directly |also |still )?(?:do|join|pursue|apply|get|take|study|enrol+)\b(?: (?:for|to|admission))?|\bam i\b|"
                    rf"\b(?:minimum|min|required) (?:marks|percent\w*|cgpa|qualification)\b|\bpercent\w*\b|\bcgpa\b|\bmarks\b|\d+(?:\.\d+)?\s?%|\brelaxation\b|\breservation\b|\b(?:sc|st|obc|ews|pwd|bc)\b(?! ?a)|\bkaun\b|\bevaru\b|"
                    rf"{_BACKGROUND.pattern}|అర్హత\w*|पात्रता|योग्यता|कौन|ఎవరు"),
    ("fees", _FEE),
    ("fellowship", r"\bfell?ow\s?sh?i?ps?\b|\bstip+[ea]nds?\b|\bassistant\s?ships?\b|\bschol[ae]r\s?ships?\b|\bfund(?:s|ed|ing)?\b(?! research)|\bfinancial (?:support|assistance|aid|help)\b|\bsalar(?:y|ies)\b|\bpaid\b|\bmonthly\b|\b(?:per|a|every) month\b|"
                   r"\b(?:1|one) lakh\b|\b1,?00,?000\b|\b40,?000\b|స్టైపెండ్|స్కాలర్ ?షిప్\w*|ఫెలోషిప్\w*|फ[ेै]लोशिप|छात्रवृत्ति|स्कॉलरशिप|स्टाइपेंड"),
    ("test", r"\bentrance\b(?: (?:test|exam\w*))?|\b(?:written |eligibility )?(?:exam\w*|tests?)\b(?: pattern)?|\bmcqs?\b|\bmultiple[\s-]choice\b|\bnegative marking\b|\bhow many questions\b|\bpattern\b|\binterviews?\b|\bselect(?:ion|ed)\b|\bproposal\b|\bpareeksha\b|పరీక్ష\w*|परीक्षा"),
    ("syllabus", r"\bs[yi]l+[ae]bus\b|\bsyllabi\b|\bwhat (?:should i|to) (?:prepare|study)\b|\bprepar(?:e|ation)\b|సిలబస్|सिलेबस|पाठ्यक्रम"),
    ("duration", r"\bduration\b|\bhow (?:long|many years|much time)\b|\bnumber of years\b|\b(?:in |minimum |maximum |max |min )?(?:how many )?years?\b|\bkitne saal\b|\benni (?:years|samvatsaralu)\b|ఎన్ని సంవత్సర\w*|कितने साल"),
    ("phases", r"\bphases?\b|\bstages?\b|\bstructured?\b|\bpath\b|\bjourney\b|\binduction\b|\bacceleration\b|\bachievement\b|\bhow (?:does|is) (?:the )?(?:program\w*|it|ph\.?d)\b[^?.]{0,20}\b(?:work|organi[sz]ed)"),
    ("apply", r"\bappl(?:y|ying|ied|ications?)\b(?: (?:form|link|process|portal|page|online))?|\bregist(?:er|ration)\w*(?: link| form)?|\b(?:website |web ?)?links?\b|\bportal\b|\bforms?\b|\bjoin\w*|\bget (?:admission|admitted|into|in)\b|"
              r"\badmission (?:process|procedure|steps?|form|link)\b|\bprocedure\b|\bprocess\b|\bsteps?\b|\blog ?in\b|అప్లై\w*|దరఖాస్తు\w*|आवेदन|अप्लाई|விண்ணப்ப\w*"),
    ("research", r"\bwhy\b|\bbenefits?\b|\badvantages?\b|\bgood\b|\bbest\b|\bworth\b|\bspecial\b|\bfacilit\w*|\bresearch(?:ers?)?\b|\bmentor\w*|\bguidance\b|\bcollaborations?\b|\bpartner\w*|\bfaculty\b|\b(?:sponsored |funded )?projects?\b|"
                 r"\bopportunit\w*|\bchoose\b|\blabs?\b|\bcent(?:er|re)s?\b|\bsupport\b|ఎందుకు|क्यों"),
    ("subjects", r"\bsubjects?\b|\bbranch(?:es)?\b|\bdepartments?\b|\bspeciali[sz]ations?\b|\bdisciplines?\b|\bareas?\b|\bschools?\b|\bfields?\b|\bstreams?\b|\b(?:which|what|how many) (?:all )?(?:ph\.?d\.? )?(?:programmes?|programs?|courses?)\b"),
    ("overview", r"\btell\b|\babout\b|\bdetails?\b|\binfo(?:rmation)?\b|\boffer(?:s|ed|ing)?\b|\bprovid\w+|\bis there\b|\bdo you have\b|\bavailable\b|\badmissions?\b|\bprogram(?:me)?s?\b|\bcourses?\b|\bexplain\b|\binterested\b|\bplanning\b|\bwant(?:ed)? to\b|\bknow\b|"
                 r"\bdescribe\b|\bshow\b|\bgurinchi\b|\bcheppandi\b|\bbatao\b|\bbataiye\b|\bbaare\b|గురించి|చెప్పండి|बारे|बताइए|बताओ"),
))
_PART = re.compile(r"\bpart[\s-]?time\w*|parttime|\bwhile (?:working|doing (?:a |my )?job|employed)\b|\bwork(?:ing)? (?:professionals?|in|as|at|for)\b|\bi(?:['’]?m| am) (?:\w+ )?(?:working|employed)\b|\b(?:job|employ(?:ed|ees?|er)|noc)\b|పార్ట్ ?\W?టైమ్|पार्ट ?\W?टाइम", re.I)
_FULL = re.compile(r"\b(?:regular )?full[\s-]?time\w*|fulltime|ఫుల్ ?టైమ్|फुल ?टाइम", re.I)
_CHANCELLOR = re.compile(r"\bchancell?or(?:['’]?s)?\b|\bcphd\b|\b(?:1|one) lakh\b|\b1,?00,?000\b|ఛాన్సలర్\w*|चांसलर", re.I)
_REGULAR = re.compile(r"\bregular\b|\bnormal\b|\b40,?000\b", re.I)
_BOTH = re.compile(r"\bdiffer\w*|\bcompar\w*|\bvs\b|\bversus\b|\bboth\b|\bbetween\b|\bwhich (?:one|form|fellowship|link)\b|\btwo\b|\btypes?\b|\bor\b", re.I)
_PERCENT = re.compile(r"(\d{1,3}(?:\.\d+)?)\s?(?:%|percent\w*)", re.I)
_BACHELOR = re.compile(r"\b(?:b\.?\s?tech|b\.e\.?|bachelor\w*|b\.?\s?sc|bca|bba|b\.?\s?com|u\.?g|under[\s-]?graduat\w*|degree)\b", re.I)
_MASTER = re.compile(r"\b(?:m\.?\s?tech|m\.e\.?|master\w*|m\.?\s?sc|mca|mba|m\.?\s?com|m\.a\.?|p\.?g|post[\s-]?graduat\w*|m\.?\s?phil)\b", re.I)
_ALLOWANCE = re.compile(r"\brelaxation\b|\breservation\b|\bcategory\b|\b(?:sc|st|obc|ews|pwd|bc)\b|\bcaste\b", re.I)
_WORD = re.compile(r"[a-z][a-z'’]{3,}", re.I)
_FILLER = frozenset("""
have has does with from that this what which where there their them they then than your yours mine will would could should shall please sir madam hello
want wants need needs like also only just more some any here into doing done take taking make made give giving given sent send share says said
university college sruni warangal telangana kindly thanks thank okay sure hi hey dear doubt question questions regarding related wanted
currently presently already possible possibly must being been were very really exactly basically actually still give gives
much many total full high write writing fill filled compulsory mandatory necessary needed without direct directly semester yearly company program programme programmes programs programparttime time
india indian student students candidate candidates scholar scholars person people anyone someone everyone holder holders
same also spend after evarini evariki evarni kisko kisse kisi leaving fresher weekends weekend entha enta enti emiti ela evaru undi unda undha untundi unnaya cheyali cheyyali cheyyalante cheyalante kavali cheppandi cheppu naaku naku meeru mari nenu nenoo chestu chesthu cheyocha cheyyocha cheyochha cheyyochha cheyacha chadivanu anukuntunna anukuntunnanu anukunna chesanu chesaanu avthunda avutunda istaru isthara istara vastundi
kitna kitni kitne kaise kaun kaunsa kahan karna karne karu kare karni chahiye hain liye mujhe mera meri baad milta milti milega hota hoti sakta sakte sakti batao bataiye bataye kyun wala wali
eppadi evlo irukka venum enna panna mudiyuma kaay kasa kashi aahe pahije
2027 2028 year
""".split())


@dataclass(frozen=True)
class Ask:
    """One question about the Ph.D. (or a post-doctoral fellowship), and its checked answer."""
    area: str
    kinds: tuple[str, ...]
    reply: Reply
    exact: bool                       # every word was understood: the checked answer is the whole answer
    priced: bool = False              # it asks for a price, which waits for the mobile number
    topic: str = ""                   # a subject the student names that the University's information does not


def _meta(name: str) -> dict:
    fact = fact_service.get_fact(_IDS[name])
    return dict(fact.metadata or {}) if fact and fact_service._is_active(fact) else {}


def about(message: str) -> str | None:
    """"phd", "postdoc" or None: whether the message is about one of the two, and about nothing else on the course list."""
    text = lingo_normalize.understood(message or "")
    if _POSTDOC.search(text):
        return POSTDOC
    if not (_NAME.search(text) or _FELLOWSHIP_NAME.search(text) or _ANY_FELLOWSHIP.search(text) or _STIPEND_OF.search(text)):
        return None
    return None if _COURSE.search(_BACKGROUND.sub(" ", text)) else AREA


def office(area: str = AREA) -> str:
    """"the PhD office (9618027788)"."""
    contacts = _meta("contacts")
    number = contacts.get("pdf_office" if area == POSTDOC else "phd_office")
    name = "the PDF office" if area == POSTDOC else "the PhD office"
    return f"{name} (**{number}**)" if number else name


def pay() -> tuple[int, ...]:
    """The fellowships, which are paid to the scholar: public amounts (fee_access.withhold)."""
    m = _meta("fellowships")
    return tuple(m[k] for k in ("regular_per_month", "chancellor_per_month") if m.get(k))


def _read(message: str) -> tuple[list[str], str]:
    """(the parts asked about, what is left of the message)."""
    text = lingo_normalize.understood(message)
    rest = _NAME.sub(" ", _FELLOWSHIP_NAME.sub(lambda m: " office " if "office" in m[0].lower() else " chancellor fellowship ", text))
    rest = re.sub(r"\bsr\s*u(?:niversity)?\b|\bsru\b", " ", rest, flags=re.I)
    kinds = []
    for name, pattern in _KINDS:
        if name == "overview" and kinds:
            rest = pattern.sub(" ", rest)
            continue
        if pattern.search(rest):
            kinds.append(name)
            rest = pattern.sub(" ", rest)
    return kinds, rest


def _field(text: str) -> tuple[str, str] | None:
    """The subject the student names: (its name, its school). An earlier degree is not the subject asked for."""
    asked = _BACKGROUND.sub(" ", text)
    wanted = re.search(r"\b(?:ph\.?\s?d\.?|doctorate)(?: program(?:me)?)? (?:in|on|of)\b(.*)", asked, re.I)
    for part in ((wanted[1], asked) if wanted else (asked,)):
        for pattern, subject, school in _FIELDS:
            if re.search(pattern, part, re.I):
                return subject, school
    return None


_TOPIC = re.compile(r"\b(?:ph\.?\s?d\.?|doctorate)(?: (?:program(?:me)?|degree|course|admission))? (?:in|on)\s+(?:the |a |an )?(?:(?:field|area|subject|topic) of )?([a-z][a-z&/ -]{1,60})", re.I)
_TOPIC_ENDS = re.compile(r"\s*\b(?:and|or|but)\s+(?:who|what|how|when|where|which|is|are|can|will|do|does|i|my)\b.*|\s*\b(?:with|without|at|from|while|as|for|by|to|is|are|was|can|will|would|should|when|if|after|before|offered|offer|available|possible|please|fees?|admissions?|"
                         r"syllabus|stipend|fellowships?|eligib\w*|here|there|because|since|who|what|how|which|sru?|entrance|details?|program(?:me)?s?|courses?|under|also|too|now|soon|through|using|undi|unda|undha|hai|kya|cheyocha|cheyyocha)\b.*", re.I)
_TOPIC_FIRST = re.compile(r"(?:^|[,.?!])([^,.?!]*?)\s+(?:lo|mein|me|main)\s+(?:ph\.?\s?d\b|doctorate)", re.I)                    # "Law lo PhD unda?", "Kya law mein PhD hai?"
_NO_TOPIC = re.compile(r"\b(?:sru?|warangal|hanamkonda|hyderabad|telangana|andhra|india|abroad|university|college|campus|institute|state|country|city|years?|months?|days?|time|regular|mode|online|offline|distance|future|this|that|these|those|your|our|my|any|some|same|it|general|"
                       r"english|telugu|hindi|medium|weekends?|evenings?|jobs?|service|january|february|march|april|may|june|july|august|september|october|november|december|short|detail|brief|private|good|best|top|subjects?|branch(?:es)?|departments?|fields?|areas?|streams?|speciali[sz]ations?|relevant|related|other|another|different|both|one|two|which|what|"
                       r"progress|parallel|order|case|depth|scholarship|total|addition|person|semesters?|holidays?)\b", re.I)


def _topic(text: str) -> str:
    """"PhD in robotics and drones": a subject the University's information does not name. Never confirmed, never denied."""
    asked = _BACKGROUND.sub(" ", text)
    if re.search(r"\b(?:have|has|having|hold|holding|completed|finished|did|done|got|pursuing)\s+(?:an? |my |already )*(?:ph\.?\s?d|doctorate)", asked, re.I) and not re.search(r"\bdo you have\b", asked, re.I):
        return ""
    found = _TOPIC.search(asked)
    name = _TOPIC_ENDS.sub("", found[1]).strip(" -/&") if found else ""
    if not found and (first := _TOPIC_FIRST.search(asked)):
        words = re.split(r"\b(?:lo|mein|me|main|kya|ki|ke|ka)\b", first[1], flags=re.I)[-1].split()
        while words and (words[0].lower() in _FILLER or len(words[0]) < 3):
            words.pop(0)
        name = " ".join(words)
        if len(words) > 3 or re.search(r"[^a-z&/ -]", name, re.I):
            return ""
    return "" if not 3 <= len(name) <= 40 or len(name.split()) > 5 or _NO_TOPIC.search(name) else name


def read(message: str, state: dict | None = None, history: list | None = None, *, source: str = "typed") -> Ask | None:
    """The question about the Ph.D. or a post-doctoral fellowship with its answer, or None when it is not one for here."""
    if source not in ("typed", "button") or not (message or "").strip() or len(message) > 500:
        return None
    area = about(message)
    if not area or not _meta("contacts"):
        return None
    text = lingo_normalize.understood(message)
    if area == POSTDOC:
        kinds, _ = _read(_POSTDOC.sub(" ", message))
        return Ask(POSTDOC, tuple(kinds), _postdoc(), True)
    if not _meta("programme") or _ELSEWHERE.search(text):
        return None
    kinds, rest = _read(message)
    from . import fee_access
    if "fees" in kinds and fee_access.worries_about_cost(message):
        kinds = [k for k in kinds if k not in ("fees", "fellowship")] + ["fellowship"]      # a worry: what helps, not the price again
    if "fellowship" in kinds and "fees" in kinds and not re.search(r"\bpocket\b", text, re.I) and not re.search(_FEE, re.sub(r"\bhow much\b.*", "", text, flags=re.I), re.I):
        kinds.remove("fees")                                                # "how much is the fellowship?"
    part, full, field = bool(_PART.search(text)), bool(_FULL.search(text)), _field(text)
    topic = _topic(text)
    if any(re.search(p, topic, re.I) for p, _, _ in _FIELDS):
        topic = ""
    field = None if topic else field                                        # "My M.Sc is in Physics, can I do a PhD in nanotechnology?"
    full = full or {"fees", "fellowship"} <= set(kinds) and not part and bool(re.search(r"\bpocket\b", text, re.I))
    chancellor = bool(_CHANCELLOR.search(text))
    if chancellor and _REGULAR.search(text) or "fellowship" in kinds and _BOTH.search(text) and not part:
        chancellor = False                                                  # both of them
        kinds = ["fellowship", *[k for k in kinds if k not in ("fellowship", "overview", "eligibility", "apply")], *(["apply"] if re.search(r"\b(?:forms?|links?|appl)", text, re.I) else [])]
    if _PERCENT.search(text) and re.search(_DEGREE, text, re.I) and "eligibility" not in kinds and set(kinds) & {"fellowship", "apply"}:
        kinds = ["eligibility", *kinds]                                     # "I have 52% in M.Tech, which fellowship can I get?"
    kinds = _settled(kinds, text, part=part, chancellor=chancellor, field=field)
    if (topic or field) and "eligibility" in kinds and not _PERCENT.search(text) and not set(kinds) - {"overview", "subjects", "research", "eligibility"} \
            and not re.search(r"\beligib|\bcriteria|\bqualif|\brequire|\bwho can\b|\bminimum\b|\bmarks?\b", _BACKGROUND.sub(" ", text), re.I):
        kinds = ["subjects"]                                                # "Can I do a PhD in Mechanical Engineering?"
    if topic and not set(kinds) - {"overview", "subjects", "research", "part_time", "phases"}:
        kinds = ["subjects"]
    for used in (_PART, _FULL, _CHANCELLOR, _REGULAR, _BOTH, *(re.compile(p, re.I) for p, _, _ in _FIELDS), *([re.compile(re.escape(topic), re.I)] if topic else [])):
        rest = used.sub(" ", rest)
    left = [w for w in _WORD.findall(rest) if w.lower().strip("'’") not in _FILLER]
    return Ask(AREA, tuple(kinds), _answer(kinds, text, part=part, full=full, chancellor=chancellor, field=field, topic=topic),
               exact=bool(kinds) and not left and len(kinds) <= 3 and (not topic or kinds == ["subjects"]), priced="fees" in kinds, topic=topic)


def _settled(kinds: list[str], text: str, *, part: bool, chancellor: bool, field) -> list[str]:
    """One answer for what several words ask together."""
    has = set(kinds)
    if "eligibility" in has and has & {"fellowship", "fees", "apply", "test", "syllabus"} and not _PERCENT.search(text) \
            and not dict(_KINDS)["eligibility"].search(_BACKGROUND.sub(" ", text)):
        kinds = [k for k in kinds if k != "eligibility"]                    # "I finished M.Tech, how much is the stipend?"
    if "exempt" in has:
        kinds = [k for k in kinds if k != "test"]                           # "I have GATE, do I need to write the exam?"
        if not _PERCENT.search(text) and not re.search(r"\beligib", text, re.I):
            kinds = [k for k in kinds if k != "eligibility"]
    if "documents" in has:
        kinds = [k for k in kinds if k not in ("eligibility", "apply")]
    if "test" in has:
        kinds = [k for k in kinds if k != "duration"]                       # "How long is the entrance exam?"
    if "experience" in has:
        kinds = [k for k in kinds if k not in ("eligibility", "duration")]
    if "contact" in has:
        kinds = [k for k in kinds if k not in ("apply", "research")]
    if "dates" in has:
        kinds = [k for k in kinds if k not in ("apply", "test")]
    if "syllabus" in has:
        kinds = [k for k in kinds if k not in ("test", "subjects", "research")]
    if "fees" in has:
        kinds = [k for k in kinds if k not in ("phases", "duration", "apply" if re.search(r"\bapplication\s+(?:form\s+)?fee", text, re.I) else "")]
    if chancellor and "apply" in has and not re.search(r"\bcan\b", text, re.I):
        kinds = [k for k in kinds if k not in ("fellowship", "eligibility")]     # that form, not the whole fellowship again
    if "fellowship" in has:
        kinds = [k for k in kinds if k not in ("research", "phases", "duration") and (k != "eligibility" or not chancellor)]
    if "seats" in has:
        kinds = [k for k in kinds if k != "subjects"]
    if re.search(r"\b(?:which|what) (?:all )?(?:subjects?|branch(?:es)?|speciali[sz]ations?|departments?)\b", text, re.I) and "subjects" in has and not _PERCENT.search(text):
        kinds = [k for k in kinds if k != "eligibility"]                    # "Which subjects can I do a PhD in?"
    if "eligibility" in has:
        kinds = [k for k in kinds if k not in ("research", *(("apply",) if re.search(r"\bcan\b|\bam i\b|\bwho\b|\bkaun\b|\bevaru\b|कौन|ఎవరు", text, re.I) and not re.search(r"\bhow (?:to|do|can|should)\b", text, re.I) else ()))]
    if "apply" in has:
        kinds = [k for k in kinds if k not in ("research", "phases")]
    if chancellor and not set(kinds) - {"overview"}:
        return ["fellowship"]
    if part and not set(kinds) - {"overview", "duration", *(() if _PERCENT.search(text) or re.search(r"\beligib|\bcriteria|\bqualif|\brequire", text, re.I) else ("eligibility",))}:
        return ["part_time"]
    if field and (not set(kinds) - {"overview", "subjects", "research"}):
        return ["subjects", *(["research"] if re.search(r"\bgood\b|\bbest\b|\bbetter\b|\bworth\b|\bwhy\b|\bcompar|\bbenefits?\b|\badvantages?\b|\bchoose\b", text, re.I) else [])]
    return kinds or ["overview"]


_POINTS_BACK = re.compile(r"^\W*(?:and |but |so |ok(?:ay)?,? )?(?:what (?:if|happens)|(?=[^?]*\?)(?=.*\b(?:that|this|it|those|these) one\b|.*\b(?:that|it|those|them)\b)(?:can|could|will|would|is|are|does|do|how|what|which|when|should|must)\b)", re.I)
_ALSO = re.compile(r"\b(?:same|also|too|as well|what about|how about|and|for|bhi|kuda|kooda|koodaa)\b|కూడా|भी", re.I)      # "What about a part-time PhD?"
_ABOUT_THE_CHAT = re.compile(r"\b(?:telugu|hindi|english|tamil|language|translate|explain|repeat|again|mean|sure|name|you|your)\b", re.I)


def follow_up(message: str, state: dict, history: list | None) -> str | None:
    """"fees", "how to apply", "Mathematics" or "contact number" after a Ph.D. answer, as the complete question."""
    if not (message or "").strip() or len(message.split()) > 14:
        return None
    last = next((h.get("text") or "" for h in reversed(history or []) if h.get("role") == "user"), "")
    if about(message):
        return _same_question(message, last) or (_other_way(message, last) if _ALSO.search(message) else None)
    area = state.get("study_focus") if state.get("study_focus") in (AREA, POSTDOC) else about(last)
    if not area or _ELSEWHERE.search(message) or _COURSE.search(_BACKGROUND.sub(" ", message)):
        return None
    kinds, rest = _read(message)
    said = lingo_normalize.understood(message)
    for used in (_PART, _FULL, _CHANCELLOR, _REGULAR, _BOTH, *(re.compile(p, re.I) for p, _, _ in _FIELDS)):
        rest = used.sub(" ", rest)
    named = bool(_PART.search(said) or _FULL.search(said) or _CHANCELLOR.search(said) or _REGULAR.search(said))
    if area == AREA and not set(kinds) - {"overview"} and not named and not _field(said) and _POINTS_BACK.search(message) and not _ABOUT_THE_CHAT.search(message):
        ask = read(last)
        before = sorted((k for k in ask.kinds if k in _CHIPS), key=lambda k: k != "fellowship") if ask else []     # what a student can "get"
        return f"{_CHIPS[before[0]] if before else 'PhD'}: {message.strip()}"
    if any(w.lower().strip("'’") not in _FILLER for w in _WORD.findall(rest)):
        return None
    if area == AREA and (way := _other_way(message, last)):
        return way
    if area == AREA and _field(said) and not set(kinds) - {"overview", "subjects"}:           # the answer to "Which subject are you planning?"
        return f"PhD in {message.strip(' .!?')}" + (" syllabus" if re.search(r"syllab", last, re.I) else "")
    if not (set(kinds) - {"overview"} or named) or re.fullmatch(r"\W*(?:but |and |ok(?:ay)? )?(?:why|good|best|support)\W*", message, re.I):
        return None                                                          # "Why?" asks about the answer, not about the Ph.D.
    # "Will I get a stipend then?" after a question about the part-time Ph.D.
    way = " part-time" if _PART.search(lingo_normalize.understood(last)) and not named and set(kinds) & {"fellowship", "fees", "apply"} else ""
    return f"{'Post-doctoral fellowship' if area == POSTDOC else 'PhD'} {message.strip()}{way}"


def _other_way(message: str, last: str) -> str | None:
    """"Is it the same for part time?" after a question about the fee or the stipend: that question, for the other way to study."""
    said, before = lingo_normalize.understood(message), lingo_normalize.understood(last)
    part, full = bool(_PART.search(said)), bool(_FULL.search(said))
    if part == full or about(last) != AREA and not _FOR_PHD.fullmatch(last):
        return None
    kinds, rest = _read(_PART.sub(" ", _FULL.sub(" ", message)))
    if set(kinds) - {"overview"} or any(w.lower().strip("'’") not in _FILLER for w in _WORD.findall(rest)):
        return None
    asked = [k for k in _read(before)[0] if k in ("fellowship", "fees", "apply")]
    return f"{_CHIPS[asked[0]]} {'part-time' if part else 'full-time'}" if len(asked) == 1 else None


_FOR_PHD = re.compile(r"\W*(?:(?P<go>(?:and|ok(?:ay)?|what about|how about|then|for|in|i mean|i meant)\s+)*)(?:for |in |the |a |my )*ph\.?\s?d\.?(?: (?:program(?:me)?|admissions?|course|ki|ke liye|kosam|lo))?\W*", re.I)


def _same_question(message: str, last: str) -> str | None:
    """"What is the contact number?", then "for PhD": the question before, now about the Ph.D."""
    short = _FOR_PHD.fullmatch(message)
    if not short or not last or about(last) or _ELSEWHERE.search(last) or (_COURSE.search(last) and not short["go"]):
        return None
    asked = [k for k in _read(_COURSE.sub(" ", _BACKGROUND.sub(" ", last)))[0] if k in _CHIPS]
    return " and ".join(_CHIPS[k] for k in asked) if 0 < len(asked) <= 2 else None


def both_halves(message: str, split):
    """fee_access.split() of "PhD fee and stipend": each half still says what it is about."""
    if not split or about(message) != AREA:
        return split
    return replace(split, **{half: said if about(said) else f"PhD {said}" for half in ("public", "held") for said in (getattr(split, half),)})


# ------------------------------------------------------------------------------------------ the answers
def _inr(amount: int) -> str:
    from . import fees
    return fees.inr(amount)


def _listed(items: list[str], word: str = "and") -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + f" {word} " + items[-1]


def _years() -> str:
    low, high = _meta("programme")["years"]
    return f"{low}–{high} years"


def _sources(*names: str) -> tuple[dict, ...]:
    return tuple({"document_id": _IDS[n], "title": "SR University Ph.D. page · December 2026"} for n in dict.fromkeys(names))


def _short(school: str) -> str:
    return school.removeprefix("School of ")


def _exams() -> str:
    return ", ".join(_meta("programme")["eligibility"]["exempt_from_test"]) + " or an equivalent exam"


def _apply_line(kind: str) -> str:
    return f"[Open the form]({_meta('contacts')['apply_' + kind]})"


def _overview(**_) -> str:
    p, pay = _meta("programme"), _meta("fellowships")
    return (f"Yes, SR University offers the **Ph.D.**, full-time and part-time, over **{_years()}**. It's open in five areas: "
            f"{_listed([_short(s['name']) for s in p['schools']])}.\n\n"
            f"- **Who can apply:** You need a relevant master's degree with at least **{p['eligibility']['masters_min_percent']}%**.\n"
            f"- **Fellowship:** Full-time scholars can apply for a fellowship of **{_inr(pay['regular_per_month'])} a month**. In CSE & AI there is also the "
            f"Chancellor's Fellowship of **{_inr(pay['chancellor_per_month'])} a month**.\n"
            f"- **Selection:** There is an entrance test, unless you have qualified in {_exams()}.\n\n"
            "What would you like to know more about?")


def _eligibility(text: str = "", exempt: bool = False, part: bool = False, **_) -> str:
    p = _meta("programme")
    rule, reg = p["eligibility"], p["regulations"]
    need, eased = rule["masters_min_percent"], rule["masters_min_percent"] - reg["relaxation_percent"]
    own, master, bachelor = _PERCENT.search(text), _MASTER.search(text), _BACHELOR.search(re.sub(r"\bpost[\s-]?graduat\w*|\bmaster\w*(?:['’]s)? degree", " ", text, flags=re.I))
    if own and master and float(own[1]) <= 100:
        mark = float(own[1])
        if mark >= need:
            return (f"Yes, you can apply. Your **{own[1]}%** is {'exactly' if mark == need else 'above'} the **{need}%** needed in a relevant master's degree."
                    + ("" if exempt else f" You'll write the entrance test, unless you have qualified in {_exams()}."))
        if mark >= eased:
            return (f"The minimum in the master's degree is **{need}%**, so **{own[1]}%** is enough only with the category relaxation. The Ph.D. regulations allow "
                    f"**{reg['relaxation_percent']}%** less for {reg['relaxation_for']}. Does that apply to you?")
        return (f"The minimum in the master's degree is **{need}%** ({eased}% for {reg['relaxation_for']}), so **{own[1]}%** is below it. "
                f"Please check with {office()} before you apply.")
    if bachelor and not master:
        enough = ""
        if own and float(own[1]) <= 100:
            enough = (f" Your **{own[1]}%** " + ("meets that mark." if float(own[1]) >= reg["direct_entry_min_percent"] else "is below that mark."))
        return ("Yes, direct entry after a bachelor's degree is possible for students with an **exceptional academic record**. The Ph.D. regulations ask for a four-year degree with at least "
                f"**{reg['direct_entry_min_percent']}%**, and some extra coursework.{enough}\n\nThe usual route is a relevant master's degree with at least **{need}%**. "
                f"To check your own case, call {office()}.")
    if _ALLOWANCE.search(text):
        return (f"The minimum in the master's degree is **{need}%**. The Ph.D. regulations allow **{reg['relaxation_percent']}%** less, so **{eased}%**, for {reg['relaxation_for']}.")
    lines = [f"- **Master's degree:** You need a relevant master's degree with at least **{need}%** marks.",
             "- **Bachelor's degree:** With an exceptional academic record you may be eligible for direct entry.",
             *([] if exempt else [f"- **Entrance test:** You don't have to write it if you have qualified in {_exams()}."]),
             *([f"- **Part-time:** You need to be {reg['part_time']}."] if part else [])]
    return ("Here's who can apply for the Ph.D. at SR University:\n\n" + "\n".join(lines) + f"\n\nThe Ph.D. page also lists at least {rule['experience_years_listed']} years of full-time work experience. "
            f"{office()[0].upper() + office()[1:]} can tell you whether you need it.")


def _experience(part: bool = False, **_) -> str:
    p = _meta("programme")
    return (f"The main requirement is a relevant master's degree with at least **{p['eligibility']['masters_min_percent']}%**. The Ph.D. page also lists at least "
            f"**{p['eligibility']['experience_years_listed']} years** of full-time work experience in industry, academia, research or government, but not for whom it is needed. "
            f"{office()[0].upper() + office()[1:]} can tell you what applies to you.\n\nIf you want to keep your job, you can also choose the **part-time Ph.D.**")


def _exempt(**_) -> str:
    return (f"If you have qualified in **{_exams()}**, you don't have to write SR University's Ph.D. entrance test. "
            "You still have the interview, where you present your research proposal.")


def _fellowship(chancellor: bool = False, part: bool = False, field=None, **_) -> str:
    pay = _meta("fellowships")
    regular, top = _inr(pay["regular_per_month"]), _inr(pay["chancellor_per_month"])
    if part:
        return (f"The fellowships are for **full-time** Ph.D. scholars, so there is no fellowship listed for the part-time Ph.D. A full-time scholar can apply for a fellowship of "
                f"**{regular} a month**.")
    if chancellor and field and field[1] != _CSAI:
        return (f"The Chancellor's Fellowship of **{top} a month** is only for a full-time Ph.D. in **CSE & AI**. In any other subject, you can apply for the Regular Fellowship of "
                f"**{regular} a month** if you join full-time.")
    if chancellor:
        return (f"The **Chancellor's Fellowship** is **{top} a month**. You can apply for it if:\n\n"
                "- you join the Ph.D. full-time\n- your Ph.D. is in CSE & AI\n- you have strong coding skills and good knowledge of AI/ML applications\n\n"
                f"It has its own form: [Apply here]({_meta('contacts')['apply_chancellor']}). All other full-time applicants can apply for the Regular Fellowship of **{regular} a month**.")
    if field and field[1] != _CSAI:
        return (f"Full-time Ph.D. scholars in {_short(field[1])} can apply for the Regular Fellowship of **{regular} a month**. The Chancellor's Fellowship is only for CSE & AI.")
    return ("SR University has two fellowships for **full-time** Ph.D. scholars:\n\n"
            f"- **Regular Fellowship: {regular} a month.** Full-time applicants in every school can apply for it, also in CSE & AI.\n"
            f"- **Chancellor's Fellowship: {top} a month.** It's only for CSE & AI, for scholars with strong coding skills and good knowledge of AI/ML applications.\n\n"
            f"Each one has its own form: [Regular Fellowship]({_meta('contacts')['apply_regular']}) or [Chancellor's Fellowship]({_meta('contacts')['apply_chancellor']}).")


def _fees(text: str = "", part: bool = False, full: bool = False, **_) -> str:
    m = _meta("fees")
    if not m:
        return f"{office()[0].upper() + office()[1:]} can tell you the current Ph.D. fee."
    each = m["tuition_per_semester"]
    if part != full:
        way, amount = ("Part-time", each["part_time"]) if part else ("Full-time", each["full_time"])
        table = [f"| {way} Ph.D. | Fee |", "|---|---|", f"| Tuition fee per semester | {_inr(amount)} |", f"| Application fee | {_inr(m['application'])} |",
                 f"| Enrolment fee (one time) | {_inr(m['enrolment_one_time'])} |"]
    else:
        table = ["| Ph.D. fee | Full-time | Part-time |", "|---|---|---|", f"| Tuition fee per semester | {_inr(each['full_time'])} | {_inr(each['part_time'])} |",
                 f"| Application fee | {_inr(m['application'])} | {_inr(m['application'])} |", f"| Enrolment fee (one time) | {_inr(m['enrolment_one_time'])} | {_inr(m['enrolment_one_time'])} |"]
    return ("Here are the Ph.D. fees at SR University:\n\n" + "\n".join(table) + f"\n\nThe Ph.D. takes {_years()}. There is also {m['also_apply']}.")


def _apply(chancellor: bool = False, part: bool = False, field=None, **_) -> str:
    c = _meta("contacts")
    if chancellor:
        return (f"Use the Chancellor's Fellowship form: **[Apply here]({c['apply_chancellor']})**. It's only for the full-time Ph.D. in CSE & AI.\n\nIf you need help with the form, call {office()}.")
    if part or field and field[1] != _CSAI:
        return f"Use the Ph.D. application form: **[Apply here]({c['apply_regular']})**.\n\nIf you need help with the form, call {office()}."
    return ("You apply online. Choose the form that fits you:\n\n"
            f"- **Full-time or part-time Ph.D., any subject:** [Apply here]({c['apply_regular']})\n"
            f"- **Chancellor's Fellowship, only full-time in CSE & AI:** [Apply here]({c['apply_chancellor']})\n\n"
            f"If you need help with the form, call {office()}.")


def _test(**_) -> str:
    p = _meta("programme")
    t, reg = p["test"], p["regulations"]
    return (f"The Ph.D. entrance test has **{t['questions']} multiple-choice questions** and takes about **{t['hours']} hours**. There is **no negative marking**.\n\n"
            f"After it comes an interview, where you present your research proposal. The test counts for {reg['test_share']}% and the interview for {reg['interview_share']}%. "
            f"If you have qualified in {_exams()}, you don't have to write the test.")


def _syllabus(field=None, **_) -> str:
    rows = _meta("programme")["syllabus"]
    named = next((r for r in rows if field and field[0] == r["subject"]), None)
    if named:
        return f"Here's the syllabus for the entrance test: **[Ph.D. in {named['subject']}]({named['url']})**. It's from the {named['school']}."
    if field and field[1] != _CSAI:
        return f"The syllabus for each Ph.D. subject is on the Ph.D. page of sru.edu.in, under **{field[1]}**. {office()[0].upper() + office()[1:]} can also send you the right one."
    return (f"The entrance test has its own syllabus for each subject. These are for the {rows[0]['school']}:\n\n" + "\n".join(f"- [Ph.D. in {r['subject']}]({r['url']})" for r in rows)
            + f"\n\nThe other schools have theirs on the Ph.D. page of sru.edu.in. Which subject are you planning?")


def _duration(**_) -> str:
    reg = _meta("programme")["regulations"]
    return f"The Ph.D. takes **{_years()}**, full-time or part-time. The regulations allow at least {reg['min_years']} and at most {reg['max_years']} years."


def _phases(**_) -> str:
    return "The Ph.D. at SR University has three phases:\n\n" + "\n".join(f"{n}. **{x['name']}:** {x['what']}" for n, x in enumerate(_meta("programme")["phases"], 1))


def _part_time(**_) -> str:
    p = _meta("programme")
    return (f"Yes, you can do the **Ph.D. part-time** at SR University while you keep your job. It takes {_years()}. You need:\n\n"
            f"- a relevant master's degree with at least **{p['eligibility']['masters_min_percent']}%**\n- to be {p['regulations']['part_time']}\n\n"
            f"The fellowships are only for full-time scholars. [Apply for the part-time Ph.D. here]({_meta('contacts')['apply_regular']}).")


def _subjects(field=None, topic="", **_) -> str:
    p = _meta("programme")
    if topic:
        return (f"SR University has Ph.D. programmes in five schools: {_listed([_short(s['name']) for s in p['schools']])}. "
                f"Please ask {office()} whether **{topic}** is open as a Ph.D. subject. They can also tell you about a guide in that area.")
    if field:
        subject, school = field
        row = next((r for r in p["syllabus"] if r["subject"] == subject), None)
        if row:
            return (f"Yes, SR University offers the **Ph.D. in {subject}** in the {school}. You need a relevant master's degree with at least **{p['eligibility']['masters_min_percent']}%**. "
                    f"Here's the [syllabus for the entrance test]({row['url']}).")
        number = next(s["programmes"] for s in p["schools"] if s["name"] == school)
        if subject:
            return f"The {school} has **{number} Ph.D. programmes**. Please check with {office()} whether **{subject}** is open for this admission. You need a relevant master's degree with at least **{p['eligibility']['masters_min_percent']}%**."
        return f"Yes, the **{school}** has **{number} Ph.D. programmes**. {office()[0].upper() + office()[1:]} can tell you which subjects are open for this admission."
    named = _listed([r["subject"] for r in p["syllabus"]])
    return ("SR University has Ph.D. programmes in five schools:\n\n" + "\n".join(
        f"- **{_short(s['name'])}:** {s['programmes']}" + (f" ({named})" if s["name"] == _CSAI else "") for s in p["schools"]) + "\n\nWhich subject are you planning?")


def _research(**_) -> str:
    r = _meta("research")
    return ("Here's what you get as a Ph.D. scholar at SR University:\n\n"
            f"- **Guidance:** {r['phd_faculty']} Ph.D. faculty, including postdocs from top universities, IITs and NITs, guide you from the first idea to the final thesis.\n"
            f"- **Real projects:** The university has {r['sponsored_projects']} sponsored projects and programmes, with {r['research_funding']} in research funding.\n"
            "- **Support around you:** You work with advanced labs, interdisciplinary centres, and global and industry partners.\n\n"
            "Which area would you like to do your research in?")


def _dates(**_) -> str:
    return f"I don't have the current Ph.D. dates, and I don't want to guess. Please call {office()} for the last date, the entrance test and the interview."


def _seats(**_) -> str:
    return f"I don't have the number of Ph.D. seats. {office()[0].upper() + office()[1:]} can tell you what is open in your subject."


def _documents(**_) -> str:
    return f"Please ask {office()} which documents to keep ready. I don't have their list, and I don't want to give you a wrong one."


def _contact(**_) -> str:
    return f"For anything about the Ph.D., call {office()}. For a post-doctoral fellowship, call {office(POSTDOC)}."


def _postdoc() -> Reply:
    return Reply(f"For a post-doctoral fellowship (PDF) at SR University, please call {office(POSTDOC)}. They can tell you about openings, eligibility, the stipend and how to apply.",
                 _sources("contacts"), chips=("Tell me about PhD",))


_PARTS = {
    "overview": (_overview, ("programme", "fellowships")), "eligibility": (_eligibility, ("programme",)), "experience": (_experience, ("programme",)), "exempt": (_exempt, ("programme",)),
    "fellowship": (_fellowship, ("fellowships",)), "fees": (_fees, ("fees",)), "apply": (_apply, ("contacts",)), "test": (_test, ("programme",)), "syllabus": (_syllabus, ("programme",)),
    "duration": (_duration, ("programme",)), "phases": (_phases, ("programme",)), "part_time": (_part_time, ("programme",)), "subjects": (_subjects, ("programme",)),
    "research": (_research, ("research",)), "dates": (_dates, ("contacts",)), "seats": (_seats, ("contacts",)), "contact": (_contact, ("contacts",)), "documents": (_documents, ("contacts",)),
}
_CHIPS = {"eligibility": "PhD eligibility", "fellowship": "PhD fellowships", "fees": "PhD fees", "apply": "How to apply for PhD", "test": "PhD entrance test", "contact": "PhD office number"}
_NEXT = {
    "overview": ("eligibility", "fellowship", "fees", "apply"), "eligibility": ("test", "fellowship", "apply"), "experience": ("eligibility", "fellowship", "apply"), "exempt": ("eligibility", "fellowship", "apply"),
    "fellowship": ("eligibility", "apply", "fees"), "fees": ("fellowship", "eligibility", "apply"), "apply": ("eligibility", "test", "fellowship"), "test": ("syllabus", "eligibility", "apply"),
    "syllabus": ("test", "eligibility", "apply"), "duration": ("eligibility", "fellowship", "apply"), "phases": ("eligibility", "fellowship", "apply"), "part_time": ("eligibility", "fees", "apply"),
    "subjects": ("eligibility", "fellowship", "apply"), "research": ("eligibility", "fellowship", "apply"), "dates": ("eligibility", "apply"), "seats": ("eligibility", "apply"), "contact": ("eligibility", "apply"), "documents": ("eligibility", "apply"),
}
_CHIPS["syllabus"] = "PhD syllabus"


def _answer(kinds: list[str], text: str, **how) -> Reply:
    exempt = "exempt" in kinds
    parts, names, chips = [], [], []
    for kind in kinds[:3]:
        write, facts = _PARTS[kind]
        parts.append(write(text=text, exempt=exempt, **how))
        names += facts
        chips += _NEXT[kind]
    if how.get("topic") and "subjects" not in kinds:
        parts.append(f"Please also ask {office()} whether **{how['topic']}** is open as a Ph.D. subject.")
    said = "\n\n".join(parts)
    once = office()
    if said.count(once) > 1:                                # the number once is enough
        head, _, tail = said.rpartition(once)
        said = head.replace(once, "the PhD office") + once + tail
    if len(parts) > 1:                                      # a question back belongs at the end of the reply, or nowhere
        said = "\n\n".join(p if n == len(parts) - 1 else re.sub(r"\s*(?:Which|What) [^.?!\n]*\?$", "", p) for n, p in enumerate(said.split("\n\n")))
    return Reply(said, _sources(*names), chips=tuple(_CHIPS[c] for c in dict.fromkeys(chips) if c not in kinds)[:3])


# ------------------------------------------------------------------------------------------ the model's part
_CONDITIONS = re.compile(r"\bteach\w*|\bhours?\b|\blab(?:oratory)? (?:assist|dut|work)\w*|\bcondition\w*|\bdut(?:y|ies)\b|\bhow (?:long|many (?:years|months))\b|\btenure\b|\brenew\w*|\bextend\w*|\bextension\b|"
                         r"\bfull (?:duration|course)\b|\b(?:all|every) (?:the )?years?\b|\bbond\b|\brules?\b", re.I)


def _facts(*, fees: bool, question: str = "") -> list[str]:
    p, c, m = _meta("programme"), _meta("contacts"), _meta("fees")
    reg = p["regulations"]
    lines = [fact_service.get_fact(_IDS[n]).statement for n in ("programme", "fellowships", "research")]
    lines += [f"Ph.D. regulations: {reg['relaxation_percent']}% lower minimum for {reg['relaxation_for']}; direct entry after a four-year bachelor's degree needs {reg['direct_entry_min_percent']}% and extra coursework; "
              f"the entrance test counts for {reg['test_share']}% and the interview with the research proposal for {reg['interview_share']}%; "
              f"a part-time scholar is {reg['part_time']}.",
              f"The Ph.D. takes {_years()}, full-time or part-time: give this as the duration. {reg['max_years']} years is only the limit in the regulations.",
              "The fellowships are for full-time scholars only.",
              *([f"Ph.D. regulations on the fellowship: it runs for {reg['fellowship_years']} years from registration, and the scholar gives {reg['fellowship_teaching_hours_per_week']} hours a week of teaching or "
              "laboratory assistance. Say it is from the regulations and that the PhD office can confirm it."] if _CONDITIONS.search(question) else []),
              f"The Ph.D. page lists at least {p['eligibility']['experience_years_listed']} years of full-time work experience, without saying who needs it.",
              f"The PhD office's number is {c['phd_office']}. The PDF (post-doctoral) office's number is {c['pdf_office']}.",
              f"Application forms: Chancellor's Fellowship {c['apply_chancellor']} ; every other Ph.D. applicant {c['apply_regular']}"]
    lines += [f"Phase {n}, {x['name']}: {x['what']}." for n, x in enumerate(p["phases"], 1)]
    lines += [f"Entrance test syllabus, Ph.D. in {r['subject']}: {r['url']}" for r in p["syllabus"]]
    if fees and m:
        lines.append(fact_service.get_fact(_IDS["fees"]).statement)
    return lines


def brief(ask: Ask, question: str = "") -> tuple[str, str]:
    """(the reply brief for the model, the facts its words are checked against)."""
    facts = "\n".join(f"- {line}" for line in _facts(fees=ask.priced, question=question))
    unknown = "\n".join(f"- {line}" for line in [*_meta("programme")["not_known"], *([] if _CONDITIONS.search(question) else ["the conditions of the fellowship"]), "every subject that CONFIRMED does not name" + (f", here: {ask.topic}" if ask.topic else "") + " (never say that it is offered or that a school covers it; the PhD office can tell)", *([] if ask.priced else ["(the fee is not part of this question: do not mention it)"])])
    return f"{load_prompt(PROMPT)}\n\nCONFIRMED:\n{facts}\n\nNOT KNOWN:\n{unknown}", facts


_FIGURE = re.compile(r"\d[\d,]*(?:\.\d+)?")
_HELPLINE = re.compile(r"(?:\+?91[\s-]*)?\b833[\s-]?100[\s-]?(?:3030|4040)\b")
_ADMISSIONS = re.compile(r"\badmissions?\s+(?:office|team|department|desk|cell|help\s?line)\b", re.I)
_LINK = re.compile(r"https?://[^\s)>\]*]+", re.I)


_LEFT_OPEN = re.compile(r"\b(?:whether|if|check|confirm\w*|ask|office|don['’]?t|do not|not|can['’]?t|cannot|adagandi|kanukkondi|poochh?\w*|puchh?\w*)\b|\?", re.I)


def faults(words: str, ask: Ask, facts: str, said: str = "") -> list[str]:
    """What the facts and the student's own words (`said`) don't support. Any of it sends the checked answer instead."""
    known = {f.replace(",", "") for text in (facts, ask.reply.text, said) for f in _FIGURE.findall(text)}
    found = []
    if ask.topic:
        named = "|".join(re.escape(w) for w in re.findall(r"[a-z]{3,}", ask.topic, re.I) if w.lower() not in ("and", "the", "for"))
        found += ["subject: not in the facts" for s in re.split(r"(?<=[.!?।\n])\s+", re.sub(r"\bPh\.D\.", "PhD", words)) if named and re.search(rf"\b(?:{named})", s, re.I) and not _LEFT_OPEN.search(s)][:1]
    found += [f"figure: {f}" for f in _FIGURE.findall(_LINK.sub(" ", words)) if len(f.replace(",", "")) >= 2 and f.replace(",", "") not in known]
    links = set(_LINK.findall(facts))
    found += [f"link: {u[:60]}" for u in _LINK.findall(words) if u.rstrip(".,;") not in links]
    reg = (_meta("programme").get("regulations") or {})
    if re.search(rf"\b{reg.get('min_years')}\s*(?:-|–|to|se|nunchi)\s*{reg.get('max_years')}\b", words):
        found.append("duration: the limits of the regulations")
    if re.search(rf"\bup ?to\s*\**{_AMOUNT}|{_AMOUNT}\**\s*(?:(?:a|per|/) ?month\s*|/month\s*|monthly\s*)?(?:varaku|tak|వరకు|तक)", words, re.I):
        found.append("amount: 'up to'")
    if _HELPLINE.search(words) or _ADMISSIONS.search(words):
        found.append("office: the admissions helpline")
    return found


def plain(ask: Ask) -> str:
    """The checked answer when the model can't be used for a question with something more in it."""
    more = f"For anything else about your case, call {office()}."
    return ask.reply.text if re.sub(r"\D", "", office()) in re.sub(r"\D", "", ask.reply.text) else f"{ask.reply.text}\n\n{more}"


def buttons(message: str) -> list[str]:
    """The next steps under a Ph.D. answer the model wrote from the handbook (hostel, thesis, coursework)."""
    if about(message) == POSTDOC:
        return ["Tell me about PhD"]
    return [_CHIPS[k] for k in ("eligibility", "fellowship", "apply")]


def note(message: str) -> str:
    """For a reply the model writes from the handbook (coursework, thesis, library): the facts and the right office."""
    area = about(message)
    if not area or not _meta("programme"):
        return ""
    return ("SR UNIVERSITY PH.D. FACTS (29 Dec 2026; they replace older Ph.D. amounts, links and contacts):\n" + "\n".join(f"- {line}" for line in _facts(fees=False, question=message))
            + f"\nFor a Ph.D. question name {office()} as the contact, for a post-doctoral one {office(POSTDOC)}. Never give the admissions helpline, the Admissions Office or the admission portal for them.")


def _written_about(text: str, question: str, contacts: dict) -> str | None:
    """A reply that gives the PhD office and names no other course is about the Ph.D., also when the question didn't say so."""
    if not contacts or _COURSE.search(text) or _COURSE.search(question) or dict(_KINDS)["contact"].search(question):
        return None
    return next((area for area, key in ((AREA, "phd_office"), (POSTDOC, "pdf_office")) if str(contacts[key]) in re.sub(r"[\s-]", "", text)), None)


def own_office(text: str, question: str) -> str:
    """The last check on any reply about the Ph.D. or a post-doctoral fellowship: the right office, not the admissions helpline."""
    if not text or not (_HELPLINE.search(text) or _ADMISSIONS.search(text)):
        return text
    contacts = _meta("contacts")
    area = about(question) or _written_about(text, question, contacts)
    if not area or not contacts:
        return text
    number = contacts["pdf_office" if area == POSTDOC else "phd_office"]
    text = re.sub(_HELPLINE.pattern + r"(?:\s*(?:/|or|and|,)\s*" + _HELPLINE.pattern + r")+", number, text)
    text = _HELPLINE.sub(number, text)
    text = re.sub(r"\s*(?:/|\bor\b|,)\s*\**(?:info|admissions)@sru\.edu\.in\**", "", text, flags=re.I)
    return _ADMISSIONS.sub("PDF office" if area == POSTDOC else "PhD office", text)
