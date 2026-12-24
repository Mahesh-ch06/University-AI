# SRU Buddy evals (development only)

Real-model evaluation tooling. Nothing here ships to production or runs on Render/Vercel.

* `promptfoo` is pinned to an exact version (0.125.1, MIT) in `package.json`. Install with `npm ci` in this folder.
* Set `PROMPTFOO_DISABLE_TELEMETRY=1` when running it, so no usage data leaves the machine.
* Test data must be synthetic: invented student names, phone numbers from a test range, no real chats.
* `npm audit` reports 5 moderate advisories in promptfoo's own dependencies (`@hono/node-server`, `glob`,
  `minimatch`). They affect only this dev tool on a developer machine or CI runner, not the product. Re-check when
  upgrading promptfoo.

The golden question set, the resumable runner and the promptfoo config are added by the P0-1 pull request.

## 500 student questions (23 Dec 2026)

`student_questions.txt` holds about 500 made-up questions in 120 short chats: admissions, fees, scholarships, hostel, food, sports,
placements, clubs, feelings, off-topic and misuse, in English, Telugu, Hindi and Tamil, in both scripts. `student_questions.py` asks
them one after another through the same path as the website and prints each question, the answer, the time, the number of AI calls and
simple flags (busy reply, repeated answer, wrong place, empty answer, expected fact missing). A flag is a hint for the reader and
not a score: a person reads the answers.

It runs in GitHub with the evaluation key, in four parts that must run one after another: **Actions → Live eval → Run workflow**,
options `students-1` to `students-4`. `students-again` asks only the 32 chats (144 questions) that had a faulty answer in the first run,
marked `again` in the file. `students-owner` asks only the chats on the university’s corrections of 24 December 2026 (admissions open,
reviews, missing details, money worries, bus), marked `owner`. When the free quota ends, the part stops and is reported as incomplete.
