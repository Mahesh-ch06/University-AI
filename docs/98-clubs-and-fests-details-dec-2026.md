# 98. Clubs and fests in detail (14 Dec 2026)

The owner supplied fuller descriptions of seven clubs and six events on 14 December 2026. They are now in the
knowledge base and in the code-written campus-life answers.

## Where the facts live

| Place | What it holds |
| --- | --- |
| `backend/data/handbook/19_clubs_and_fests_details_dec2026.md` | the owner's full text: Google Developer, Startup & Innovation and GeeksforGeeks (technical clubs); AI/ML, Coding, Data Science and Cyber Security (coding communities); Technical Hackathons and Pragathi Project Expo (technical events); SparkRill, Navadhara, Lumina and Swagatham (cultural fests). Registered in `scripts/ingest_handbook_docs.py` (department Student Affairs, effective 14 Dec 2026) and embedded in the committed index. |
| `backend/app/sru_agent/campus_life.py` `CLUB_DETAILS` | three short lines per club, taken from that text |
| `backend/app/sru_agent/campus_life.py` `EVENT_DETAILS` | two or three short lines per event, keyed by the event id of the admin's event list |

## What the student sees

- "Tell me about the coding club": the club's one-line description, then three lines on what it does, then the other
  clubs of its kind.
- "What is Lumina?": the event's summary from the admin panel (Admin → Campus media → Events), then the detail
  lines, then the date. The admin's summary always leads, so an edit there still shows first.
- Clubs without extra detail keep their one-line description.
- "Is there a cyber security club?" now reaches the club answer. It used to be taken for a campus-safety question
  because of the word "security"; "is the campus security good?" is still not a club question.
- Other wordings ("does the GfG club help with placements?") go to the model, which retrieves handbook 19.

## Tests

`backend/tests/test_clubs_and_fests_dec2026.py`: the file and its metadata, each club and event answer with its detail,
a club without detail, and campus security staying out of the clubs topic. `tests/test_handbook_index_current.py`
checks that the committed index holds the new file.
