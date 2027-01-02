/** The zero of each script a student may type digits in: Latin, Arabic, Indian scripts, full-width. */
const ZEROS = [
  0x30, 0x660, 0x6f0, 0x966, 0x9e6, 0xa66, 0xae6, 0xb66, 0xbe6, 0xc66, 0xce6, 0xd66, 0x1c50, 0xabf0, 0xff10,
];

function digitOf(char: string): string {
  const code = char.codePointAt(0)!;
  const zero = ZEROS.find((z) => code >= z && code <= z + 9);
  return zero === undefined ? "?" : String(code - zero);
}

/**
 * One Indian mobile number as its 10 digits, or null. The whole input is read first: a number with too many digits,
 * two numbers, or another country's number is refused and never cut to ten digits. The server has the same rule
 * (clean_phone in backend/app/sru_agent/tools.py); scripts/phoneCases.json checks both. "9999999999" is refused too.
 */
export function cleanPhone(raw: string): string | null {
  const text = raw || "";
  const digits = (text.match(/\p{Nd}/gu) || []).map(digitOf).join("");
  if (/^[^\p{L}\p{N}_]*\+/u.test(text) && !digits.startsWith("91")) return null;
  return /^(?:(?:00|0)?91)?0?((?!(\d)\2{9})[6-9]\d{9})$/.exec(digits)?.[1] ?? null;
}
