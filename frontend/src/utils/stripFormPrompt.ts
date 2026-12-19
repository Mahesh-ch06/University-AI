const OBSOLETE_FORM_SENTENCE =
  /(?:\bin\s+the\s+form\s+below\b|\bform\s+below\b|\bchoose\s+\*{0,2}not\s+now\*{0,2}\b|\buse\s+the\s+(?:interactive\s+)?(?:assessment\s+)?form\b)/i;

/**
 * Remove only obsolete form-related instructions after a student dismisses an inline form,
 * preserving any useful university facts, links, or guidance in the rest of the message.
 * Falls back to a localized string only if no meaningful content remains.
 */
export function stripObsoleteFormPrompt(content: string, localizedFallback: string): string {
  const raw = (content || "").trim();
  if (!raw || !OBSOLETE_FORM_SENTENCE.test(raw)) return content;

  const paragraphs = raw.split(/\n{2,}/);
  const keptParagraphs: string[] = [];

  for (const para of paragraphs) {
    const sentences = para.split(/(?<=[.!?])\s+/);
    const keptSentences = sentences.filter((sentence) => !OBSOLETE_FORM_SENTENCE.test(sentence));
    const joined = keptSentences.join(" ").trim();
    if (joined) keptParagraphs.push(joined);
  }

  const result = keptParagraphs.join("\n\n").trim();
  return result || localizedFallback;
}
