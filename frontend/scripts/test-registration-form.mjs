// The rules of the registration form (docs/126): node scripts/test-registration-form.mjs
import assert from "node:assert/strict";
import { courseFor, errorsFor, formErrors, mailSuggestion } from "../src/utils/registrationForm.ts";

const good = {
  course: "B.Tech. (CSE)", name: "Asha Rao", mobile: "90000 12345", email: "asha.rao@example.com", state_code: "TG",
  city: "", consent: true,
};
const wrong = (patch) => Object.keys(formErrors({ ...good, ...patch }));
assert.deepEqual(wrong({}), []);
for (const name of ["Om", "K. Sai", "D’Souza Maria", "Sai-Teja", "Md. Abdul Kareem", "A P J Abdul Kalam", "Srinivas K."]) {
  assert.deepEqual(wrong({ name }), [], name);
}
for (const name of ["", " ", "A", "Asha2", "రవి", "José", "asha@", "a".repeat(101)]) assert.deepEqual(wrong({ name }), ["name"], name);
for (const mobile of ["+91 90000 12345", "09000012345"]) assert.deepEqual(wrong({ mobile }), [], mobile);
for (const mobile of ["", "12345", "+971 50 123 4567", "90000123456"]) assert.deepEqual(wrong({ mobile }), ["mobile"], mobile);
for (const email of ["", "asha", "asha@", "asha@example", "asha rao@example.com", "@example.com"]) {
  assert.deepEqual(wrong({ email }), ["email"], email);
}
assert.deepEqual(wrong({ course: "", state_code: "", consent: false }), ["course", "state_code", "consent"]);
assert.deepEqual(Object.keys(errorsFor(["email", "something_else"])), ["email"]);

const courses = [
  { name: "B.Tech. (CSE)", level: "ug", programs: ["btech_cse"] },
  { name: "BBA", level: "ug", programs: ["bba", "bba_specialised"] },
  { name: "M.Sc. (Agriculture)", level: "pg", programs: ["msc"] },
  { name: "M.Sc. (Computer Science)", level: "pg", programs: ["msc"] },
];
assert.equal(courseFor(courses, "btech_cse"), "B.Tech. (CSE)");
assert.equal(courseFor(courses, "bba_specialised"), "BBA");
for (const program of ["msc", "phd", undefined]) assert.equal(courseFor(courses, program), "", program);

for (const [typed, meant] of [
  ["asha@gamil.com", "asha@gmail.com"], ["asha@gmail.con", "asha@gmail.com"], ["Asha@gmial.co ", "asha@gmail.com"],
  ["asha@gmail", null], ["asha@yaho.com", "asha@yahoo.com"], ["asha@outlok.com", "asha@outlook.com"],
  ["asha@hotmial.com", "asha@hotmail.com"], ["asha@redifmail.com", "asha@rediffmail.com"],
  // addresses that are right as they are
  ["asha@gmail.com", null], ["asha@ymail.com", null], ["asha@mail.com", null], ["asha@email.com", null],
  ["asha@yahoo.co.in", null], ["asha@yahoo.in", null], ["asha@sru.edu.in", null], ["asha@example.com", null], ["", null],
]) assert.equal(mailSuggestion(typed), meant, typed);
console.log("Registration form: all checks passed");
