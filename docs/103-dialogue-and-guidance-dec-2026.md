# Dialogue checks and guidance buttons

Updated 18 December 2026

## What a student sees

The app and embedded widget use the same greeting for both initial and reset chats. The short introduction follows the selected language. The invitation shows English, తెలుగు and हिंदी in their own scripts. Quick Start and the existing avatar stay in place.

**Ask SRU Buddy** opens the same chat as the SRU logo on the website and embedded launcher. Neither requests registration. A cached launcher cannot trigger the old registration modal.

After two completed answers, a student without a saved name sees **Hey there! What can I call you?** with one name field. **Save name**, **Not now** or simply asking the next question closes it. The invitation never takes keyboard focus or pauses chat. It appears once per tab and session. Welcome messages, restored history, edits and automatic retries do not count. If another form or a fee card is on screen, the invitation waits for an ordinary reply.

In strict mode, fees and scholarship amounts require only a mobile number, even on the first question. A saved number works without a name. Submitting a valid number resumes the original question without creating a callback request. **Not now** drops the question and returns to general chat without disclosing the amount. The optional policy permits anonymous estimates. Value-first access remains limited to public tuition. Callbacks and visits still require the usual contact and consent steps. The opt-in application demo uses **Preview application** and **Start application**. It remains a preview. Changing the labels does not enable CRM writes, payments or an application discount.

## Voluntary mobile number entry

“Take my number” opens a native `contact_details_form` with reason `profile_phone` and only the `phone` field. Saving requires a successful profile update. It does not start a callback, create a lead or send the question again. **Not now** closes the form. If a number is on file, Buddy acknowledges it without displaying any digits. “Change my number” opens the same form for an explicit edit. Fee questions keep their own resume behaviour and callback requests keep their separate consent flow.

The chat treats generated widget commands as invalid answer text. Only structured cards can open a form. The browser also hides old script replies when reopening a conversation.

## Scholarship questions and evidence

After the contact check, when someone supplies a board score and asks about merit, the assistant uses the published tuition policy for the current applicant. If the total is missing, it asks for the board or maximum. It uses the standard final Intermediate denominator only for known TS and AP results. The answer includes the marks, percentage and tuition band. A subsequent programme choice checks actual admission requirements. A score band alone cannot guarantee an award. Degree, entrance, hypothetical, multi-topic and ongoing calculator questions retain their own flows.

A calculation can be supported by the policy even if a handbook paragraph omits the applicant’s marks. If a cited passage actually conflicts with an answer, keep the supported parts and give a concrete next step for the gap. Withhold unverified amounts. Discard cached answers containing the retired blanket referral. Saved past conversations are unchanged.

An immediate scholarship follow-up can reuse a school result when the previous message and the active applicant’s saved marks agree. A change of applicant, hypothetical or unrelated turn breaks that link. A direct SRU NIRF question uses the handbook year, Engineering rank and University band together.

The shared answer layout in version 3 asks for ordinary language, a direct response to a parent’s concern and a different explanation on repeated questions. It limits uncertainty to the missing detail.

## Interrupted replies

The widget replaces any text in progress with the final answer. If generation stops, keep complete sentences that passed the checks. An unfinished opening gets a short retry prompt with working buttons. For a single explicit fee calculation with a matching programme, board result and completed fee calculation, the verified result can be shown if the model fails before displaying text. The assistant does not repeat tools or send a new application.

## Conversation handling

- For a named public office, the bundled leadership FAQ supplies the answer only when the role matches one entry. More specific requests and ambiguous roles continue through regular search. A broad question about drawbacks gets an attendance constraint, the scope of the engineering ranking and practical ways to compare outcomes. A branch-specific concern keeps its own scope.
- The handbook can answer questions about meals, out-passes and course codes directly. A sample lunch cannot establish this week's menu. A placement eligibility condition cannot establish whether training groups exist.
- An international transfer success rate, a disrupted transfer and recognition of coursework now have separate routes. Short follow-ups use recent related questions, with a topic change breaking the link. For an interrupted transfer, Roman Telugu, Hindi and Marathi guidance can be returned without an extra model call, respecting an explicit language choice.
- When the provider only refers the student elsewhere, the existing eligibility service and the fee card can recover the programme, minimum marks and missing information. A request for a full tuition scholarship and a discount on an application are separate questions. Neither percentage becomes an exam score.
- A combined question can use a direct answer only when every part is covered. An unresolved action or request continues through the normal processing path. The contact gate, consent checks, calculator and tool permissions remain in place.

## How to verify

Run the backend checks with an isolated database and cache. The dialogue tests exercise both website and widget event streams, including typed messages, button selections, the full response, source metadata and streamed text. The evaluation uses 24 synthetic turns with a scripted provider. Repetition checks consistency. It cannot establish live language quality, API spend or network latency.

```sh
cd backend
python -m pytest -q tests/test_buddy_dialogue.py tests/test_chat_audit.py tests/test_conversation_quality.py tests/test_public_merit.py tests/test_citations.py
PYTHONPATH=. python scripts/eval_conversation_quality.py --repeat 5
cd ../frontend
npm test
npm run lint
npm run build
npm run test:e2e
```

Verify the deployed revision in each hosting service. Use a fresh session to check the Ask SRU Buddy button, a multi-part campus question and a follow-up about the same applicant. Keep student data and chat exports out of the repository. Revert the merged change to restore the previous dialogue and labels if needed.
