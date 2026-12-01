import { test } from "node:test";
import assert from "node:assert/strict";
import { OTP_LENGTH, applyOtpEntry, enteredDigits, otpCode, otpDigits } from "./otpInput.js";

test("a full code pasted or autofilled into an empty box comes through whole", () => {
  assert.equal(enteredDigits("", "482913", 6), "482913");
  assert.equal(enteredDigits("", "482 913", 7), "482913");
  assert.equal(enteredDigits("", "Your code is 482913", 19), "482913");
});

test("typing into an empty box or over a selected digit gives that digit", () => {
  assert.equal(enteredDigits("", "7", 1), "7");
  assert.equal(enteredDigits("3", "7", 1), "7");
  assert.equal(enteredDigits("3", "3", 1), "3");
  assert.equal(enteredDigits("3", "", 0), "");
});

test("a mobile caret that keeps the old digit still yields only the new one", () => {
  // Caret after the old digit: new text is at the end.
  assert.equal(enteredDigits("3", "37", 2), "7");
  assert.equal(enteredDigits("1", "11", 2), "1");
  // Caret before the old digit: new text is at the start.
  assert.equal(enteredDigits("3", "73", 1), "7");
});

test("a full code pasted next to an old digit drops the old digit", () => {
  assert.equal(enteredDigits("5", "5123456", 7), "123456");
  assert.equal(enteredDigits("5", "1234565", 6), "123456");
  // Old digit equals the code's first digit: the caret decides.
  assert.equal(enteredDigits("1", "1123456", 7), "123456");
  assert.equal(enteredDigits("1", "1234561", 6), "123456");
});

test("a full code fills every box from the first, whatever box it lands in", () => {
  assert.deepEqual(applyOtpEntry("", 0, "482913"), { code: "482913", focus: OTP_LENGTH - 1 });
  assert.deepEqual(applyOtpEntry("12", 3, "482913"), { code: "482913", focus: OTP_LENGTH - 1 });
  assert.deepEqual(applyOtpEntry("", 0, "4829131234"), { code: "482913", focus: OTP_LENGTH - 1 });
});

test("single digits fill in place and move focus on; partial pastes fill forward", () => {
  assert.deepEqual(applyOtpEntry("12", 2, "3"), { code: "123", focus: 3 });
  assert.deepEqual(applyOtpEntry("123456", 2, "9"), { code: "129456", focus: 3 });
  assert.deepEqual(applyOtpEntry("12", 2, "345"), { code: "12345", focus: 5 });
  assert.deepEqual(applyOtpEntry("1234", 3, ""), { code: "123", focus: 3 });
});

test("clearing a middle box keeps later digits in place, so retyping fixes the code", () => {
  const cleared = applyOtpEntry("123456", 3, "");
  assert.deepEqual(cleared, { code: "123 56", focus: 3 });
  assert.deepEqual(otpDigits(cleared.code), ["1", "2", "3", "", "5", "6"]);
  // Incomplete until the gap is filled: callers count only digits.
  assert.equal(cleared.code.replace(/\D/g, "").length, 5);
  assert.deepEqual(applyOtpEntry(cleared.code, 3, "9"), { code: "123956", focus: 4 });
});

test("the stored code round-trips boxes and drops trailing empties", () => {
  assert.equal(otpCode(["1", "", "3", "", "", ""]), "1 3");
  assert.deepEqual(otpDigits("1 3"), ["1", "", "3", "", "", ""]);
  assert.deepEqual(otpDigits(""), ["", "", "", "", "", ""]);
});
