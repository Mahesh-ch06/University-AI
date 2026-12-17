// Checks for voice typing in the chat box (src/utils/voiceTyping.ts).
//   npm run test:voice
// 1. Speech is added after the text already in the box; a second listening turn adds to the first (nothing vanishes).
// 2. Words show while the student speaks (interim results), and an empty result never erases them.
// 3. It stops on a tap, after a silence (computers) or when the browser ends; the last words are kept.
// 4. Typing or sending cancels it, and a late result never refills the box.
// 5. The student's chat language is used where the browser supports it; otherwise Indian English, with a retry in
//    English when the browser refuses the language.
// 6. Browser errors become short, plain reasons.
import assert from "node:assert/strict";
import { mock } from "node:test";
import { createVoiceTyping, joinDictation, speechLangFor, transcriptOf } from "../src/utils/voiceTyping.ts";

let passed = 0;
const ok = (cond, label) => {
  assert.ok(cond, label);
  passed++;
};
const eq = (a, b, label) => {
  assert.deepEqual(a, b, label);
  passed++;
};
// Control the silence timer and final-result grace period independently. A real
// 80 ms wait races the end of two consecutive 40 ms timers on a busy runner.
mock.timers.enable({ apis: ["setTimeout"] });

/** A stand-in for the browser's SpeechRecognition that the test drives by hand. */
class FakeRecognition {
  static all = [];
  constructor() {
    this.lang = "";
    this.continuous = false;
    this.interimResults = false;
    this.maxAlternatives = 0;
    this.onresult = null;
    this.onerror = null;
    this.onend = null;
    this.started = false;
    this.stopped = false;
    this.aborted = false;
    FakeRecognition.all.push(this);
  }
  start() { this.started = true; }
  stop() { this.stopped = true; }
  abort() { this.aborted = true; }
  /** phrases: [text, isFinal][] — the whole result list so far, as the browser sends it */
  say(phrases) {
    const results = phrases.map(([t, isFinal]) => Object.assign([{ transcript: t }], { isFinal }));
    this.onresult?.({ results });
  }
  end() { this.onend?.(); }
  fail(error) { this.onerror?.({ error }); }
}
const last = () => FakeRecognition.all[FakeRecognition.all.length - 1];

function setup(extra = {}) {
  const state = { text: extra.text ?? "", listening: [], errors: [], ended: 0 };
  const voice = createVoiceTyping({
    create: () => new FakeRecognition(),
    getText: () => state.text,
    setText: (t) => { state.text = t; },
    onListening: (v) => state.listening.push(v),
    onError: (e) => state.errors.push(e),
    onEnd: () => { state.ended++; },
    continuous: extra.continuous ?? false,
    silenceMs: extra.silenceMs ?? 40,
    noSpeechMs: extra.noSpeechMs ?? 400,
    maxMs: extra.maxMs ?? 5000,
    endGraceMs: extra.endGraceMs ?? 40,
  });
  return { voice, state };
}

// --- helpers --------------------------------------------------------------------------------------------------
eq(transcriptOf(null), "", "no results");
eq(transcriptOf([[{ transcript: "fees for" }], [{ transcript: " B.Tech  CSE" }]]), "fees for B.Tech CSE", "pieces joined with one space");
eq(transcriptOf([[{ transcript: "" }]]), "", "empty piece");
eq(joinDictation("", "hostel fees"), "hostel fees", "empty box");
eq(joinDictation("What are the", "hostel fees"), "What are the hostel fees", "space added");
eq(joinDictation("What are the  ", "hostel fees"), "What are the hostel fees", "trailing spaces folded");
eq(joinDictation("Typed text", ""), "Typed text", "nothing heard keeps the box exactly");
eq(speechLangFor("te"), "te-IN", "Telugu");
eq(speechLangFor("hi"), "hi-IN", "Hindi");
eq(speechLangFor("en"), "en-IN", "English is Indian English");
eq(speechLangFor(null), "en-IN", "no language");
eq(speechLangFor("bho"), "en-IN", "unsupported language listens in English");

// --- 1 + 2: append, live preview, second turn adds ---------------------------------------------------------------
{
  const { voice, state } = setup({ text: "Fees for B.Tech" });
  ok(voice.start("en-IN"), "starts");
  const r = last();
  ok(r.started && r.interimResults && r.lang === "en-IN", "recogniser set up with interim results");
  r.say([["and hostel", false]]);
  eq(state.text, "Fees for B.Tech and hostel", "live preview shows while speaking, after the typed text");
  r.say([["and hostel fees", true]]);
  r.say([]); // an empty result (iOS) must not erase anything
  r.say([["", true]]);
  eq(state.text, "Fees for B.Tech and hostel fees", "empty results never erase what was heard");
  r.end();
  eq(state.text, "Fees for B.Tech and hostel fees", "kept after the browser ends");
  eq(state.listening, [true, false], "listening on, then off");
  eq(state.ended, 1, "onEnd after a normal end");

  // second turn: the student taps the mic again and says more
  voice.start("en-IN");
  const r2 = last();
  r2.say([["for 2027", false]]);
  eq(state.text, "Fees for B.Tech and hostel fees for 2027", "second turn adds to the first, live");
  r2.say([["for 2027 admission", true]]);
  r2.end();
  eq(state.text, "Fees for B.Tech and hostel fees for 2027 admission", "nothing vanished across two turns");
}

// --- continuous mode (computers): several phrases, silence ends it ---------------------------------------------
{
  const { voice, state } = setup({ continuous: true, silenceMs: 40 });
  voice.start("en-IN");
  const r = last();
  ok(r.continuous, "computers keep listening through pauses");
  r.say([["what is the", true], [" placement record", false]]);
  eq(state.text, "what is the placement record", "finished and in-progress phrases in order");
  mock.timers.tick(39);
  ok(!r.stopped, "a short pause keeps listening");
  mock.timers.tick(1);
  ok(r.stopped, "a silence stops listening");
  eq(state.listening, [true, false], "button back to the mic at once");
  mock.timers.tick(39);
  eq(state.ended, 0, "the final phrase can still arrive during the grace period");
  r.say([["what is the", true], [" placement record of CSE", true]]); // the last words arrive after stop
  r.end();
  eq(state.text, "what is the placement record of CSE", "the last words after stop are kept");
}

// --- 3: a tap stops it; a browser that never sends the end event still finishes -------------------------------
{
  const { voice, state } = setup({ endGraceMs: 30 });
  voice.start("en-IN");
  last().say([["hostel in time", false]]);
  voice.stop();
  ok(last().stopped, "tap stops");
  ok(!voice.isListening(), "not listening after the tap");
  mock.timers.tick(30); // no end event
  eq(state.text, "hostel in time", "the words heard stay when the end event never comes");
  eq(state.ended, 1, "finished anyway");
  last().say([["unrelated late result", true]]);
  eq(state.text, "hostel in time", "a result after the grace period is ignored");
}

// --- 4: typing / sending cancels; late results are ignored -------------------------------------------------------
{
  const { voice, state } = setup({ text: "Hi" });
  voice.start("en-IN");
  const r = last();
  r.say([["tell me about", false]]);
  voice.cancel(); // the student pressed send
  ok(r.aborted, "aborted");
  state.text = ""; // the box is cleared by sending
  r.say([["tell me about fees", true]]);
  r.end();
  eq(state.text, "", "a late result does not refill the box after sending");
  eq(state.ended, 0, "no onEnd after cancel");

  // after stop, sending within the grace time also drops the late final result
  voice.start("en-IN");
  const r2 = last();
  r2.say([["campus visit", false]]);
  voice.stop();
  voice.cancel();
  state.text = "";
  r2.say([["campus visit on Saturday", true]]);
  r2.end();
  eq(state.text, "", "send right after stop: no refill");
}

// starting again while an old turn is still closing: the old turn can no longer change the box
{
  const { voice, state } = setup({ text: "" });
  voice.start("en-IN");
  const old = last();
  old.say([["first part", false]]);
  voice.stop();
  voice.start("en-IN"); // tapped again quickly
  ok(old.aborted, "the old turn is closed");
  const r = last();
  r.say([["second part", false]]);
  old.say([["first part changed", true]]);
  eq(state.text, "first part second part", "old turn ignored, both parts kept");
}

// --- 5: language ---------------------------------------------------------------------------------------------------
{
  const { voice, state } = setup();
  voice.start("te-IN");
  const r = last();
  eq(r.lang, "te-IN", "listens in Telugu");
  r.fail("language-not-supported");
  r.end();
  eq(state.errors, ["english_only"], "told that it listens in English");
  const r2 = last();
  ok(r2 !== r && r2.lang === "en-IN" && r2.started, "retried once in English");
  r2.fail("language-not-supported");
  r2.end();
  eq(state.errors, ["english_only", "failed"], "no endless retry");
}

// --- 6: errors -------------------------------------------------------------------------------------------------------
for (const [code, mapped] of [["not-allowed", "blocked"], ["service-not-allowed", "blocked"], ["audio-capture", "no_mic"],
  ["network", "network"], ["no-speech", "no_speech"], ["bad-grammar", "failed"]]) {
  const { voice, state } = setup({ text: "kept" });
  voice.start("en-IN");
  last().fail(code);
  last().end();
  eq(state.errors, [mapped], `${code} → ${mapped}`);
  eq(state.text, "kept", `${code}: box unchanged`);
}
{
  const { voice, state } = setup();
  voice.start("en-IN");
  last().fail("aborted");
  last().end();
  eq(state.errors, [], "aborted is silent");
}
{
  const { voice, state } = setup({ noSpeechMs: 30 });
  voice.start("en-IN");
  mock.timers.tick(30);
  eq(state.errors, ["no_speech"], "nothing heard: a hint, and it stops");
  ok(last().stopped, "stopped after hearing nothing");
}
{
  const { voice, state } = setup();
  voice.start("en-IN");
  last().say([["fees", false]]);
  last().fail("no-speech");
  eq(state.errors, [], "no 'didn't hear' hint once words were heard");
}
{
  const voice = createVoiceTyping({
    create: () => null, getText: () => "", setText: () => {}, onListening: () => {}, onError: () => {}, continuous: false,
  });
  ok(voice.start("en-IN") === false, "no speech recognition in this browser: start returns false");
}
{
  const states = [];
  const errors = [];
  const voice = createVoiceTyping({
    create: () => Object.assign(new FakeRecognition(), { start() { throw new Error("busy"); } }),
    getText: () => "", setText: () => {}, onListening: (v) => states.push(v), onError: (e) => errors.push(e), continuous: false,
  });
  ok(voice.start("en-IN") === false && errors[0] === "failed" && states.length === 0, "a refused start is reported, not shown as listening");
}

mock.timers.reset();
console.log(`voice typing: ${passed} checks passed`);
