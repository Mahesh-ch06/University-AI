"""Generic, grounded programme & specialisation comparison helpers (pure Python, zero invented facts).

Resolves any pair of SR University programmes or specialisations from student queries (e.g. "compare
cse aiml and cse robotics", "ece vlsi vs data science", "mba vs mba agri") and supplies verified
profiles strictly from the 2027-28 fee policy and official handbook curriculum/lab documents.
"""
from __future__ import annotations

import re

from . import fees

_COMPARE_INTENT_RE = re.compile(
    r"\b(?:vs\.?|v/s|versus|compare|comparison|difference\s+between|diff(?:erence)?|which\s+is\s+better)\b",
    re.IGNORECASE,
)

# Multi-word track/branch names containing "and"/"&" that must NOT be split at "and"
_COMPOUND_AND_PATTERNS = (
    re.compile(r"\b(?:ai|artificial\s+intelligence)\s+(?:and|&)\s+(?:ml|machine\s+learning)\b", re.I),
    re.compile(r"\b(?:ai|artificial\s+intelligence)\s+(?:and|&)\s+robotics\b", re.I),
    re.compile(r"\brobotics\s+(?:and|&)\s+automation\b", re.I),
    re.compile(r"\belectronics\s+(?:and|&)\s+communication(?:\s+engineering)?\b", re.I),
    re.compile(r"\belectrical\s+(?:and|&)\s+electronics(?:\s+engineering)?\b", re.I),
    re.compile(r"\bcomputer\s+science\s+(?:and|&)\s+engineering\b", re.I),
    re.compile(r"\bconstruction\s+technology\s+(?:and|&)\s+management\b", re.I),
    re.compile(r"\bmathematics\s+(?:and|&)\s+(?:ai|artificial\s+intelligence)\b", re.I),
    re.compile(r"\bhospitality\s+(?:and|&)\s+event\s+management\b", re.I),
    re.compile(r"\bgenetics\s+(?:and|&)\s+plant\s+breeding\b", re.I),
    re.compile(r"\bscience\s+(?:and|&)\s+technology\b", re.I),
)

_LEAD_NOISE_RE = re.compile(
    r"^\s*(?:can\s+you\s+|please\s+|could\s+you\s+)?(?:tell\s+me\s+(?:the\s+)?)?"
    r"(?:compare|comparison\s+(?:of|between)|difference\s+between|diff\s+between|which\s+is\s+better(?:\s+between)?)\s+",
    re.I,
)
_EDGE_NOISE_RE = re.compile(
    r"\b(?:fees?|fess|tuition|cost|price|charge\w*|eligibility|eligible|placements?|packages?|"
    r"syllabus|curriculum|subjects?|courses?|programmes?|programs?|branch(?:es)?|speciali[sz]ations?|"
    r"careers?|jobs?|scope|salary|at\s+sru|in\s+sru|at\s+sr\s+university|in\s+sr\s+university|please|details?)\b",
    re.I,
)

# Degree prefix patterns for isolating UG vs PG / specific degree scope per comparison clause
_DEGREE_WORD_RE = re.compile(
    r"\b(?:b\s?tech|m\s?tech|b\s?sc|m\s?sc|b\s?com|b\s?des|bba|mba|bca|mca|phd|ph\.d)\b",
    re.I,
)

# Unified specialization matchers covering fee_policy_2027_28.json + handbook tracks
_SPEC_MATCHERS: dict[str, tuple[tuple[str, ...], str]] = {
    "AIML": (
        ("btech_cse", "btech_ece", "mtech"),
        r"\b(?:aiml|ai\s*&?\s*ml|ai\s+and\s+ml|ai/ml|machine\s+learning|artificial\s+intelligence\s*(?:&|and)?\s*machine\s+learning)\b",
    ),
    "Data Science": (
        ("btech_cse", "mtech"),
        r"\b(?:data\s+science|datascience|ds)\b",
    ),
    "Cyber Security": (
        ("btech_cse",),
        r"\b(?:cyber\s*security|cybersecurity|cyber|infosec)\b",
    ),
    "Robotics and Automation": (
        ("btech_cse", "btech_ece", "btech_eee", "btech_mech"),
        r"\brobotics(?:\s*(?:&|and)\s*automation)?\b",
    ),
    "Quantum AI": (
        ("btech_cse",),
        r"\bquantum(?:\s+ai)?\b",
    ),
    "VLSI": (
        ("btech_ece", "mtech"),
        r"\bvlsi(?:\s+(?:embedded\s+systems|design))?\b",
    ),
    "Embedded Systems": (
        ("mtech",),
        r"\bembedded(?:\s+systems?)?\b",
    ),
    "Electronic Design Technology": (
        ("mtech",),
        r"\b(?:electronic\s+design(?:\s+technology)?|edt)\b",
    ),
    "Advanced Manufacturing Systems": (
        ("mtech",),
        r"\badvanced\s+manufacturing\b",
    ),
    "Thermal Engineering": (
        ("mtech",),
        r"\bthermal\b",
    ),
    "Construction Technology & Management": (
        ("mtech",),
        r"\bconstruction(?:\s+tech\w*)?\b",
    ),
    "Power Electronics": (
        ("mtech",),
        r"\bpower\s+electronics\b",
    ),
    "Electric Vehicles": (
        ("btech_eee",),
        r"\b(?:electric(?:al)?\s+vehicles?|ev|electric\s+mobility)\b",
    ),
    "Renewable Energy": (
        ("btech_eee",),
        r"\brenewable\s+energy\b",
    ),
    "Smart Manufacturing": (
        ("btech_mech",),
        r"\bsmart\s+manufacturing\b",
    ),
    "Engineering Physics": (
        ("btech_engg_physics",),
        r"\bengineering\s+physics\b",
    ),
    "Applied Chemistry": (
        ("btech_engg_physics",),
        r"\bapplied\s+chemistry\b",
    ),
    "Finance": (
        ("bba_specialised", "mba"),
        r"\bfinance\b",
    ),
    "Operations": (
        ("bba_specialised", "mba"),
        r"\boperations?\b",
    ),
    "HR": (
        ("bba_specialised", "mba"),
        r"\b(?:hr|human\s+resources?)\b",
    ),
    "Business Analytics": (
        ("bba_specialised", "mba"),
        r"\b(?:business\s+analytics|analytics)\b",
    ),
    "Marketing": (
        ("bba_specialised", "mba"),
        r"\bmarketing\b",
    ),
    "CSE": (
        ("mtech",),
        r"\b(?:cse|computer\s+science)\b",
    ),
    "Computer Science": (
        ("msc",),
        r"\b(?:computer\s+science|cs)\b",
    ),
    "Agronomy": (("msc",), r"\bagronomy\b"),
    "Genetics & Plant Breeding": (("msc",), r"\b(?:genetics|plant\s+breeding)\b"),
    "Agriculture Extension Education": (("msc",), r"\bextension\b"),
    "Agriculture Economics": (("msc",), r"\beconomics\b"),
    "Plant Pathology": (("msc",), r"\b(?:pathology|plant\s+pathology)\b"),
    "Horticulture": (("msc",), r"\bhorticulture\b"),
    "Soil Science": (("msc",), r"\bsoil\s+science\b"),
}

# Verified handbook + fee card academic profiles indexed by (program_key, spec_or_None)
_PROFILES: dict[tuple[str, str | None], dict] = {
    ("btech_cse", None): {
        "badge": "Core Foundation",
        "focus": "Broad computing foundation: Algorithms, System Architecture, Operating Systems, Database Systems, and Full-Stack Engineering.",
        "core": "Data Structures, OS, Computer Networks, DBMS, Theory of Computation, Cloud Computing",
        "labs": "School of CS&AI Software Engineering, Systems & Cloud Computing Labs",
        "careers": "Software Development Engineer (SDE), Cloud Architect, Systems Engineer, Backend Engineer",
        "key_advantage": "Maximum career versatility across all sectors of software and tech industries.",
    },
    ("btech_cse", "AIML"): {
        "badge": "AI & ML Track",
        "focus": "Algorithmic intelligence, Statistical Machine Learning, Generative AI, Deep Learning, NLP, and Computer Vision.",
        "core": "CSE core + Statistical ML, Generative AI, Deep Learning, NLP, Reinforcement Learning",
        "labs": "Center for AI & Deep Learning (CAIDL), GPU computing clusters, AI & ML Lab",
        "careers": "AI Engineer, Machine Learning Engineer, Data Scientist, NLP Specialist, GenAI Developer",
        "key_advantage": "Direct software-first preparation for high-demand AI, LLM, and data intelligence roles.",
    },
    ("btech_cse", "Robotics and Automation"): {
        "badge": "Software + Physical Systems",
        "focus": "CSE computing core integrated with robotics software, industrial automation, PLC/SCADA, sensors, and cyber-physical control.",
        "core": "CSE core + Robot Kinematics, Embedded Control, PLC/SCADA Programming, IoT & Industry 4.0",
        "labs": "Center for Embedded Systems & IoT (EIoT), Robotics & Automation Lab, SRiX IoT & ESDM / 3D Prototyping Labs",
        "careers": "Robotics Software Engineer, Industrial Automation Engineer, Mechatronics & IoT Developer",
        "key_advantage": "Blends full CSE software engineering with hands-on automated hardware and Industry 4.0 systems.",
    },
    ("btech_cse", "Data Science"): {
        "badge": "Analytics & Big Data",
        "focus": "Large-scale data engineering, statistical inference, predictive modelling, and business intelligence.",
        "core": "CSE core + Data Visualization & BI, Advanced Data Analytics, Big Data Analytics, Pattern Recognition",
        "labs": "Data Science & Big Data Analytics Lab, Center for Informetrics & Statistics",
        "careers": "Data Scientist, Data Engineer, BI & Analytics Specialist, Quantitative Analyst",
        "key_advantage": "Prepares graduates to turn complex enterprise data pipelines into actionable models.",
    },
    ("btech_cse", "Cyber Security"): {
        "badge": "Security Engineering",
        "focus": "System defense, cryptography, ethical hacking, secure software design, and digital forensics.",
        "core": "CSE core + Information Security, Ethical Hacking, Cryptography & Network Security, Digital Forensics",
        "labs": "Cybersecurity & Network Security Lab, Cloud & DevOps Virtualization Lab",
        "careers": "Cybersecurity Analyst, Security Engineer, Penetration Tester, SOC / Forensics Specialist",
        "key_advantage": "Builds deep CSE systems foundations alongside practical offensive and defensive security skills.",
    },
    ("btech_cse", "Quantum AI"): {
        "badge": "Next-Gen Computing",
        "focus": "Computer science foundations paired with quantum computing algorithms, Qiskit workflows, and quantum neural networks.",
        "core": "CSE core + Quantum Computing Algorithms, Qiskit, Quantum Neural Networks, Post-Quantum Cryptography",
        "labs": "School of CS&AI Advanced Computing Labs, Center for AI & Deep Learning (CAIDL)",
        "careers": "Quantum Software Developer, AI Research Engineer, High-Performance Computing & Security Specialist",
        "key_advantage": "Early specialization in frontier quantum computing and next-generation cryptography.",
    },
    ("btech_ai_robotics", None): {
        "badge": "Dedicated Autonomous Degree",
        "focus": "Interdisciplinary autonomous mobile robotics, ROS, computer vision, sensor fusion, and intelligent machines.",
        "core": "AI & Deep Learning, ROS (Robot Operating System), Sensor Fusion, Autonomous Control, Mechatronics",
        "labs": "Advanced Robotics Arena, Makerspace, Center for Embedded Systems & IoT, CAIDL",
        "careers": "Robotics Engineer, Autonomous Systems Engineer, Computer Vision Engineer, Automation Architect",
        "key_advantage": "Dedicated degree unifying hardware robotics and AI intelligence (min 50% in 10+2 MPC).",
    },
    ("btech_ece", None): {
        "badge": "Electronics & Systems",
        "focus": "Hardware-software engineering across VLSI chips, embedded microcontrollers, signal processing, and wireless communications.",
        "core": "Signals & Systems, Analog/Digital Circuits, Microcontrollers, DSP, Embedded Product Design, VLSI",
        "labs": "VLSI Design Lab, DSP Lab, Microprocessors Lab, Center for Embedded Systems & IoT (EIoT)",
        "careers": "VLSI Engineer, Embedded Systems Engineer, Telecom & IoT Architect, Hardware Design Engineer",
        "key_advantage": "Strong semiconductor and embedded hardware foundation with AI/IoT integration.",
    },
    ("btech_ece", "VLSI"): {
        "badge": "Semiconductor Track",
        "focus": "CMOS chip design, nanoscale integrated circuits, low-power VLSI verification, and SoC architecture.",
        "core": "ECE core + CMOS VLSI Design, Advanced Nanoscale Devices, Low Power VLSI, VLSI Testing, SoC Design",
        "labs": "VLSI Design Lab, Center for Embedded Systems & IoT (EIoT)",
        "careers": "VLSI Design Engineer, RTL Verification Engineer, SoC Physical Design Engineer",
        "key_advantage": "Direct specialization for core semiconductor and chip-design companies.",
    },
    ("btech_ece", "AIML"): {
        "badge": "Intelligent Hardware",
        "focus": "Electronics & communication systems integrated with machine learning, deep learning, and edge/medical signal AI.",
        "core": "ECE core + Machine Learning, Deep Learning, Cognitive Modeling, DSP & Embedded AI",
        "labs": "Center for Embedded Systems & IoT, Center for AI & Deep Learning (CAIDL), DSP Lab",
        "careers": "Edge AI Engineer, Embedded ML Developer, Intelligent Signal Processing Engineer",
        "key_advantage": "Combines electronic hardware skills with real-time AI/ML deployment on devices.",
    },
    ("btech_ece", "Robotics and Automation"): {
        "badge": "Embedded Robotics",
        "focus": "Sensors, actuators, microcontrollers, and embedded control systems powering industrial and mobile robots.",
        "core": "ECE core + Sensors & Actuators, Embedded Product Design, Industrial Automation, Microcontrollers",
        "labs": "Center for Embedded Systems & IoT, Robotics & Automation Lab, SRiX ESDM Lab",
        "careers": "Embedded Robotics Engineer, Automation Control Engineer, IoT Hardware Developer",
        "key_advantage": "Hardware-centric control systems design tailored for automated machinery and smart devices.",
    },
    ("btech_eee", None): {
        "badge": "Power, EVs & Energy",
        "focus": "Electrical machines, power electronics, electric mobility powertrains, PLC/SCADA automation, and renewable smart grids.",
        "core": "Electrical Circuits, Power Electronics, Control Systems, EV Powertrains, Solar/Wind & Smart Grid",
        "labs": "Center for Emerging Energy Technologies (CEET), Electric Drives Lab, Power Electronics Lab",
        "careers": "EV Systems Engineer, Power Systems Engineer, Renewable Energy & Grid Automation Engineer",
        "key_advantage": "Strong preparation for electric mobility, clean energy, and industrial power automation.",
    },
    ("btech_mech", None): {
        "badge": "Machines & Smart Mfg",
        "focus": "Mechanical design, thermodynamics, CAD/CAM, 3D printing, industrial robotics, and Industry 4.0 smart manufacturing.",
        "core": "Thermodynamics, Fluid Mechanics, CAD/CAM, Additive Manufacturing, Robot Sensors, ROS & CNC",
        "labs": "Center for Materials & Manufacturing (CMM), Robotics & Automation Lab, SRiX 3D Prototyping Space",
        "careers": "Mechanical Design Engineer, Smart Manufacturing Engineer, Robotics & Automation Engineer",
        "key_advantage": "Hands-on product prototyping bridging traditional mechanical engineering and modern automation.",
    },
    ("btech_civil", None): {
        "badge": "Infrastructure & GIS",
        "focus": "Structural engineering, geotechnical testing, green construction, Smart Cities, and satellite/GIS mapping.",
        "core": "Structural Analysis, Concrete Design, Surveying & Geomatics, Geotechnical, Smart Cities & GIS",
        "labs": "Center for Construction Methods and Materials (CCMM), Strength of Materials & Advanced Surveying Labs",
        "careers": "Structural Engineer, Infrastructure Project Engineer, Urban/GIS Planner, Construction Manager",
        "key_advantage": "Blends core civil construction mastery with modern Smart City and satellite GIS tracks.",
    },
    ("btech_biotech", None): {
        "badge": "Bio + Computational AI",
        "focus": "Biology, genetics, and bioinformatics integrated with computational AI methods.",
        "core": "Molecular Biology, Genetics, Bioinformatics, Bioprocess & AI Applications in Healthcare/Life Sciences",
        "labs": "School of Sciences & Humanities Labs, Center for AI & Deep Learning (CAIDL)",
        "careers": "Bioinformatics Analyst, Computational Biology Researcher, Biotech R&D Associate",
        "key_advantage": "Open to both PCM and PCB/BiPC students seeking computational biotechnology.",
    },
    ("btech_food_tech", None): {
        "badge": "Food Science & Processing",
        "focus": "Food processing technology, food safety, microbiology, quality assurance, and sustainable packaging.",
        "core": "Food Chemistry, Food Microbiology, Food Processing, Preservation, Packaging & Quality Control",
        "labs": "School of Agriculture & Food Processing Laboratories",
        "careers": "Food Technologist, Food Safety & Quality Specialist, Production Engineer in FMCG/Agri-Food",
        "key_advantage": "Bridges food engineering with SRU's ICAR-accredited School of Agriculture ecosystem.",
    },
    ("btech_engg_physics", "Engineering Physics"): {
        "badge": "Physics + Space & AI",
        "focus": "Applied physics and mathematical modeling integrated with AI, robotics, and space technology.",
        "core": "Mechanics, Optics, Quantum & Modern Physics, Scientific Computing, AI & Space Applications",
        "labs": "Engineering Physics Lab, CAIDL Computing Resources, Center for Experiential Learning",
        "careers": "Research Engineer, Photonics & Instrumentation Engineer, Scientific Computing & R&D Roles",
        "key_advantage": "Deep physics-math rigour applied directly to frontier AI and space technologies.",
    },
    ("btech_engg_physics", "Applied Chemistry"): {
        "badge": "Chem + Nano & Drug Discovery",
        "focus": "Applied chemistry and nanomaterials combined with computational AI for nanorobotics and drug discovery.",
        "core": "Applied & Analytical Chemistry, Nanomaterials, Computational Drug Discovery & AI Methods",
        "labs": "Engineering Chemistry Lab, Centre for Nanomaterials",
        "careers": "Pharmaceutical R&D Associate, Materials Scientist, Computational Chemistry Researcher",
        "key_advantage": "Open to PCM or PCB students; targets pharma R&D and advanced nanomaterials.",
    },
    ("btech_iep", None): {
        "badge": "Global Engineering Pathway",
        "focus": "International engineering curriculum designed for global academic exposure and mobility pathways.",
        "core": "Engineering Foundation + International Pathway Electives (confirm partner university options with Admissions)",
        "labs": "School of Engineering & CS&AI Laboratories, 80+ International Collaborations",
        "careers": "Global Engineering Careers, International Master's & Cross-Border Tech Roles",
        "key_advantage": "Structured for students planning international exposure or higher engineering studies abroad.",
    },
    ("bsc_agri", None): {
        "badge": "ICAR-Accredited Degree",
        "focus": "Crop science, soil health, plant breeding, agri-economics, and experiential field training (RAWE & AIA).",
        "core": "Agronomy, Soil Science, Genetics & Plant Breeding, Horticulture, RAWE & Experiential Learning",
        "labs": "50+ Acre Experimental Farm, Polyhouses & Greenhouses, Soil & Plant Pathology Labs",
        "careers": "Agronomist, Agricultural Officer (subject to exam), Seed/Agri-Tech Specialist, Agribusiness Analyst",
        "key_advantage": "First private university in Telangana & AP with ICAR accreditation; open to BiPC/PCB.",
    },
    ("bdes", None): {
        "badge": "Studio Design Degree",
        "focus": "Creative studio practice in Interior Design, Fashion Design, visual ergonomics, and product prototyping.",
        "core": "Design Thinking, Ergonomics, Visual Communication, Interior / Fashion Studios, Prototyping",
        "labs": "Center for Design, Visual Design & Ergonomics Studio, Digital Media Lab, Prototype Workshop",
        "careers": "Interior Designer, Fashion Designer, Product / UX Designer, Design Strategist",
        "key_advantage": "Hands-on studio and prototype-first undergraduate design degree (any 10+2 stream).",
    },
    ("bba", None): {
        "badge": "Core Management",
        "focus": "Foundational business management across economics, accounting, marketing, HR, and finance.",
        "core": "Business Economics, Financial Accounting, Management Principles, Marketing, HR, Business Stats",
        "labs": "Business Analytics & Financial Modeling Lab, Managerial Simulation Lab",
        "careers": "Management Trainee, Operations Coordinator, Marketing/HR Executive, Entrepreneurship",
        "key_advantage": "3-year broad business administration base before specialization or an MBA.",
    },
    ("bba_specialised", None): {
        "badge": "Specialised Business",
        "focus": "Dedicated BBA tracks in Finance, Operations, HR, Business Analytics, or Marketing with Tableau/data tools.",
        "core": "BBA Management Core + Deep Domain Electives, Spreadsheet & Tableau Business Modelling",
        "labs": "Business Analytics & Financial Modeling Lab, Managerial Simulation Lab, SRiX Startup Ecosystem",
        "careers": "Business Analyst, Financial Analyst, Digital Marketing Strategist, Supply Chain / HR Specialist",
        "key_advantage": "Domain specialization from undergraduate level with modern business analytics tools.",
    },
    ("bsc_hospitality", None): {
        "badge": "Hospitality & Events",
        "focus": "Hotel operations, customer experience, tourism management, and corporate/live event execution.",
        "core": "Hospitality Operations, Event Planning & Management, Tourism, Service Communication",
        "labs": "Astra School of Business & Experiential Training Studios",
        "careers": "Hotel Operations Executive, Event Manager, Tourism & Guest Relations Manager",
        "key_advantage": "Tailored for service-industry leadership, hospitality brands, and event management.",
    },
    ("bca", None): {
        "badge": "Application Software",
        "focus": "Applied software engineering, programming, databases, web/mobile apps, and cloud tools in 3 years.",
        "core": "C/Java/Python Programming, OOP, DBMS, Web Programming, Software Engineering, Cloud & AI",
        "labs": "School of CS&AI Programming, Web & Cloud Virtualization Labs",
        "careers": "Software Developer, Full-Stack / Web Developer, Application Support & Cloud Associate",
        "key_advantage": "Faster 3-year software-application route vs 4-year B.Tech; open to any 10+2 stream.",
    },
    ("bsc_cs", None): {
        "badge": "Computing Science (3 Yrs)",
        "focus": "Academic and theoretical computer science foundations, programming, data structures, and computing.",
        "core": "Programming, Algorithms, Data Structures, DBMS, Operating Systems, Computing Foundations",
        "labs": "School of CS&AI Computing Labs",
        "careers": "Software Developer, Data Analyst, Systems Associate, MCA/M.Sc/MS Higher Studies",
        "key_advantage": "Science-focused computing degree (3 years) ideal for both IT entry and PG research.",
    },
    ("bsc_maths_ai", None): {
        "badge": "Math Foundation for AI",
        "focus": "Deep mathematical foundations (linear algebra, calculus, probability) applied directly to AI modelling.",
        "core": "Linear Algebra, Calculus, Probability & Statistics, Mathematical Modelling, AI Applications",
        "labs": "Center for Informetrics & Statistics, School of CS&AI Computing Labs",
        "careers": "Quantitative Analyst, Data Analyst, AI/ML Research Assistant, Actuarial/Analytics Roles",
        "key_advantage": "Strongest pure mathematical depth among computing/AI undergraduate degrees (3 years).",
    },
    ("bcom", None): {
        "badge": "Commerce & Finance",
        "focus": "Accounting, corporate law, taxation, banking, financial reporting, and business economics.",
        "core": "Financial Accounting, Business Law, Direct & Indirect Taxation, Banking, Economics",
        "labs": "Business Analytics & Financial Modeling Computer Lab",
        "careers": "Accountant, Tax Consultant, Banking & Finance Associate, CA/CMA/MBA Pathway",
        "key_advantage": "Dedicated commerce/finance foundation for accounting, banking, and corporate compliance.",
    },
    ("bsc_physics", None): {
        "badge": "Pure & Applied Physics",
        "focus": "Classical and modern physics: mechanics, electromagnetism, optics, and laboratory experimentation.",
        "core": "Mechanics, Electromagnetism, Optics, Thermodynamics, Quantum & Solid State Physics",
        "labs": "Engineering Physics Laboratory",
        "careers": "Lab/Instrumentation Analyst, Scientific Research Assistant, M.Sc/Ph.D. Physics Pathway",
        "key_advantage": "3-year honours science track ideal for research and technical laboratory careers.",
    },
    ("bsc_chemistry", None): {
        "badge": "Chemical Sciences (4 Yrs)",
        "focus": "Organic, inorganic, physical, and analytical chemistry with extensive laboratory testing.",
        "core": "Organic, Inorganic, Physical & Analytical Chemistry, Laboratory Synthesis & Quality Testing",
        "labs": "Engineering Chemistry Laboratory, Centre for Nanomaterials",
        "careers": "QC/QA Analytical Chemist, Pharma Laboratory Associate, Chemical Research & M.Sc/Ph.D.",
        "key_advantage": "4-year research-aligned chemistry degree open to both PCM and PCB students.",
    },
    ("mba", None): {
        "badge": "PG Management (Dual Track)",
        "focus": "Postgraduate executive management with Finance, Operations, HR, Business Analytics, and Marketing tracks.",
        "core": "Corporate Strategy, Managerial Finance, Marketing, HR, Supply Chain & Business Analytics",
        "labs": "Business Analytics & Financial Modeling Lab, Managerial Simulation Lab",
        "careers": "Business Analyst, Finance Manager, Marketing/Brand Lead, HR Business Partner, Operations Lead",
        "key_advantage": "2-year postgraduate management degree with analytical decision-making across industries.",
    },
    ("mba_agri", None): {
        "badge": "Agri-Sector Management",
        "focus": "Business strategy, supply chains, rural finance, and marketing tailored to food & agriculture value chains.",
        "core": "Agri-Marketing, Food & Commodity Supply Chains, Rural Finance, Agri-Tech Business Management",
        "labs": "Astra School of Business Analytics Lab + School of Agriculture Industry Ecosystem",
        "careers": "Agribusiness Manager, Agri-Input Marketing Lead, Commodity/Supply Chain Analyst, Rural Banking",
        "key_advantage": "Combines management skills directly with SRU's ICAR-accredited agricultural ecosystem.",
    },
    ("mca", None): {
        "badge": "PG Software Applications",
        "focus": "Postgraduate software engineering, enterprise systems, cloud computing, and full-semester industry capstone.",
        "core": "Advanced Data Structures, Enterprise DBMS, Software Engineering, Cloud Computing & AI, Major Project",
        "labs": "School of CS&AI Cloud, Software Engineering & AI Computing Labs",
        "careers": "Full-Stack Software Engineer, Backend Developer, Cloud Engineer, Technical Consultant",
        "key_advantage": "Application-oriented PG computing degree open to eligible graduates beyond B.Tech CSE.",
    },
    ("mtech", None): {
        "badge": "PG Engineering Specialization",
        "focus": "Research-intensive 2-year postgraduate engineering specialization across CSE, AIML, Data Science, VLSI, or core streams.",
        "core": "Advanced Domain Core, Research Methodology, Specialized Engineering Labs & Dissertation/Thesis",
        "labs": "11 Specialized Research Centers (CAIDL, EIoT, CMM, CCMM, CEET) + Departmental PG Labs",
        "careers": "R&D Engineer, Senior Technical Specialist, Semiconductor/AI/Systems Architect, Ph.D./Academia",
        "key_advantage": "Deep specialized engineering research and dissertation focus (min 50% qualifying degree).",
    },
    ("msc", None): {
        "badge": "PG Science / Agriculture",
        "focus": "Specialized 2-year postgraduate scientific or agricultural research across Computer Science or 7 ICAR/Agri tracks.",
        "core": "Advanced Scientific Theory, Experimental/Field Design, Statistical Analysis & PG Research Thesis",
        "labs": "50+ Acre Farm / Agriculture Research Labs & School of CS&AI Computing Labs",
        "careers": "Research Scientist, Subject Matter Specialist, Data/Software Specialist, Ph.D. Pathway",
        "key_advantage": "Strong research and field/lab mastery for scientific, agri-sector, or doctoral careers.",
    },
}


def _clean_clause(raw: str) -> str:
    t = (raw or "").strip(" ?!.,;:\"'")
    t = _LEAD_NOISE_RE.sub("", t)
    t = _EDGE_NOISE_RE.sub(" ", t)
    return re.sub(r"\s+", " ", t).strip()


def _degree_prefix(clause: str) -> str | None:
    m = _DEGREE_WORD_RE.search(clause or "")
    if not m:
        return None
    w = re.sub(r"\s+", "", m.group(0).lower()).replace(".", "")
    return w


def _match_spec(clause: str, preferred_key: str | None = None) -> tuple[str | None, str | None]:
    low = (clause or "").lower()
    if preferred_key:
        for spec, (keys, pat) in _SPEC_MATCHERS.items():
            if preferred_key in keys and re.search(pat, low):
                return preferred_key, spec
        return None, None
    for spec, (keys, pat) in _SPEC_MATCHERS.items():
        if re.search(pat, low):
            return keys[0], spec
    return None, None


def _display_name(key: str, spec: str | None = None, raw_clause: str = "") -> tuple[str, str]:
    """Return (full_display_name, compact_label) cleanly."""
    if spec:
        spec_label = "Robotics & Automation" if spec == "Robotics and Automation" else spec
        if key == "btech_cse" and spec == "AIML":
            return "B.Tech CSE (AI & ML)", "B.Tech CSE (AI & ML)"
        if key == "btech_engg_physics":
            return f"B.Tech {spec_label}", f"B.Tech {spec_label}"
        short = "BBA" if key == "bba_specialised" else fees.short_name(key)
        full = f"{short} ({spec_label})"
        return full, full
    if key == "btech_cse":
        return "B.Tech Computer Science (Core)", "B.Tech CSE (Core)"
    if key == "btech_ai_robotics":
        return "B.Tech in AI & Robotics", "B.Tech AI & Robotics"
    full = fees.clean_program_name(key, user_text=raw_clause)
    short = fees.short_name(key)
    return full, short


def resolve_target(
    clause: str,
    *,
    fallback_key: str | None = None,
    fallback_level: str | None = None,
) -> dict | None:
    """Resolve one side of a comparison into {'key', 'spec', 'name', 'short_label'} or None."""
    text = _clean_clause(clause)
    if not text:
        return None
    low = text.lower()
    deg = _degree_prefix(text)

    # Disambiguate dedicated B.Tech AI & Robotics vs B.Tech CSE (Robotics & Automation)
    if re.search(r"\b(?:ai\s*(?:&|and)\s*robotics|artificial\s+intelligence\s*(?:&|and)\s*robotics)\b", low) and "cse" not in low:
        key = "btech_ai_robotics"
        spec = None
        full, short = _display_name(key, spec, text)
        return {"key": key, "spec": spec, "name": full, "short_label": short}

    if re.search(r"\bengineering\s+physics\b", low):
        full, short = _display_name("btech_engg_physics", "Engineering Physics", text)
        return {"key": "btech_engg_physics", "spec": "Engineering Physics", "name": full, "short_label": short}
    if re.search(r"\bapplied\s+chemistry\b", low):
        full, short = _display_name("btech_engg_physics", "Applied Chemistry", text)
        return {"key": "btech_engg_physics", "spec": "Applied Chemistry", "name": full, "short_label": short}

    # Explicit degree or explicit key from fees.find_program
    key = fees.find_program(text)
    spec: str | None = None

    if key:
        _, spec_hit = _match_spec(text, preferred_key=key)
        spec = spec_hit
        # If user wrote only a track word like "data science" on the right side after "mtech vlsi",
        # inherit the left side's program when that spec belongs to fallback_key.
        if not deg and fallback_key and fallback_key != key:
            fb_key, fb_spec = _match_spec(text, preferred_key=fallback_key)
            if fb_key == fallback_key and fb_spec:
                key, spec = fb_key, fb_spec
    elif fallback_key and not deg:
        # Right side omitted branch prefix (e.g. "compare cse aiml and robotics" / "mtech vlsi vs thermal")
        fb_key, fb_spec = _match_spec(text, preferred_key=fallback_key)
        if fb_key and (not fallback_level or fees.program_level(fb_key) == fallback_level):
            key, spec = fb_key, fb_spec
    elif deg == "btech" and not key:
        _, spec_hit = _match_spec(text)
        key, spec = (_, spec_hit) if _ else (None, None)

    if not key or key not in fees.load_data()["programs"]:
        return None
    full, short = _display_name(key, spec, text)
    return {"key": key, "spec": spec, "name": full, "short_label": short}


def extract_targets(message: str) -> tuple[dict, dict] | None:
    """Parse ANY 'X vs Y' / 'compare X and Y' query into exact two SRU targets (never substituting CSE)."""
    msg = (message or "").strip()
    if not msg or not _COMPARE_INTENT_RE.search(msg):
        return None

    # Protect compound "and" inside course names before splitting at comparison conjunctions
    masks: list[str] = []
    masked = msg
    for pat in _COMPOUND_AND_PATTERNS:
        def _mask(m: re.Match) -> str:
            tok = f"COMPTOKEN{len(masks)}END"
            masks.append(m.group(0))
            return tok
        masked = pat.sub(_mask, masked)

    body = _LEAD_NOISE_RE.sub("", masked).strip()
    parts: list[str] = []
    for sep in (
        r"\s+(?:vs\.?|v/s|versus)\s+",
        r"\s+(?:and|or)\s+",
        r"\s+(?:with|to)\s+",
        r"\s*/\s*",
    ):
        cand = [p.strip() for p in re.split(sep, body, maxsplit=1, flags=re.I) if p.strip()]
        if len(cand) == 2:
            parts = cand
            break
    if len(parts) != 2:
        return None

    def _unmask(s: str) -> str:
        return re.sub(r"COMPTOKEN(\d+)END", lambda m: masks[int(m.group(1))], s)

    clause_a, clause_b = _unmask(parts[0]), _unmask(parts[1])
    target_a = resolve_target(clause_a)
    if not target_a:
        return None
    target_b = resolve_target(
        clause_b,
        fallback_key=target_a["key"],
        fallback_level=fees.program_level(target_a["key"]),
    )
    if not target_b:
        return None
    if target_a["key"] == target_b["key"] and (target_a["spec"] or "") == (target_b["spec"] or ""):
        return None
    return target_a, target_b


def comparison_profile(target: dict) -> dict:
    """Build a strictly grounded academic/eligibility profile for one comparison target."""
    data = fees.load_data()
    key = target["key"]
    spec = target.get("spec")
    prog = data["programs"][key]

    base = dict(
        _PROFILES.get((key, spec))
        or _PROFILES.get((key, None))
        or {}
    )
    if (key, spec) not in _PROFILES and spec:
        parent_name = fees.short_name(key)
        base.setdefault("badge", f"{parent_name} Track")
        base["focus"] = f"Focused {parent_name} specialization in {spec}, integrating core discipline fundamentals with specialized domain training."
        base["core"] = f"{parent_name} Core Curriculum + {spec} Specialization Electives"
        base.setdefault("labs", "Specialized Departmental & Research Center Laboratories")
        base["careers"] = f"{spec} Engineer / Specialist, Research & Industry Domain Roles"
        base["key_advantage"] = f"Combines {parent_name} fundamentals with targeted {spec} depth."

    dur = prog.get("duration_years")
    dur_str = f"{dur} years" if dur else "Duration confirmed by Admissions"
    min_pct = prog.get("min_percent")
    elig_note = prog.get("eligibility_note") or "Check with Admissions"
    pg_note = " (PG cutoff subject to confirmation)" if prog.get("min_percent_confirmed") is False else ""
    elig_summary = f"Min {min_pct:g}% — {elig_note}{pg_note} ({dur_str})"

    return {
        "key": key,
        "spec": spec,
        "name": target["name"],
        "short_label": target["short_label"],
        "level": prog.get("level", "ug"),
        "duration_years": dur,
        "minimum_percent": min_pct,
        "eligibility": elig_summary,
        "badge": base.get("badge") or ("PG Programme" if prog.get("level") == "pg" else "UG Programme"),
        "focus": base.get("focus") or f"{target['name']} academic curriculum.",
        "core_subjects": base.get("core") or target["name"],
        "labs": base.get("labs") or "SR University Departmental & Research Center Laboratories",
        "careers": base.get("careers") or "Industry & Research Roles",
        "key_advantage": base.get("key_advantage") or elig_summary,
    }


def build_comparison_card(target_a: dict, target_b: dict) -> dict:
    """Build a dynamic 2-column comparison card strictly matching the two queried options."""
    pa = comparison_profile(target_a)
    pb = comparison_profile(target_b)
    return {
        "type": "comparison",
        "title": f"Comparison: {pa['short_label']} vs {pb['short_label']}",
        "columns": [
            {
                "name": pa["name"],
                "badge": pa["badge"],
                "focus": pa["focus"],
                "careers": pa["careers"],
                "labs": pa["labs"],
                "eligibility": pa["eligibility"],
                "key_advantage": pa["key_advantage"],
            },
            {
                "name": pb["name"],
                "badge": pb["badge"],
                "focus": pb["focus"],
                "careers": pb["careers"],
                "labs": pb["labs"],
                "eligibility": pb["eligibility"],
                "key_advantage": pb["key_advantage"],
            },
        ],
    }
