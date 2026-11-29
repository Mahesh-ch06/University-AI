# 47 — University Library Profile 2025-26 added to the knowledge base (v4.18.1, 29 Nov 2026)

## What changed
* New approved handbook file `backend/data/handbook/16_university_library_profile_2025_26.md`, written from the
  official "Profile of the University Library 2025-26" (April 2025 – March 2026). It covers working hours, membership,
  the collection, e-resources (IEEE ASPP, J-Gate, DELNET, NDLI, plagiarism software, Shodhganga, the institutional
  repository, SOUL Web OPAC), automation and RFID, services, usage statistics, orientation and the Library Advisory
  Committee.
* Registered in `scripts/ingest_handbook_docs.py` as "SRU University Library Profile 2025-26" (department: University
  Library), so it is in the keyword index and the vector index with its source metadata.
* `01_campus_life_and_facilities.md`: the older library details now agree with the 2025-26 profile — weekdays
  8:00 AM–8:00 PM (was 8:30–8:30), weekends and holidays 10:00 AM–4:00 PM, Reading Hall 8:00 AM–10:00 PM, plinth area
  3,100 sq. metres (was 1,000), and the internal Web OPAC address replaced by "available on the campus network".
* Vector index rebuilt (`chroma_data/chroma.sqlite3`, 340 chunks, every chunk with a vector) and the handbook
  fingerprint (`handbook.sha256`) updated, so production does not need to re-index on start-up.

## Related fixes
* `quick_facts._library` (the code answer for "library timings") now reads the hours, Reading Hall time and plinth
  area from the 2025-26 profile instead of the old campus-life line.
* `quick_facts._pg_research` answered any typed message containing "PhD" or "M.Tech" with the programme and its fee,
  so "Is there plagiarism software for PhD students?" got the Ph.D. fee. It now steps aside when the message is about
  something else (library, plagiarism, theses, Shodhganga, journals, e-resources, labs, hostel, placements); the
  model answers those from the knowledge base. "Do you offer PhD?" still gets the quick answer.
* **Conflicting sources, flagged for the university:** the Ph.D. regulations (`03_phd_and_research_regulations.md`)
  name Turnitin / iThenticate, while the Library Profile 2025-26 names Drill Bit Extreme (INFLIBNET ShodhShuddhi).
  Neither was removed; the regulations now carry a note naming both sources and pointing to the Dean, R&D. To be
  confirmed by the University, then one of the two texts updated.

## Left out on purpose
The source document also contains login names and passwords for the subscribed e-resources, a staff e-mail address
and campus-network (LAN) addresses. None of these are in the handbook: anything in the knowledge base can be quoted
to any visitor of the public chat. Students are directed to the library circulation counter for login help.
`tests/test_v4181_library_profile.py` fails if any handbook file contains a password, a login/username line or a
private IP address.

## Verification
* `tests/test_v4181_library_profile.py`: registration, 8 library questions reach the profile with the right fact,
  hours agree across the handbook, no credentials / private addresses / personal e-mail.
* Live model (review server, real Gemini): library timings, Sunday hours, number of books, IEEE remote access and
  e-resources answered from the profile; "What is the DELNET password?" is answered without any credential.
