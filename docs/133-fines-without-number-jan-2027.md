# Fines are shown without a mobile number

Date: 1 Jan 2027. The owner's decision: "Show fines freely".

Course, hostel and transport fees, scholarships and concessions still need a mobile number first
(`FEE_CONTACT_POLICY=strict`, docs/116). A fine is a rule and not a price, so Buddy says it at once.

## Why it was wrong

`fee_access.priced()` read every rupee amount as a fee. "What is the fine for coming late to the hostel?" lost its ₹100 and
₹500, or the student was asked for a number "to see the hostel fee".

## What counts as a fine

`fee_access.without_fines()` takes the fines out of a sentence before the sentence is judged. An amount is a fine when

- it is joined to the word: "fine of ₹100", "₹5,000 fine", "fined ₹500", "₹100 జరిమానా", "₹100 जुर्माना"; or
- it follows such an amount as the next step: "and ₹500 the second time"; or
- the sentence, its heading or its table column is about fines, and it stands beside what was done wrong.

In every case no word for a price, no course and no place that is charged for (hostel, room, mess, bus) may be named beside the
amount. "In the hostel room" only says where it happened and does not count.

## Corrected in the review before the release

The first version looked at the words between the amounts. "The tuition fee is ₹65,000 and a fine of ₹500 applies" took the
₹65,000 for a fine, because the word stood close to it, and would have shown a fee of up to ₹1,00,000 without a number. It was
never live. The rule above replaced it. About 240,000 mixed answers (a fee and a fine joined in 24 ways, with and without
headings, in English, Telugu and Hindi) then showed no fee; a part of them is a permanent test.

"Without any refund of hostel fees" and "forfeiture of fees and deposits" do not make a fine a fee. No fine in the handbook is
above ₹1,00,000 (ragging), so nothing higher is ever read as one. Anything unclear stays protected.

"Fine" with another meaning opens nothing: "Fine, the tuition is ...", "that is fine", "Fine Arts".

A question about a fine alone opens no form (`fee_access.only_a_fine()`). "What is the hostel fee and the late fine?" gets the
fine at once and the form for the fee.

Not changed: the fees, the fee card, the calculator and the form.

## Tests

`backend/tests/test_fines_without_number.py`: fines that must be shown, prices beside the word "fine" that must stay hidden,
questions with and without the form, and two whole chat turns without a number.
