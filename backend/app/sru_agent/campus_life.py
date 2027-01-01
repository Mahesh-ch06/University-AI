"""Events, campus life, clubs, sports, hostel life and food (v4.14.0).

Answers come only from facts the admissions team approved on 24 Nov 2026 (more club and fest detail: the owner's
descriptions of 14 Dec 2026, handbook 19) (sru.edu.in Events / Campus Life / Clubs
pages, the admissions presentation of 30 Oct 2026, the hostel rules and fee documents, the official YouTube
channel). The events themselves are the admin panel's list (Admin -> Campus media -> Events), so an event added
or edited there is used in the very next answer. No source links are shown to students.

topic(message, waiting) -> the topic key, or None (not about these things, or an answer to a pending step).
answer(key, message)    -> Answer(text, chips, event_ids, video_ids): the verified text (the model may word it,
                           see agent._reply), the event cards to show (in order) and the official videos.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime

from app.services import app_settings

from . import campus_facts

# A message about one of these is not ours: fees, admissions, placements, rankings... (or several questions).
_OTHER_TOPIC = re.compile(
    r"\b(fee|fees|cost|price|pay|paid|tuition|scholar\w*|concession|discount|eligib\w*|cut-?off|marks?|percent\w*|"
    r"apply|application|admission|placement\w*|package|lpa|salary|recruit\w*|rank\w*|nirf|naac|accredit\w*|"
    r"syllab\w*|curricul\w*|faculty|professor|callback|call me|visit|bus|transport|refund|deadline|document\w*|"
    r"loan|hall ticket|exam|room types?|sharing|ac rooms?|non-?ac|curfew|in-?time|out-?pass|rules?|warden|"
    r"ragging|safety|(?<!cyber\s)security|laundry charge|deposit|quota|reservation|ncc|defence|disab\w*|orphan|single\s+parent)\b|"
    r"\d+\s*%", re.I)
# General-knowledge questions that only share a word with campus life ("who won the cricket world cup?").
_WORLD = re.compile(
    r"\b(who\s+won|world\s+cup|ipl|t20|odi|test\s+match|score|olympics?|fifa|premier\s+league|virat|dhoni|"
    r"sachin|cricketer|footballer|recipe|how\s+to\s+(?:cook|make)|movie|film|actor|actress|song\s+lyrics|"
    r"prime\s+minister|president|capital\s+of|weather|news|stock\s+price|bitcoin)\b", re.I)
_QUESTIONISH = re.compile(
    r"\?|^\s*(?:how|what|whats|what's|which|when|where|who|is|are|was|do|does|did|can|could|will|tell|show|any|"
    r"explain|describe|share|give|list|i want|i wanna|want to know|info|details?)\b", re.I)

_EVENTS = re.compile(
    r"\b(events?|fests?|festivals?|celebrat\w*|cultural\s+(?:activit\w*|programs?|programmes?|nights?)|"
    r"concerts?|dj\s+night|annual\s+day|culturals|extra-?curricular)\b", re.I)
_CLUBS = re.compile(r"\b(clubs?|societ(?:y|ies)|student\s+chapters?|chapters?|communit(?:y|ies)\s+for\s+students)\b",
                    re.I)
_SPORTS = re.compile(
    r"\b(sports?|gym|gymnasium|fitness|games|cricket|football|basketball|badminton|tennis|volleyball|kabaddi|"
    r"kho[\s-]?kho|throw\s?ball|carroms?|chess|athletics?|playground|stadium|swimming|yoga|martial\s+arts?|workout)\b", re.I)
_FOOD = re.compile(
    r"\b(food|mess|meals?|canteen|cafeteria|cafe|dining|breakfast|lunch|dinner|snacks?|tiffin|veg|vegetarian|"
    r"non-?veg\w*|chicken|egg|eggs|biryani|menu|kitchen|eat|eating|hungry|kiosks?|food\s+court|midnight|late[\s-]night|"
    r"cravings?)\b", re.I)
_HOSTEL_LIFE = re.compile(
    r"\bhostel\s*(?:life|lyf|experience|culture|environment|atmosphere|vibes?|days)\b|"
    r"\b(?:life|living|staying|stay)\s+in\s+(?:the\s+)?hostels?\b|"
    r"\bhow\s+(?:is|are|was)\s+(?:the\s+)?hostels?\s*(?:here|at\s+sru|in\s+sru)?\s*[?!.]*$|"
    r"\b(?:is|are)\s+(?:the\s+)?hostels?\s+(?:good|nice|comfortable|clean|ok|okay|fun|bad)\b|"
    r"\bhostels?\s+(?:good|nice|ok|okay)\s*\?", re.I)
_CAMPUS_LIFE = re.compile(
    r"\b(?:campus|student|college|university|uni)\s*(?:life|lyf|experience|culture|environment|atmosphere|vibes?)\b|"
    r"\blife\s+(?:at|in)\s+(?:sru|sr\s+university|the\s+campus|campus|this\s+college|the\s+college|your\s+college)\b|"
    r"\bhow\s+(?:is|are|was)\s+(?:the\s+)?(?:campus|college|university|sru)\s*(?:here|life)?\s*[?!.]*$|"
    r"\bwhat\s+(?:do|can)\s+(?:students|we|i)\s+do\s+(?:after|beyond|outside)\s+(?:classes|class|college)\b|"
    # 16 Dec 2026 (real-model probe): "what do students even do for fun there?", "how do students spend their free
    # time?", "anything to do outside class?": the same question in other words. Never "after B.Tech" (a career one).
    r"\b(?:students?|we|i|you|people|they)\b.{0,30}\bdo\b.{0,20}\b(?:for\s+fun|in\s+(?:their|my|our|the)\s+"
    r"(?:free|spare|leisure)\s+time|on\s+weekends?|in\s+the\s+evenings?|after\s+(?:classes|class|lectures|college\s+hours))\b|"
    r"\b(?:spend|use)\b.{0,25}\b(?:free|spare|leisure)\s+time\b|"
    r"\b(?:free|spare|leisure)\s+time\b.{0,30}\b(?:sru|campus|college|university|students?|here|there|hostel)\b|"
    r"\b(?:anything|things|stuff|something|activities)\s+(?:to\s+do\s+)?(?:for\s+fun|outside\s+(?:the\s+)?"
    r"(?:class|classes|classroom|lectures|academics|studies))\b|"
    r"\b(?:outside|beyond|apart\s+from)\s+(?:the\s+)?(?:class|classes|classroom|lectures|academics|studies)\b.{0,40}"
    r"\b(?:do|activities|fun|enjoy|involved|participate)\b|"
    r"\bfor\s+fun\s+(?:at|in|on)\s+(?:sru|the\s+campus|campus|college|university|there|here)\b|"
    r"\b(?:is\s+there|any)\s+(?:fun|entertainment)\b|"
    r"\b(?:fun|enjoy\w*|activities)\s+(?:at|in|on)\s+(?:sru|the\s+campus|campus|college)\b|"
    r"\bstudent\s+activities\b|\bis\s+(?:sru|the\s+campus|campus)\s+(?:fun|boring|good\s+for\s+students)\b", re.I)
_WELLNESS = re.compile(
    r"\b(mental\s+health|stress|anxiety|depress\w*|wellness|well-?being|medical|doctor|hospital|health\s*(?:centre|"
    r"center|care|clinic)|clinic|ambulance|first\s+aid|sick|fever|emergency)\b", re.I)


# ---- the 39 clubs on sru.edu.in/clubs-organisations (official descriptions) ---------------------------------------
# (group, name, aliases students use, description)
CLUBS = [
    ("tech", "Google Developers Club", "google developers, gdsc, gdg, google", "Learn through Google technologies, developer tools and hands-on projects, and connect with fellow developers."),
    ("tech", "AWS Club", "aws, amazon web services", "Hands-on cloud computing with AWS technologies, building practical projects."),
    ("tech", "Azure Developer Club", "azure, microsoft azure", "Learn and build with Microsoft Azure through projects, workshops and activities."),
    ("tech", "Cloud Computing and DevOps Club", "cloud, devops", "How modern applications are built, deployed and managed, with practical cloud and DevOps exposure."),
    ("tech", "AI & ML Club", "ai, ml, ai & ml, artificial intelligence, machine learning", "Hands-on Artificial Intelligence and Machine Learning projects."),
    ("tech", "Data Science Club", "data science, data, analytics", "Work with data to solve real-world problems and build practical skills."),
    ("tech", "Coding Club", "coding, programming, competitive programming, cp", "Turn ideas into code: practise, build projects and take on coding challenges."),
    ("tech", "GeeksforGeeks Club", "geeksforgeeks, gfg, dsa, problem solving", "Practise coding, problem-solving and technical skills together."),
    ("tech", "GitHub Club", "github, open source, git", "Build and collaborate on real projects, with open-source contributions and team development."),
    ("tech", "Hackathon Club", "hackathon", "Team up and turn an idea into a working solution under real challenges."),
    ("tech", "Cyber Security Club", "cyber security, cybersecurity, ethical hacking, hacking, security", "Explore cybersecurity, ethical hacking and practical security concepts."),
    ("tech", "IEEE Club", "ieee, electronics, electrical", "Connect engineering concepts with practical applications and emerging technologies."),
    ("tech", "ACM Student Chapter", "acm", "Explore the wider world of computing through events, projects and discussions."),
    ("tech", "ACM-Women", "acm-women, acm women, women in tech, women in computing, girls in tech", "A supportive space for women interested in computing and technology."),
    ("tech", "Computer Society of India (CSI)", "csi, computer society", "Technical events, projects and activities beyond the classroom."),
    ("tech", "ACIS Club", "acis, information systems", "Learn about computing and information systems through ideas and projects."),
    ("culture", "Ashwavega Club", "ashwavega, cultural club, culture club", "Celebrates the energy, talent and creativity of student life: participate, perform and make campus memories."),
    ("culture", "Dance Club", "dance, dancing", "Learn, perform and enjoy dancing together, whether you're experienced or trying it for the first time."),
    ("culture", "Drama Club", "drama, theatre, theater, acting, skit", "Bring stories to life on stage, build confidence and express yourself."),
    ("culture", "Sangeetam Club", "sangeetam, music, singing, band, instrument", "For students who love music: sing, play and perform."),
    ("culture", "Photopedia Club", "photopedia, photography, photo, camera", "Capture people, places and moments while developing your photography skills."),
    ("culture", "Fashion Club", "fashion, styling, modelling, modeling, ramp", "Explore fashion, styling and trends, and develop your own style."),
    ("culture", "Designing and Branding Club", "designing, design, branding, graphic design", "Visual communication, branding and creative design."),
    ("culture", "Digital Design and Branding Club", "digital design", "Turn ideas into visuals that make an impact."),
    ("culture", "LMCC", "lmcc, literature, debate, debating, public speaking, communication, writing, poetry", "For students who love words and ideas: communication skills, literature and creative expression."),
    ("culture", "E-Gaming Club", "e-gaming, egaming, gaming, esports, games club", "Gaming enthusiasts connect and compete in friendly matches."),
    ("sports", "Sports Club", "sports club", "Play, compete and stay active, with teamwork and a healthy competitive spirit."),
    ("sports", "Yoga Club", "yoga, meditation", "Practise yoga, improve your focus and find balance."),
    ("sports", "Martial Arts Club", "martial arts, karate, taekwondo, self defence, self-defence, self defense, kung fu", "Strength, discipline, confidence and self-defence skills."),
    ("sports", "Adventure Club", "adventure, trekking, trek, hiking, camping", "Step outside your comfort zone, explore and make memories."),
    ("sports", "Gardening Club", "gardening, plants, nature, environment, green club", "Plant and nurture, and help make the campus greener."),
    ("business", "Startup & Innovation Club", "startup, startups, innovation, entrepreneurship, entrepreneur", "Take an idea further: learn, experiment, build and connect with an entrepreneurial community."),
    ("business", "Finance Club", "finance, investment, investing, stock market, stocks, trading", "Money and business in practice: finance, investments and budgeting."),
    ("business", "Marketing Club", "marketing, advertising, brands", "Brands, campaigns, consumer behaviour and the creative side of marketing."),
    ("business", "HR Club", "hr, human resources, people management", "HR, leadership, teamwork and people management."),
    ("business", "Business Analytics Club", "business analytics", "How businesses use data to make better decisions."),
    ("business", "Logistics & Supply Chain Club", "logistics, supply chain, operations", "Planning, operations, logistics and supply chain management."),
    ("business", "International Student Affairs Networking Club", "international student, international students, networking, foreign students", "Brings students from different backgrounds together to share cultures and experiences."),
]
# Clubs of one department, not on that page. SR University confirmed on 1 Jan 2027 that these five still run; only the
# department is known, so the description says no more. Found when the message speaks of a club or uses the club's name.
DEPARTMENT_CLUBS = [
    ("department", "SAE Collegiate Club", "sae collegiate, sae, automotive, mechanical", "A club of the Mechanical Engineering department."),
    ("department", "Robotics Club", "robotics, robotic, robots, robot, mechanical", "A club of the Mechanical Engineering department."),
    ("department", "ElectrAIfy Club", "electraify, eee, electrical and electronics", "A club of the Electrical & Electronics Engineering (EEE) department."),
    ("department", "Byte Optimizers Club", "byte optimizers, byte optimisers, byte optimizer, iot, internet of things, ece", "An IoT club of the Electronics & Communication Engineering (ECE) department."),
    ("department", "AGRIGYAN", "agrigyan, agri, agriculture", "A club of the School of Agriculture."),
]
_DEPARTMENT_CLUB_NAMES = re.compile(r"\b(?:sae|electraify|byte\s+optimi[sz]ers?|agrigyan)\b", re.I)
CLUB_GROUPS = {"tech": "Tech clubs", "culture": "Culture & creativity clubs", "sports": "Sports & wellbeing clubs",
               "business": "Business & leadership clubs"}

# ---- more about some clubs and fests: the owner's descriptions of 14 Dec 2026 (handbook 19) -----------------------
CLUB_DETAILS = {
    "Google Developers Club": [
        "Explore Google technologies: Android, Flutter, Firebase, Google Cloud and AI/ML tools",
        "Workshops, study jams and hands-on sessions led by peers and industry mentors",
        "Build real-world projects and connect with the global developer community for networking and career growth",
    ],
    "Startup & Innovation Club": [
        "Idea pitching sessions, startup talks, and workshops on business planning, product development and funding",
        "Mentorship from founders, alumni and industry experts",
        "Builds leadership, creativity and a problem-solving mindset",
    ],
    "GeeksforGeeks Club": [
        "Programming, data structures and algorithms, and core computer science fundamentals",
        "Coding contests, workshops and peer-learning sessions for technical interviews and placements",
        "GeeksforGeeks resources, practice problems and guidance from mentors and seniors; competitive programming",
    ],
    "AI & ML Club": [
        "Artificial intelligence, machine learning and deep learning with Python, TensorFlow and PyTorch",
        "Projects on real-world problems such as image recognition, chatbots and predictive models",
        "Talks and competitions on the latest trends in AI",
    ],
    "Coding Club": [
        "Coding contests, weekly practice sessions, and workshops on languages, data structures and algorithms",
        "Learn from peers and seniors while preparing for placements and competitive programming",
        "Build projects together; welcoming for beginners and experienced coders alike",
    ],
    "Data Science Club": [
        "Sessions on Python, statistics, data visualisation and machine learning",
        "Hands-on projects with real-world datasets, Kaggle-style challenges and expert talks",
        "Prepares students for careers in analytics, business intelligence and data-driven decision making",
    ],
    "Cyber Security Club": [
        "Workshops on ethical hacking, network security, cryptography and secure coding",
        "Capture the Flag (CTF) competitions and hands-on labs on real-world attacks and defences",
        "Promotes responsible, ethical use of technology and safe digital habits on campus",
    ],
}
EVENT_DETAILS = {
    "sparkrill": ["Energetic dance performances, music, singing, fashion shows and exciting competitions",
                  "A platform to express yourself, explore your talents and create unforgettable memories"],
    "navadhara": ["Celebrates India's rich traditions, heritage and diversity",
                  "Regional cultures showcased through traditional dance, music, art and performances",
                  "Encourages cultural awareness and unity among students"],
    "lumina": ["An evening of fun, entertainment and bonding for hostel students",
               "DJ nights, dance performances, singing, ramp walks and engaging activities",
               "Strengthens friendships and makes hostel life memorable"],
    "swagatham": ["The grand welcome for freshers into the SR University family",
                  "Newcomers showcase their talents through dance, music, singing and other performances",
                  "A great start for new friendships"],
    "pragathi": ["Students showcase technical projects, prototypes and ideas to faculty, peers and industry guests",
                 "Participants receive feedback, evaluation and recognition for their work",
                 "Builds confidence, presentation skills, creativity and collaboration across departments"],
    "hackathon": ["Team coding competitions to build innovative solutions within a limited time",
                  "Training and team-building for college, national and industry-level hackathons",
                  "Sharpen coding, design thinking and rapid prototyping, with prizes and recognition to win"],
}


def _bullets(lines: list[str]) -> str:
    return "\n".join(f"• {line}" for line in lines)

_GROUP_WORDS = {"tech": r"tech\w*|technical|coding\s+clubs", "culture": r"cultur\w*|creativ\w*|arts?\b|fun\s+clubs",
                "sports": r"sports?\s+clubs|fitness\s+clubs|wellbeing|well-being",
                "business": r"business|management|leadership|non-?tech\w*"}


def _club_list(message: str) -> list[tuple]:
    """The clubs a message can mean. "robotics" or "agriculture" alone is a programme, so a department club counts only
    beside the word club or by its own name."""
    named = _CLUBS.search(message or "") or _DEPARTMENT_CLUB_NAMES.search(message or "")
    return CLUBS + DEPARTMENT_CLUBS if named else CLUBS


def department_club_line(club: tuple) -> str:
    name = f"the **{club[1]}**" if club[1].endswith("Club") else f"**{club[1]}**"
    return f"SR University has {name}. It is {club[3][0].lower()}{club[3][1:]}"


def find_club(message: str) -> tuple | None:
    low = " " + re.sub(r"[^a-z0-9&+\- ]+", " ", (message or "").lower()) + " "
    best, best_len = None, 0
    for club in _club_list(message):
        for alias in [club[1].lower()] + [a.strip() for a in club[2].split(",")]:
            if alias and re.search(rf"(?<![a-z]){re.escape(alias)}(?![a-z])", low) and len(alias) > best_len:
                best, best_len = club, len(alias)
    return best


def find_clubs(message: str) -> list[tuple]:
    """Every club the message names ("coding and startups" -> Coding Club, Startup & Innovation Club), in order."""
    low = " " + re.sub(r"[^a-z0-9&+\- ]+", " ", (message or "").lower()) + " "
    found = []
    for club in _club_list(message):
        hits = [m.start() for alias in [club[1].lower()] + [a.strip() for a in club[2].split(",")] if alias
                for m in [re.search(rf"(?<![a-z]){re.escape(alias)}(?![a-z])", low)] if m]
        if hits:
            found.append((min(hits), club))
    return [c for _, c in sorted(found, key=lambda x: x[0])]


def club_group(message: str) -> str | None:
    for key, words in _GROUP_WORDS.items():
        if re.search(rf"\b(?:{words})", message or "", re.I) and re.search(r"\bclubs?\b", message or "", re.I):
            return key
    return None


def _unknown_club(message: str) -> str | None:
    """'robotics club' / 'club for chess' when no such club is on the list: the word the student used."""
    m = re.search(r"\b([a-z][a-z\- ]{2,24}?)\s+club\b", (message or "").lower()) or \
        re.search(r"\bclubs?\s+(?:for|of|on|about)\s+([a-z][a-z\- ]{2,24})", (message or "").lower())
    if not m:
        return None
    if re.search(r"\b(?:start|create|form|open|make|found|join|register|sign\s+up)\b.{0,20}\bclubs?\b",
                 (message or "").lower()):
        return None        # "can I start my own club?" asks how clubs work, not about a club called that (v4.15.1)
    word = re.sub(r"^(?:is|are|there|a|an|the|any|do|does|you|have|sru|in|at|of|which|what|good|best|"
                  r"tell|me|about|join|some|\s)+", "", m.group(1)).strip()
    if not word or word in ("student", "students", "college", "university", "campus", "all", "many", "how",
                            "list", "other", "more", "different", "kind", "kinds", "type", "types"):
        return None
    return word


@dataclass
class Answer:
    text: str
    chips: list[str] = field(default_factory=list)
    event_ids: list[str] = field(default_factory=list)
    video_ids: list[str] = field(default_factory=list)
    video_query: str = ""          # show official videos on this topic, picked at random (see video_service)
    options: bool = True           # the chips answer the question the reply asks
    facts: str = ""                # what the model writes from, when it is not the text itself (Phase 3)
    note: str = ""                 # how to write it


def events() -> list[dict]:
    """The enabled events, in the admin panel's order."""
    return [e for e in (app_settings.get("event_highlights") or []) if e.get("enabled", True)]


def _names(event: dict) -> list[str]:
    words = [w.strip().lower() for w in (event.get("keywords") or "").split(",") if len(w.strip()) > 2]
    head = re.split(r"\s+[–—-]\s+", event.get("title") or "")[0].strip().lower()
    return [n for n in [head, *words] if n]


def find_event(message: str) -> dict | None:
    """The event named in the message (by its title or other names), or None."""
    low = " " + re.sub(r"[^a-z0-9' ]+", " ", (message or "").lower()) + " "
    best, best_len = None, 0
    for e in events():
        for name in _names(e):
            if re.search(rf"(?<![a-z]){re.escape(name)}(?![a-z])", low) and len(name) > best_len:
                best, best_len = e, len(name)
    return best


_HOBBY = re.compile(
    r"\b(?:i|we)\s*(?:'?m|am|are)?\s*(?:really\s+|so\s+|very\s+)?(?:love|like|enjoy|into|interested\s+in|passionate\s+"
    r"about|crazy\s+about|fond\s+of|a\s+fan\s+of|good\s+at)\b|\bmy\s+(?:hobby|hobbies|passion|interests?)\b", re.I)
_STUDY_WORDS = re.compile(
    r"\b(?:course|courses|programmes?|programs?|degree|major|speciali[sz]ation|branch|study|studies|pursue|career|"
    r"jobs?|b\.?\s?tech|m\.?\s?tech|mba|bba|bca|mca|b\.?\s?sc|m\.?\s?sc|b\.?\s?com|b\.?\s?des)\b", re.I)


def topic(message: str, waiting: bool = False) -> str | None:
    """What the message asks about, or None. `waiting`: a step of a workflow waits for an answer, so a bare
    word ("sports", "yes") is that answer, not a question about campus life."""
    text = (message or "").strip()
    if not text or len(text) > 300:
        return None
    if waiting and not _QUESTIONISH.search(text) and len(text.split()) <= 2 and not find_event(text):
        return None                       # a bare word ("sports", "yes") answers the step that is waiting
    if _OTHER_TOPIC.search(text) or _WORLD.search(text):
        return None
    event = find_event(text)
    if event:
        return "event:" + event["id"]
    if _HOSTEL_LIFE.search(text):
        return "hostel_life"
    if _FOOD.search(text):
        return "food"
    if _CLUBS.search(text) or (find_club(text) and re.search(r"\bclub", text, re.I)):
        return "clubs"
    # v4.15.1 (real-Gemini test): "is there a music band?" -> the Sangeetam club, not the model's guess
    # ...but never for a programme ("is there mba in hr") or a placement question ("any student got google?")
    if find_club(text) and re.search(r"^\W*(?:is\s+there|are\s+there|do\s+you\s+have|does\s+sru\s+have|any)\b", text, re.I) \
            and not re.search(r"\b(?:course|programme|program|degree|speciali[sz]ation|b\.?\s?tech|m\.?\s?tech|mba|bba|"
                              r"bca|mca|b\.?\s?sc|m\.?\s?sc|b\.?\s?com|b\.?\s?des|fees?|got|placed|placements?|jobs?|"
                              r"offers?|hired|hiring|package|recruit\w*|internships?)\b", text, re.I):
        return "clubs"
    # 16 Dec 2026 (owner: "understand, don't answer blindly"): a hobby the student shares, asked as a question ("I
    # love dancing, is there anything for me?") is about the club for it, unless they mean a course or a career.
    if find_club(text) and _QUESTIONISH.search(text) and _HOBBY.search(text) and not _STUDY_WORDS.search(text):
        return "clubs"
    if _EVENTS.search(text):
        return "events"
    if _SPORTS.search(text):
        return "sports"
    if _CAMPUS_LIFE.search(text):
        return "campus_life"
    if _WELLNESS.search(text) and not re.search(r"\b(counsell?or|talk|connect|speak|call)\b", text, re.I):
        return "wellness"
    return None


# ---- Clubs and events that build curiosity (Phase 3 of docs/101, 15 Dec 2026, owner) -----------------------------
# Not the whole list at once: a few clubs or events that fit the student, the total, and an invitation to discover the
# rest when they join. With AI answers on, the model picks from the full official list (so it can fit what the student
# said); without it, the picks come from the student's programme, else the admin's featured clubs.
_ALL_CLUBS = re.compile(r"\b(?:all|every|full|complete|whole|entire)\b.{0,20}\bclubs?\b|\bclubs?\s+list\b|"
                        r"\blist\s+(?:of\s+)?(?:all\s+)?(?:the\s+)?clubs\b|\ball\s+39\b", re.I)
# the clubs a programme's students most often look for first (a starting point; the model picks from the whole list)
_PROGRAMME_GROUP = (
    (r"\b(?:b\s?tech|m\s?tech|bca|mca|computer|cse|aiml|ai|data|cyber|ece|eee|robotics|engineering|it)\b", "tech"),
    (r"\b(?:bba|mba|b\s?com|commerce|management|business|finance|marketing)\b", "business"),
    (r"\b(?:b\s?des|design|fashion|media|arts?|journalism)\b", "culture"),
)
_GROUP_PICKS = {
    "tech": ("Google Developers Club", "AI & ML Club", "Hackathon Club", "Sangeetam Club"),
    "business": ("Startup & Innovation Club", "Finance Club", "Marketing Club", "Dance Club"),
    "culture": ("Designing and Branding Club", "Photopedia Club", "Drama Club", "Startup & Innovation Club"),
}
# The official total (sru.edu.in/clubs-organisations, handbook 15 and 19). CLUBS names 38 of them; never count the
# list for the total shown to students.
CLUBS_TOTAL = 39
_DEFAULT_FEATURED = ("Google Developers Club", "AI & ML Club", "Startup & Innovation Club", "Sangeetam Club")
_GROUP_CHIPS = {"tech": "Tech clubs", "culture": "Culture & creativity clubs", "sports": "Sports & wellbeing clubs",
                "business": "Business & leadership clubs"}


def interest_group(interest: str | None) -> str | None:
    """The club group that fits a programme (key or name), if any."""
    low = re.sub(r"[_\-.]+", " ", str(interest or "")).lower()
    return next((g for pat, g in _PROGRAMME_GROUP if re.search(pat, low)), None)


def featured_clubs(interest: str | None = None, limit: int = 4) -> list[tuple]:
    """3-4 clubs to highlight: by the student's programme, else the admin's featured clubs, else a mixed default."""
    by_name = {c[1]: c for c in CLUBS}
    group = interest_group(interest)
    names = list(_GROUP_PICKS[group]) if group else \
        [n for n in (app_settings.get("featured_clubs") or []) if n in by_name] or list(_DEFAULT_FEATURED)
    return [by_name[n] for n in names if n in by_name][:limit]


def _club_chips(interest: str | None = None) -> list[str]:
    group = interest_group(interest)
    order = [group] if group else []
    order += [g for g in ("tech", "culture", "sports", "business") if g not in order]
    return [_GROUP_CHIPS[g] for g in order[:3]] + ["All 39 clubs"]


def clubs_teaser(interest: str | None = None) -> str:
    picks = featured_clubs(interest)
    rows = "\n".join(f"• **{c[1]}:** {c[3]}" for c in picks)
    rest = CLUBS_TOTAL - len(picks)
    kinds = [c.replace(" clubs", "").replace(" & creativity", "").replace(" & wellbeing", "").replace(
        " & leadership", "").lower() for c in _club_chips(interest)[:3]]
    return (f"SR University has **{CLUBS_TOTAL} student clubs**. A few you might enjoy:\n\n{rows}\n\n"
            f"…and {rest} more across tech, culture, sports and business, for you to discover when you join. "
            "See you on campus soon!\n\n"
            f"Which would you like to explore: {kinds[0]}, {kinds[1]} or {kinds[2]} clubs, or all {CLUBS_TOTAL}?")


def clubs_facts(lead: str = "") -> str:
    """Every official club, for the model to pick from."""
    lines = [f"- {c[1]} ({CLUB_GROUPS[c[0]]}): {c[3]}" for c in CLUBS]
    own = [f"- {c[1]}: {c[3]}" for c in DEPARTMENT_CLUBS]
    return ((lead.strip() + "\n\n") if lead.strip() else "") + \
        f"SR University has {CLUBS_TOTAL} official student clubs; these are the ones listed:\n" + "\n".join(lines) + \
        f"\nDepartment clubs, besides the {CLUBS_TOTAL}:\n" + "\n".join(own)


def clubs_note(picks: list[str]) -> str:
    """The model's instruction for a general clubs question: the same 3-4 clubs the fixed answer highlights (the
    student's programme group, else the admin's featured clubs), so the admin's choice holds with the model on too."""
    return ("Highlight these clubs, in this order, one short line each in the facts' words: " + ", ".join(picks)
            + f". Then say there are {CLUBS_TOTAL} clubs in all and the rest are theirs to discover when they join "
              "(warm and brief, e.g. see you on campus soon). Never list all of them. End with ONE question offering "
              "club kinds or the full list.")


NAMED_CLUBS_NOTE = ("Describe each club named here in one short line in the facts' words, then say they are among "
                    f"SR University's {CLUBS_TOTAL} clubs and the rest are theirs to discover when they join (warm and "
                    f"brief, e.g. see you on campus soon). End by asking if they'd like to see all {CLUBS_TOTAL} clubs.")

EVENTS_NOTE = ("Highlight only 3-4 of these events, the ones that best fit what you know about this student; give "
               "each one short line with its date as written. Then say there are 50+ events a year and the rest are "
               "theirs to enjoy when they join (warm and brief). End with ONE question asking which event they'd like "
               "to know more about.")


def events_facts() -> str:
    lines = []
    for e in events():
        when = _when(e)
        lines.append(f"- {e['title']}" + (f" ({when})" if when else "") + (f": {e['summary']}" if e.get("summary") else ""))
    return "SR University holds 50+ events every year. The events:\n" + "\n".join(lines)


# ---- the verified texts ------------------------------------------------------------------------------------
_CLUBS_TEXT = (
    "SR University has **39 student clubs**, technical and cultural:\n\n"
    "• **Tech:** Google Developers, AWS, Azure Developer, AI & ML, Data Science, Cloud & DevOps, Coding, Cyber "
    "Security, GitHub, GeeksforGeeks, Hackathon, IEEE, ACM and CSI\n"
    "• **Culture & creativity:** Dance, Drama, Sangeetam (music), Fashion, Photopedia, Designing & Branding and "
    "E-Gaming\n"
    "• **Sports & wellbeing:** Sports, Yoga, Martial Arts, Adventure and Gardening\n"
    "• **Business & leadership:** Startup & Innovation, Finance, Marketing, HR, Business Analytics, LMCC "
    "(communication) and International Student Affairs\n\n"
    "Some departments also have their own clubs: SAE Collegiate and Robotics (Mechanical), ElectrAIfy (EEE), Byte "
    "Optimizers (ECE) and AGRIGYAN (Agriculture).\n\n"
    "Which kind of club interests you?")
def _sports_text() -> str:
    """The sports overview. The sports list and the two locations are SRU's own words (campus_facts)."""
    facilities = campus_facts.sports_sentence() or (
        "SRU has indoor and outdoor courts and grounds for basketball, cricket, football, badminton, tennis and more.")
    return ("Sports at SR University:\n\n" + facilities + "\n\n"
            "• **Fitness:** an Olympic-standard gym and fitness centres\n"
            "• **Competitions:** the Annual Sports Day and annual inter-university tournaments\n"
            "• **Clubs:** the Sports, Yoga, Martial Arts and Adventure clubs\n\n"
            "Would you like to know about the clubs or the other events on campus?")
def _food_text() -> str:
    """The food overview; the canteen and midnight lines are SRU's update of 22 Dec 2026 (campus_facts)."""
    canteen, late = campus_facts.canteen(), campus_facts.late_night()
    return ("Food at SR University:\n\n"
            "• **Dining hall:** a 4,000-seat dining hall serving **4 meals a day**, "
            "vegetarian and non-vegetarian\n"
            "• **Mess timings:** Breakfast 7:30–8:30 AM · Lunch 12:00–2:00 PM · Snacks 5:00–6:00 PM · Dinner "
            "7:30–8:30 PM\n"
            + (f"• {canteen}\n" if canteen else "")
            + "• **Beyond the mess:** the Central Cafeteria (8:30 AM–6:00 PM) and the Tasty Treat, Meet and Eat and "
            "Bharat Foods kiosks (9:00 AM–7:00 PM)\n"
            + (f"• {late}\n" if late else "")
            + "• Meals are included in the hostel fee.\n\n"
            "Would you like to know about hostel life or the hostel fees?")
def _hostel_life_text() -> str:
    late = campus_facts.late_night()                    # SRU, 22 Dec 2026: canteen food to the doorstep till midnight
    return ("Hostel life at SR University:\n\n"
            "• **Rooms:** AC and non-AC options with study desks and high-speed internet, with "
            "separate hostels for boys and girls\n"
            "• **Food:** 4 meals a day in the 4,000-seat dining hall\n"
            + (f"• {late}\n" if late else "")
            + "• **Everyday comforts:** laundry and housekeeping, RO drinking water on every floor, hot water 7–9 AM and "
            "7–9 PM, 24x7 Wi-Fi and power backup\n"
            "• **Safety:** 24/7 surveillance and wardens; first-year students are back in the hostel by 8:30 PM\n"
            "• **Fun:** recreational spaces and **Lumina – Hostel Night**, the hostellers' own annual celebration\n\n"
            "Would you like the hostel fees or the mess timings?")
_WELLNESS_TEXT = (
    "Health and support at SR University:\n\n"
    "• **Medical:** 24/7 medical and emergency support, with hospital tie-ups\n"
    "• **Counselling:** professional counsellors for stress and anxiety, peer support and student helplines\n"
    "• **Career guidance:** resume workshops and mock interviews\n\n"
    "Would you like to know about hostel life or campus life?")


def _when(e: dict, today: date | None = None) -> str:
    """The event's date as the admin wrote it; 'last held' when that date (e.g. '9 October 2026') has passed."""
    when = (e.get("when") or "").strip()
    m = re.match(r"(\d{1,2}\s+[A-Za-z]+\s+\d{4})", when)
    if m:
        try:
            day = datetime.strptime(m.group(1), "%d %B %Y").date()
            if day < (today or date.today()):
                return "last held " + when
        except ValueError:
            pass
    return when


def _event_line(e: dict) -> str:
    when = _when(e)
    return f"• **{e['title']}**" + (f" · {when}" if when else "")


def _events_text() -> tuple[str, list[str]]:
    evs = events()
    if not evs:
        return ("SR University holds **50+ events every year**, cultural, technical and sports. Would you like to "
                "know about campus life or the clubs?", [])
    top = evs[:4]
    lines = [_event_line(e) for e in top]
    rest = [_short(e) for e in evs[4:7]]
    more = (f"\n\n…plus {', '.join(rest)} and more, all yours to enjoy when you join. See you on campus soon!"
            if rest else "\n\nThey're all yours to enjoy when you join. See you on campus soon!")
    return ("SR University holds **50+ events every year**. A few highlights:\n\n" + "\n".join(lines) + more
            + "\n\nWhich event would you like to know more about?", [e["id"] for e in evs])


def _short(e: dict) -> str:
    return re.split(r"\s+[–—-]\s+", e["title"])[0]


_EVALUATIVE = re.compile(r"\b(good|bad|nice|great|ok|okay|fine|quality|tasty|hygien\w*|clean|worth|boring|fun|"
                         r"enjoy\w*|like|best|worst|decent|safe)\b|\bhow\s+(?:is|are|was)\b", re.I)
_LEADS = {
    "food": "SR University describes its hostel meals as healthy, hygienic and nutritious. Taste is personal, so do try "
            "the food when you visit the campus.\n\n",
    "hostel_life": "The hostels have 24-hour security, CCTV and biometric entry.\n\n",
    "campus_life": "That depends on what you enjoy. ",
}


def answer(key: str, message: str = "", interest: str | None = None) -> Answer:
    """`interest`: the student's programme (key or name), used to pick the clubs to highlight."""
    ans = _answer(key, message, interest)
    lead = _LEADS.get(key) if _EVALUATIVE.search(message or "") else None
    if lead and key == "campus_life" and not re.search(r"\bboring\b", message or "", re.I):
        lead = None
    if lead:
        ans.text = lead + ans.text
    return ans


def _answer(key: str, message: str = "", interest: str | None = None) -> Answer:
    evs = {e["id"]: e for e in events()}
    if key.startswith("event:"):
        e = evs.get(key[6:])
        if not e:
            text, ids = _events_text()
            return Answer(text, [_short(x) for x in events()[:3]], ids)
        w = _when(e)
        when = f"\n\n**{'Last held' if w.startswith('last held') else 'When'}:** {w.removeprefix('last held ')}" \
            if w else ""
        more = EVENT_DETAILS.get(e["id"])
        about = (e.get("summary") or "") + (f"\n\n{_bullets(more)}" if more else "")
        text = (f"**{e['title']}**\n\n{about}{when}\n\n"
                "Would you like to see the other events at SRU?")
        # the event's photo card carries its "Watch video" link: no second video card
        return Answer(text, ["Yes, show other events", "Hostel life", "Clubs at SRU"], [e["id"]], options=True)
    if key == "events":
        text, ids = _events_text()
        return Answer(text, [_short(x) for x in events()[:3]], ids,
                      facts=events_facts() if events() else "", note=EVENTS_NOTE if events() else "")
    if key == "clubs":
        club = find_club(message)
        several = find_clubs(message) if not club_group(message) else []
        if len(several) >= 2:                       # "I like coding and startups": each club that fits
            rows = "\n".join(f"• **{c[1]}:** {c[3]}" for c in several[:4])
            own = any(c[0] == "department" for c in several[:4])          # not among the 39 on the official page
            more = f"There are also {CLUBS_TOTAL} clubs" if own else f"…and more among SR University's {CLUBS_TOTAL} clubs,"
            text = (f"These clubs match what you're looking for:\n\n{rows}\n\n{more} for you to discover when you join. "
                    "See you on campus soon!\n\n"
                    f"Would you like to see all {CLUBS_TOTAL} clubs?")
            note = NAMED_CLUBS_NOTE.replace(f"they are among SR University's {CLUBS_TOTAL} clubs",
                                            f"SR University also has {CLUBS_TOTAL} clubs") if own else NAMED_CLUBS_NOTE
            return Answer(text, ["Yes, show all clubs", "Events at SRU"], [], options=True, note=note)
        if club and club[0] == "department" and not club_group(message):
            return Answer(f"Yes, {department_club_line(club)}\n\n"
                          f"There are also {CLUBS_TOTAL} clubs across tech, culture, sports and business for you to "
                          "discover when you join. See you on campus soon!\n\n"
                          f"Would you like to see all {CLUBS_TOTAL} clubs?",
                          ["Yes, show all clubs", "Events at SRU"], [], options=True)
        if club and not club_group(message):
            same = [c[1] for c in CLUBS if c[0] == club[0] and c[1] != club[1]][:4]
            more = CLUB_DETAILS.get(club[1])
            about = f"{club[3]}\n\n{_bullets(more)}" if more else club[3]
            # 16 Dec 2026 (owner: "you have to give: you can also enjoy..."): an invitation, not a bare list
            text = (f"Yes, SR University has the **{club[1]}**. {about}\n\n"
                    f"You can also enjoy the other {CLUB_GROUPS[club[0]].lower()}, like {', '.join(same)}, and "
                    f"discover the rest of the {CLUBS_TOTAL} clubs when you join. See you on campus soon!\n\n"
                    f"Would you like to see all {CLUBS_TOTAL} clubs?")
            return Answer(text, ["Yes, show all clubs", "Events at SRU"], [], options=True)
        group = club_group(message)
        if group:
            rows = "\n".join(f"• **{c[1]}:** {c[3]}" for c in CLUBS if c[0] == group)
            others = [v for k, v in CLUB_GROUPS.items() if k != group]
            return Answer(f"{CLUB_GROUPS[group]} at SR University:\n\n{rows}\n\nWould you like to see the "
                          f"{others[0].lower()} or the {others[1].lower()}?", others[:2], [])
        unknown = _unknown_club(message)
        lead = (f"We can’t confirm whether SR University has a **{unknown.title()}** club yet. " if unknown else "")
        if re.search(r"\b(?:start|create|form|found)\b.{0,20}\b(?:own|new|a)\b.{0,10}\bclubs?\b", (message or "").lower()):
            lead = ("I can’t confirm the process for starting a new club yet. The Student Affairs team "
                    "can tell you once you join. ")
        elif re.search(r"\b(?:join|register|sign\s+up|apply)\b.{0,20}\bclubs?\b", (message or "").lower()):
            lead = "Yes, students can join SR University's clubs. "
        if _ALL_CLUBS.search(message or ""):           # "show all clubs": the full list, grouped
            return Answer(lead + _CLUBS_TEXT, ["Tech clubs", "Culture & creativity clubs", "Sports & wellbeing clubs"],
                          [], video_query="")
        return Answer(lead + clubs_teaser(interest), _club_chips(interest), [], video_query="",
                      facts=clubs_facts(lead), note=clubs_note([c[1] for c in featured_clubs(interest)]))
    if key == "sports":
        ids = [i for i in ("sports_day",) if i in evs]
        low = (message or "").lower()
        # The 12 sports SRU lists (fact.campus.sports, 22 Dec 2026) are never called "not listed".
        names = campus_facts.sports() or ["Basketball", "Cricket", "Football", "Badminton", "Table Tennis",
                                          "Volleyball", "Kabaddi", "Chess", "Carrom", "Tennis"]
        spoken = re.sub(r"kho\s?kho", "kho-kho", re.sub(r"throw\s+ball", "throwball", low))
        listed = [n for n in names if n != "Tennis" and n.lower().rstrip("s") in spoken]
        if "Tennis" in names and "tennis" in spoken and "table tennis" not in spoken:
            listed.append("Tennis")
        facilities = campus_facts.sports_sentence() or (
            "The sports complex has indoor and outdoor facilities for basketball, cricket, football, badminton, "
            "tennis and more.")
        unlisted = [x for x in ("swimming", "hockey", "squash", "athletics", "skating", "archery") if x in low]
        if re.search(r"\bgym|gymnasium|fitness|workout", low):
            return Answer("Yes. SR University has an **Olympic-standard gym** and fitness centres"
                          + (f", **{gym}**." if (gym := campus_facts.gym_location()) else ".") + "\n\n"
                          "Would you like to know about the Sports or Yoga clubs?", ["Sports clubs", "Events at SRU"], [])
        if listed:
            return Answer(f"Yes. **{campus_facts.listed(listed)}** {'is' if len(listed) == 1 else 'are'} available at SR "
                          f"University. {facilities} "
                          "Students also play in the annual inter-university tournaments.\n\n"
                          "Would you like to know about the Annual Sports Day or the sports clubs?",
                          ["Annual Sports Day", "Sports clubs"], ids)
        if unlisted:
            names = " / ".join(unlisted)
            return Answer(f"We can’t confirm whether SR University has facilities for **{names.title()}** yet. "
                          f"{facilities}\n\nWould you like to know about the sports clubs?",
                          ["Sports clubs", "Talk to a counsellor"], [])
        return Answer(_sports_text(), ["Clubs at SRU", "Events at SRU"], ids)
    if key == "food":
        low = (message or "").lower()
        if re.search(r"timing|\btime\b|when\s+is|what\s+time|breakfast|lunch|dinner|snacks", low) \
                and not re.search(r"\b(?:good|quality|tasty|how\s+is)\b", low):
            return Answer("Mess timings at SR University:\n\n• **Breakfast:** 7:30–8:30 AM\n• **Lunch:** 12:00–2:00 PM\n"
                          "• **Snacks:** 5:00–6:00 PM\n• **Dinner:** 7:30–8:30 PM\n\nBetween meals, the Central Cafeteria "
                          "is open 8:30 AM–6:00 PM and the food kiosks 9:00 AM–7:00 PM. Would you like to know about hostel "
                          "life?", ["Hostel life", "Hostel fees"], [])
        canteen, late = campus_facts.canteen(), campus_facts.late_night()
        if late and re.search(r"midnight|late[\s-]night|at\s+night|night\s+(?:food|snacks?|canteen)|cravings?|"
                              r"hungry|order\s+food|food\s+delivery|deliver\w*", low):
            return Answer(late + "\n\n" + (canteen + "\n\n" if canteen else "") + "Would you like the mess timings?",
                          ["Mess timings", "Hostel life"], [])
        if re.search(r"non-?\s?veg|chicken|egg|biryani|vegetarian|\bveg\b", low):
            return Answer("Yes. The dining hall serves **vegetarian and non-vegetarian** food, with 4 meals a day." + (f" {canteen}" if canteen else
                          " The cafeteria and kiosks serve snacks.") + "\n\nWould you like "
                          "the mess timings?", ["Mess timings", "Hostel life"], [], ["rpRekBrnGYs"])
        if re.search(r"north\s+indian|south\s+indian|roti|chapati", low):
            return Answer("Yes. Breakfast includes **South and North Indian** items with tea, coffee or milk (hostel "
                          "handbook), and the dining hall serves 4 meals a day, vegetarian and non-vegetarian, with the "
                          "Central Cafeteria and food kiosks for snacks.\n\nWould you like the mess timings?",
                          ["Mess timings", "Hostel life"], [], ["rpRekBrnGYs"])
        specific = re.search(r"\b(spicy|jain|halal|vegan|gluten|diabetic|allerg\w*|special\s+diet|eat\s+outside|outside\s+food|"
                             r"order\s+food|swiggy|zomato|cook\w*|mess\s+(?:charges?|fees?|bill)|separate)\b", low)
        if specific:
            word = specific.group(1)
            if re.match(r"mess|separate", word):
                return Answer("Meals are **included in the hostel fee**: 4 meals a day in the 4,000-seat dining hall, "
                              "vegetarian and non-vegetarian. The Central Cafeteria and kiosks (paid as you go) are there "
                              "for snacks.\n\nWould you like the hostel fees?", ["Hostel fees", "Mess timings"], [])
            phrase = {"spicy": "how spicy the food is", "eat outside": "eating outside food", "outside food":
                      "outside food", "order food": "ordering food in", "swiggy": "ordering food in (Swiggy)",
                      "zomato": "ordering food in (Zomato)", "cook": "cooking in the hostel", "cooking":
                      "cooking in the hostel", "special diet": "special diets"}.get(word, f"{word.capitalize()} food")
            if late and word in {"swiggy", "zomato"}:
                return Answer(f"I can’t confirm the hostel policy on {phrase} yet. {late}\n\nWould you like the mess "
                              "timings?", ["Mess timings", "Talk to a counsellor"], [])
            return Answer(f"I can’t confirm the hostel policy on {phrase} yet. "
                          "Residents get 4 meals a day in the 4,000-seat dining hall, "
                          "vegetarian and non-vegetarian, plus the Central Cafeteria (8:30 AM–6:00 PM) "
                          "and food kiosks (9:00 AM–7:00 PM).\n\nWould you like the mess timings?",
                          ["Mess timings", "Talk to a counsellor"], [])
        if re.search(r"canteen|cafeteria|cafe|kiosk|food\s+court|snack", low):
            return Answer("Yes. " + (canteen + " " if canteen else "") + "Besides the 4,000-seat dining hall, SR "
                          "University has the **Central Cafeteria** (8:30 AM–6:00 PM) and the **Tasty Treat, Meet and "
                          "Eat and Bharat Foods** kiosks (9:00 AM–7:00 PM)." + (f"\n\n{late}" if late else "") + "\n\n"
                          "Would you like the mess timings?", ["Mess timings", "Hostel life"], [])
        return Answer(_food_text(), ["Hostel life", "Hostel fees"], [], ["rpRekBrnGYs"], video_query="hostel food")
    if key == "hostel_life":
        ids = [i for i in ("lumina",) if i in evs]
        return Answer(_hostel_life_text(), ["Hostel fees", "Mess timings"], ids, video_query="hostel life")
    if key == "wellness":
        return Answer(_WELLNESS_TEXT, ["Hostel life", "Campus life"], [], [], video_query="")
    # campus life
    ev_names = ", ".join(_short(e) for e in events()[:4]) or "cultural, technical and sports events"
    text = (f"SRU’s green campus in Warangal spans **170+ acres**. Students can choose from "
            f"**{CLUBS_TOTAL} clubs**, including Coding, Dance and Sangeetam.\n\n"
            f"- **Events** include {ev_names}. SRU hosts **50+ events a year**.\n"
            "- You can play cricket or badminton, try table tennis or use the gym.\n"
            "- Hostels offer Wi-Fi, study desks and four meals a day.\n\n"
            "What would you like to discover when you join?")
    return Answer(text, ["Events", "Clubs", "Hostel life", "Sports"], list(evs)[:6])


_RECAPS = {
    "food": ("In short: 4 meals a day in the 4,000-seat dining hall, vegetarian and non-vegetarian, plus the "
             "canteen, the cafeteria and food kiosks. Would you like the mess timings or the hostel fees?",
             ["Mess timings", "Hostel fees"]),
    "hostel_life": ("In short: comfortable AC / non-AC rooms, 4 meals a day, laundry, Wi-Fi, 24/7 security and "
                    "Lumina, the hostellers' own Hostel Night. Would you like the hostel fees or the room options?",
                    ["Hostel fees", "Room options"]),
    "events": ("SRU has 50+ events a year; the highlights are in the cards above. Which one would you like to know "
               "about?", []),
    "clubs": ("There are 39 clubs, tech, cultural, sports and business. Tell me what you enjoy and I'll point you to "
              "the right club.", ["Tech clubs", "Culture & creativity clubs", "Sports & wellbeing clubs"]),
    "sports": ("In short: an indoor and outdoor sports complex, an Olympic-standard gym, the Annual Sports Day and "
               "sports clubs. Would you like to know about the clubs or the events?", ["Clubs at SRU", "Events at SRU"]),
    "campus_life": ("In short: 50+ events, 39 clubs, sports, the SRiX incubator and a green 170+ acre campus. What "
                    "would you like to explore: events, clubs, hostel life or sports?",
                    ["Events", "Clubs", "Hostel life", "Sports"]),
    "wellness": ("In short: 24/7 medical help with hospital tie-ups, counsellors and career guidance. Would you like "
                 "to know about hostel life?", ["Hostel life"]),
}


def recap(key: str, full: "Answer", message: str = "") -> "Answer":
    """The same topic asked again in one conversation: a short recap instead of the same block (a specific question,
    e.g. the mess timings or a cricket ground, keeps its own answer)."""
    if key in ("food", "sports") and full.text not in (_food_text(), _sports_text()):
        return full
    if key == "clubs" and (find_club(message) or club_group(message) or _unknown_club(message)
                           or _ALL_CLUBS.search(message or "")):
        return full                                      # a specific club or group is a new question
    text, chips = _RECAPS.get(key, (None, None))
    if not text:
        return full
    if key == "events":
        names = ", ".join(_short(e) for e in events()[:4])
        text = f"SRU has 50+ events a year, like {names}. Which one would you like to know about?"
        chips = [_short(e) for e in events()[:3]]
    return Answer(text, chips or full.chips, [], [], "", options=True)


def event_cards(ids: list[str]) -> dict | None:
    """The photo-card carousel for these events (in this order), or None."""
    evs = {e["id"]: e for e in events()}
    items = []
    for i in ids:
        e = evs.get(i)
        if not e:
            continue
        vid = e.get("video_id") or ""
        items.append({"id": e["id"], "title": e["title"], "when": e.get("when") or "",
                      "summary": e.get("summary") or "", "image_url": e.get("image_url") or "",
                      "video_url": f"https://www.youtube.com/watch?v={vid}" if vid else ""})
    if not items:
        return None
    return {"type": "event_highlights", "title": "Events at SRU", "items": items[:10]}
