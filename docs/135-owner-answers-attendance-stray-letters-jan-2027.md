# The full form of SRU, who built SRU Buddy, the average package, attendance and stray letters

Date: 1 Jan 2027. Three answers given by the SRU Buddy owner, and the two small faults the live check after docs/134 had left.
No fee, prompt, database, setting or embedding was changed.

| Question | Before | Now |
|---|---|---|
| What is the full form of SRU? | "SRU stands for SR University." | **SRU** stands for **Sri Rajeshwara University**, after the Sri Rajeshwara Educational Society. The official name is written SR University. |
| Who built you? Who built this website? | "I don't have a confirmed update", or an invented "development team" in Telugu | SRU Buddy was proudly built with **SR University's Student Ambassadors** |
| What is the average package? | ₹8–8.5 LPA | **₹8–10 LPA** |
| Is 73% attendance enough? | The whole rule, without a yes or no | **No**, 73% is not enough, and what can still be done |
| CSE lo enni seats unnayi? | One answer had a Japanese word in place of "seat" | The word is seen and corrected before the student keeps the answer |

## The owner's three answers

They are stored as facts (`fact.about.full_form`, `fact.about.sru_buddy_builders`, `fact.placements.packages_and_averages`) and in
`knowledge_base/24_sru_name_and_buddy_jan2027.md` and `23_engineering_average_dec2026.md`, so the model finds them for any wording.

- **Full form:** `quick_facts._full_form()`. Students will now use the full name, so a question with it is read as one about
  "SR University" (`agent._fix_typos`; not when the question is about the name itself). The approved "Why choose SRU" answers open for it too.
- **Builders:** a fixed reply beside the identity line (`conduct.BUILDERS_LINE`), with Telugu and Hindi written by hand. Only Buddy or
  this page: "Who built SR University?" is still the founder. The names and the number of the students are not known, so none are given.
- **Average:** one range for engineering as a whole, as before. A branch average is still not confirmed, and the dated school
  figures of the October presentation are unchanged. The earlier range is on the list of replaced text (`knowledge.REPLACED_TEXT`).
- **Telugu and Hindi script:** "SRU అంటే పూర్తి పేరు ఏమిటి?" and "औसत पैकेज कितना है?" missed their facts in the run with the real
  model. The full form is recognised in both scripts, and "average" and "package" are on the search word list (`lingo/normalize.py`).
- **A figure in the question:** "Is the average 8.5 LPA?" was sometimes answered "I don't have a confirmed answer". It now gets the
  average (`placements.single_stat`).
- **No call offer** for the builders' names (`followup_topics.BUDDY`). "How can I become a student ambassador?" still gets one.
- "kisne", "banaya", "tumhe" and five more everyday words were missing from the Hindi word list, so "tumhe kisne banaya?" was read as
  Odia. Of 21,773 texts in the tests and question files, four changed language, all of them "who made ..." in Hindi. "saripotunda" and "kafi" were added too: that attendance
  question was answered in English.

## Attendance

`quick_facts._my_attendance()` reads the one figure in the question and judges it by the two limits in
`07_attendance_and_detention_policy.md`: 75% or more is enough; 65% to below 75% needs the Condonation Board; below 65% can't be condoned.

- "Will I be detained?", "What happens if ..." and "not enough?" get a statement, because "Yes" or "No" could be misread.
- The general rule still answers questions about the rule itself, two different figures, days or classes, "less than 75%", "miss 20%",
  CRT, placement, hostel, marks and the Ph.D.

Open point for the university: the regulations page (02) says the Board may waive "10% to 25%", and the policy (07) and the verified
facts (09) say 65% to 74%. The yes or no follows 07 and 09. The text of the general rule is unchanged.

## Letters of another writing system

`quality.foreign_scripts()` knew only the scripts of the chat's own languages, so Japanese, Chinese, Korean, Cyrillic, Thai and others
counted as no letters at all. It now names them, and the repair that already corrects a Malayalam word in a Telugu answer runs for
them too. The correction needs Gemini. When it isn't safe (another number, still a wrong letter), the answer stays as it was.
Answers in English are not checked, as before.

## Checks

`backend/tests/test_owner_answers_jan2027.py`. `evals/student_questions.txt` has new chats marked "owner" for the run with the real model.
