/**
 * Six one-digit OTP boxes, without `maxLength={1}`: phones insert a pasted or
 * SMS-autofilled code as plain text (no `paste` event), and a one-character limit
 * makes the browser drop everything after the first digit. Each box may briefly
 * hold several characters; these helpers turn that into the code.
 */
export const OTP_LENGTH = 6;

/**
 * The code is stored as a string with a space for each empty box, so clearing a
 * middle box keeps later digits in place ("123 56"), not shifted left. Callers
 * strip non-digits before checking or sending it.
 */
export function otpDigits(code) {
  const text = String(code ?? "");
  return Array.from({ length: OTP_LENGTH }, (_, i) => (/\d/.test(text[i] || "") ? text[i] : ""));
}

export function otpCode(digits) {
  return digits.map((d) => d || " ").join("").trimEnd();
}

/**
 * Digits the user just entered into one box.
 *
 * @param {string} prev   digit the box showed before ("" if empty)
 * @param {string} raw    the box's value after the change
 * @param {number|null} caret  selectionStart after the change
 * @returns {string} digits typed, pasted or autofilled ("" when cleared)
 */
export function enteredDigits(prev, raw, caret) {
  const text = String(raw ?? "");
  const old = String(prev ?? "");
  const all = text.replace(/\D/g, "");
  // Empty box, the old digit was selected and replaced, or the box was cleared.
  if (!old || all.length <= old.length) return all;
  // Autofill / paste replaced the whole value with a full code.
  if (all.length === OTP_LENGTH) return all;
  // The old digit stayed (mobile taps leave a caret, not a selection): the new
  // text sits on the caret's side, so drop the old digit from the other side.
  const caretAtEnd = caret == null || caret >= text.length;
  if (caretAtEnd && text.startsWith(old)) return text.slice(old.length).replace(/\D/g, "");
  if (!caretAtEnd && text.endsWith(old)) return text.slice(0, text.length - old.length).replace(/\D/g, "");
  return all;
}

/**
 * Apply digits entered at box `index` to the code.
 * A full-length entry (paste, SMS autofill) always fills from the first box;
 * shorter entries fill forward from `index`.
 *
 * @returns {{ code: string, focus: number }} the new code and the box to focus
 */
export function applyOtpEntry(code, index, entered) {
  const digits = otpDigits(code);
  const value = String(entered ?? "").replace(/\D/g, "");
  if (!value) {
    digits[index] = "";
    return { code: otpCode(digits), focus: index };
  }
  const start = value.length >= OTP_LENGTH ? 0 : index;
  const chunk = value.slice(0, OTP_LENGTH - start);
  for (let i = 0; i < chunk.length; i += 1) digits[start + i] = chunk[i];
  return { code: otpCode(digits), focus: Math.min(OTP_LENGTH - 1, start + chunk.length) };
}
