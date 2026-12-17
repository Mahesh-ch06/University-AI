# Dialogue checks and guidance buttons

17 December 2026

## What a student sees

The app and embedded widget use the same greeting for both initial and reset chats. The short introduction follows the selected language. The invitation shows English, తెలుగు and हिंदी in their own scripts. Quick Start and the existing avatar stay in place.

The website and embedded launcher label the optional contact form **Get guidance**. They keep the existing university artwork and contact flow. The opt-in application demo uses **Preview application** and **Start application**. It remains a preview. Changing the labels does not enable CRM writes, payments or an application discount.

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
python -m pytest -q tests/test_buddy_dialogue.py tests/test_chat_audit.py tests/test_conversation_quality.py
PYTHONPATH=. python scripts/eval_conversation_quality.py --repeat 5
cd ../frontend
npm test
npm run lint
npm run build
npm run test:e2e
```

Verify the deployed revision in each hosting service. Use a fresh session to check the guidance button, a multi-part campus question and a follow-up about the same applicant. Keep student data and chat exports out of the repository. Revert the merged change to restore the previous dialogue and labels if needed.
