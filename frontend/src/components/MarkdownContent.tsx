import React, { useState } from "react";
import { renderUniIcon } from "./renderUniIcon";
import {
  AlertTriangleIcon,
  InfoIcon,
  SparklesIcon,
  PinIcon,
  CheckIcon,
  FileTextIcon,
} from "./Icons";
import { getUiLocale } from "../i18n";
import "./MarkdownContent.css";

interface Props {
  content: string;
  isStreaming?: boolean;
  answer?: boolean;
}

// Some replies arrive with several markdown bullets on a single line. Keep
// literal code, links, tables and ordinary hyphenated prose intact.
function answerLines(lines: string[], streaming?: boolean) {
  // For a single long prose response, use sentence boundaries from the browser.
  // Leave structured markdown and partial streamed sentences to the normal renderer.
  const prose = lines.length === 1 ? lines[0].trim() : "";
  if (!streaming && prose.length >= 240 && typeof Intl.Segmenter === "function" &&
      !/[`*|#<>•[\]_]|https?:|^(?:[-+]|\d+[.)])|\b(?:Dr|Prof|Mr|Mrs|Ms|Ph\.D)\./i.test(prose)) {
    const segmenter = new Intl.Segmenter(undefined, { granularity: "sentence" });
    const sentences = Array.from(segmenter.segment(prose), part => part.segment.trim());
    if (sentences.length > 2) {
      const paragraphs = [sentences[0]];
      const last = sentences.at(-1)!;
      const end = sentences.length - (last.endsWith("?") ? 1 : 0);
      for (let i = 1; i < end; i += 2) paragraphs.push(sentences.slice(i, Math.min(i + 2, end)).join(" "));
      if (end < sentences.length) paragraphs.push(last);
      return paragraphs;
    }
  }
  let fenced = false;
  return lines.flatMap(line => {
    if (line.trimStart().startsWith("```")) fenced = !fenced;
    if (fenced || /[|`]/.test(line) || /^\s*(?:#|>|\d+[.)] )/.test(line)) return [line];
    return line.split(/\s+(?=(?:•\s*|-\s+)\*\*[^*:]{1,52}(?::\*\*|\*\*:)\s+)/u);
  });
}

interface AnswerListProps {
  items: string[];
  formatInline: (text: string) => React.ReactNode[];
  answer: boolean;
  streaming?: boolean;
}

function AnswerList({ items, formatInline, answer, streaming }: AnswerListProps) {
  const id = React.useId();
  const [expanded, setExpanded] = useState(false);
  const rows = items.map(item => item.match(/^\*\*([^*:]{1,52})(?::\*\*|\*\*:)\s+(.+)$/u));
  const labelled = answer && items.length >= 2 && rows.every(Boolean);
  // Keep costs, qualifications and warnings in view. Never collapse steps or a mixed list.
  const canFold = answer && !streaming && items.length > 4 &&
    (labelled || (rows.every(row => !row) && items.every(item => item.length <= 52))) &&
    !items.some(item => /[₹%!]|ఫీజు|తప్పనిసరి|ఫీజులు|అర్హత|शुल्क|ज़रूरी|अनिवार्य|पात्रता|\b(?:fees?|minimum|eligib\w*|must|required|deadline|warning|note|except|only|cannot|not)\b/i.test(item));
  const visible = canFold && !expanded ? items.slice(0, 3) : items;
  const locale = getUiLocale();
  const [more, less] = locale.script !== "Latn" && locale.language === "te"
    ? ["అన్నీ చూడండి", "తక్కువ చూపించు"]
    : locale.script !== "Latn" && locale.language === "hi"
      ? ["सभी देखें", "कम दिखाएँ"] : ["Show all", "Show less"];

  return (
    <>
      <ul id={id} className={labelled ? "chat-answer-details" : "chat-bullet-list"}>
        {visible.map((item, i) => {
          const row = labelled && rows[i];
          return row ? (
            <li key={i}>
              <div className="chat-detail-label">{formatInline(row[1])}</div>
              <div>{formatInline(row[2])}</div>
            </li>
          ) : <li key={i} className="chat-list-item">{formatInline(item)}</li>;
        })}
      </ul>
      {canFold && (
        <button type="button" className="chat-list-toggle" aria-expanded={expanded}
          aria-controls={id} onClick={() => setExpanded(open => !open)}>
          {expanded ? less : more + " (" + items.length + ")"}
        </button>
      )}
    </>
  );
}

interface CodeBlockProps {
  code: string;
  language: string;
}

/**
 * Clean Code Block component with language badge and individual copy button.
 */
function CodeBlock({ code, language }: CodeBlockProps) {
  const [copied, setCopied] = useState(false);

  const handleCopy = () => {
    navigator.clipboard.writeText(code);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <div className="chat-code-card">
      <div className="code-header">
        <div className="code-header-left">
          <span className="code-dots-indicator" aria-hidden="true">
            <span className="dot dot-red"></span>
            <span className="dot dot-yellow"></span>
            <span className="dot dot-green"></span>
          </span>
          <span className="code-lang-badge">{language || "code"}</span>
        </div>
        <button
          className="code-copy-btn"
          onClick={handleCopy}
          title="Copy code to clipboard"
          type="button"
        >
          {copied ? (
            <>
              <CheckIcon size={13} color="#10b981" />
              <span>Copied</span>
            </>
          ) : (
            <>
              <FileTextIcon size={13} />
              <span>Copy</span>
            </>
          )}
        </button>
      </div>
      <pre className="chat-code-pre">
        <code className="chat-code-block">{code}</code>
      </pre>
    </div>
  );
}

/**
 * Advanced, safe Markdown formatter for SRU Companion chat messages.
 * Supports:
 * 1. Headings (H1, H2, H3, H4)
 * 2. Multi-line code blocks with language header and copy button
 * 3. Responsive Markdown tables with text alignment
 * 4. Blockquotes and GitHub-style callouts ([!NOTE], [!TIP], [!WARNING], [!IMPORTANT])
 * 5. Horizontal rule dividers (---, ***)
 * 6. Strikethrough (~~text~~)
 * 7. Collapsible details sections (<details><summary> or :::details)
 * 8. Thinking process blocks (<think>...</think>)
 * 9. Lists, links, inline code, bold, and italic
 */
export default function MarkdownContent({ content, isStreaming, answer = false }: Props) {
  // Helper to convert inline emojis into uniform SVG icons
  const renderTextWithEmojiIcons = (rawStr: string, keyPrefix: string | number): React.ReactNode => {
    const emojiRegex = /(\p{Extended_Pictographic}(?:\uFE0F|\uFE0E)?|\p{Emoji_Presentation}|\p{Emoji}\uFE0F)/u;
    if (!emojiRegex.test(rawStr)) return rawStr;

    const tokens = rawStr.split(emojiRegex);
    return tokens.map((token, tokIdx) => {
      if (!token) return null;
      // Keep the greeting's wave in the text for screen readers and copying.
      if (token === "👋") return token;
      const icon = renderUniIcon(token, 15, "inline-uni-icon");
      if (icon) {
        return (
          <span key={`${keyPrefix}-icon-${tokIdx}`} className="inline-icon-wrapper" title={token}>
            {icon}
          </span>
        );
      }
      return token;
    });
  };

  // Format inline tokens: bold, italic, strikethrough, inline code, links, images
  const formatInline = (text: string): React.ReactNode[] => {
    // Regex matches images !\[...\](...), **bold**, *italic*, ~~strikethrough~~, `code`, [link](url), and bare https URLs
    const regex = /(!\[.*?\]\(.*?\)|\*\*.*?\*\*|\*.*?\*|~~.*?~~|`.*?`|\[.*?\]\(.*?\)|https?:\/\/[^\s<>()]+)/g;
    const parts = text.split(regex);

    return parts.map((part, index) => {
      if (!part) return null;

      // Image: ![alt](url)
      if (part.startsWith("![") && part.includes("](") && part.endsWith(")")) {
        const imgMatch = part.match(/^!\[(.*?)\]\((.*?)\)$/);
        if (imgMatch) {
          const [, altText, imgUrl] = imgMatch;
          return (
            <span key={index} className="chat-image-inline-container">
              <img
                src={imgUrl}
                alt={altText || "SR University Placement"}
                className="chat-embedded-image"
                loading="lazy"
                onClick={() => window.open(imgUrl, "_blank")}
              />
              {altText && <span className="chat-image-caption">{altText}</span>}
            </span>
          );
        }
      }

      // Bold: **text**
      if (part.startsWith("**") && part.endsWith("**") && part.length >= 4) {
        const inner = part.slice(2, -2);
        // A link or code inside bold ("**[admission.sru.edu.in](https://…)**") is formatted too, not shown raw.
        return (
          <strong key={index}>
            {/\]\(|`|https?:\/\//i.test(inner) ? formatInline(inner) : renderTextWithEmojiIcons(inner, index)}
          </strong>
        );
      }

      // Strikethrough: ~~text~~
      if (part.startsWith("~~") && part.endsWith("~~") && part.length >= 4) {
        return (
          <del key={index} className="chat-strikethrough">
            {renderTextWithEmojiIcons(part.slice(2, -2), index)}
          </del>
        );
      }

      // Italic: *text*
      if (part.startsWith("*") && part.endsWith("*") && part.length >= 2) {
        return <em key={index}>{renderTextWithEmojiIcons(part.slice(1, -1), index)}</em>;
      }

      // Inline code: `text`
      if (part.startsWith("`") && part.endsWith("`") && part.length >= 2) {
        return (
          <code key={index} className="inline-code">
            {part.slice(1, -1)}
          </code>
        );
      }

      // Link: [text](url)
      if (part.startsWith("[") && part.includes("](") && part.endsWith(")")) {
        const linkMatch = part.match(/^\[(.*?)\]\((.*?)\)$/);
        if (linkMatch) {
          const [, linkText, linkUrl] = linkMatch;
          // Only web, mail and phone links are clickable; anything else is shown as plain text.
          if (!/^(https?:\/\/|mailto:|tel:)/i.test(linkUrl.trim())) {
            return renderTextWithEmojiIcons(linkText, index);
          }
          return (
            <a
              key={index}
              href={linkUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="chat-inline-link"
            >
              {renderTextWithEmojiIcons(linkText, index)}
            </a>
          );
        }
      }

      // Bare URL: https://... (when the model writes a raw URL in prose or parentheses)
      if (/^https?:\/\//i.test(part)) {
        const urlMatch = part.match(/^(https?:\/\/[^\s<>()]+?)([.,;!?:]+)?$/);
        if (urlMatch) {
          const [, cleanUrl, trailing = ""] = urlMatch;
          return (
            <React.Fragment key={index}>
              <a
                href={cleanUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="chat-inline-link"
              >
                {cleanUrl}
              </a>
              {trailing}
            </React.Fragment>
          );
        }
      }

      return renderTextWithEmojiIcons(part, index);
    });
  };

  // Helper to check if line i begins a Markdown table
  const isTableStart = (allLines: string[], idx: number): boolean => {
    const current = allLines[idx].trim();
    if (!current.includes("|") || current.length < 3) return false;
    if (idx + 1 >= allLines.length) return false;
    const next = allLines[idx + 1].trim();
    // Separator line should look like |---|---| or |--|
    return /^\|?\s*:?-{2,}:?\s*(\|?\s*:?-{2,}:?\s*)+\|?$/.test(next);
  };

  // Sanitize content to completely remove any disclaimer artifacts per user request
  const sanitizedContent = content
    .split("\n")
    .filter((line) => {
      const lower = line.toLowerCase();
      return !(
        lower.includes("may contain inaccuracies") ||
        (lower.includes("verify with official") && lower.includes("sources"))
      );
    })
    .join("\n");

  const rawLines = sanitizedContent.split("\n");
  const lines = answer ? answerLines(rawLines, isStreaming) : rawLines;
  const renderedBlocks: React.ReactNode[] = [];
  let currentList: string[] = [];
  // Consecutive "1. ..." lines are one ordered list of steps (semantic <ol>, numbered badges).
  let currentSteps: { n: string; text: string }[] = [];
  // Index (in renderedBlocks) of each plain paragraph, so the first can be styled as the lead answer and a
  // closing question as the follow-up line.
  const paragraphIdx: number[] = [];

  const flushSteps = () => {
    if (currentSteps.length > 0) {
      const start = Number(currentSteps[0].n) || 1;
      renderedBlocks.push(
        <ol key={`ol-${renderedBlocks.length}`} className="chat-steps" start={start}>
          {currentSteps.map((st, sIdx) => (
            <li key={sIdx} className="chat-step">
              <span className="chat-step-badge" aria-hidden="true">{st.n}</span>
              <span className="chat-step-text">{formatInline(st.text)}</span>
            </li>
          ))}
        </ol>
      );
      currentSteps = [];
    }
  };

  const flushList = () => {
    flushSteps();
    if (currentList.length > 0) {
      renderedBlocks.push(
        <AnswerList key={`ul-${renderedBlocks.length}`} items={currentList}
          formatInline={formatInline} answer={answer} streaming={isStreaming} />
      );
      currentList = [];
    }
  };

  let i = 0;
  while (i < lines.length) {
    const rawLine = lines[i];
    const trimmed = rawLine.trim();

    // 1. Thinking block (<think>...</think>)
    if (trimmed.startsWith("<think>")) {
      flushList();
      i++;
      const thinkLines: string[] = [];
      while (i < lines.length && !lines[i].includes("</think>")) {
        thinkLines.push(lines[i]);
        i++;
      }
      if (i < lines.length && lines[i].includes("</think>")) {
        const remaining = lines[i].replace("</think>", "").trim();
        if (remaining) thinkLines.push(remaining);
        i++;
      }
      renderedBlocks.push(
        <details
          key={`think-${i}`}
          className="chat-thinking-card"
          open={Boolean(isStreaming)}
        >
          <summary className="thinking-summary">
            <span className="thinking-icon">🧠</span>
            <span className="thinking-label">Thinking Process</span>
            {isStreaming && <span className="thinking-pulse-dot" title="Generating thought process" />}
          </summary>
          <div className="thinking-body">
            {thinkLines.map((tl, tIdx) => (
              <p key={tIdx} className="thinking-line">
                {formatInline(tl)}
              </p>
            ))}
          </div>
        </details>
      );
      continue;
    }

    // 2. Fenced Code Blocks (```lang ... ```)
    if (trimmed.startsWith("```")) {
      flushList();
      const lang = trimmed.slice(3).trim();
      i++;
      const codeLines: string[] = [];
      while (i < lines.length && !lines[i].trim().startsWith("```")) {
        codeLines.push(lines[i]);
        i++;
      }
      if (i < lines.length && lines[i].trim().startsWith("```")) {
        i++; // skip closing ```
      }
      renderedBlocks.push(
        <CodeBlock
          key={`code-${renderedBlocks.length}-${i}`}
          language={lang}
          code={codeLines.join("\n")}
        />
      );
      continue;
    }

    // 3. Collapsible Details (<details><summary>Title</summary>... or :::details)
    if (trimmed.startsWith("<details>") || trimmed.startsWith(":::details")) {
      flushList();
      let summaryText = "View details";
      i++;
      // Check for summary in next line or within tag
      if (i < lines.length && lines[i].trim().startsWith("<summary>")) {
        const sumMatch = lines[i].match(/<summary>(.*?)<\/summary>/);
        if (sumMatch) {
          summaryText = sumMatch[1];
        } else {
          summaryText = lines[i].replace(/<\/?summary>/g, "").trim();
        }
        i++;
      } else if (trimmed.startsWith(":::details")) {
        const explicitTitle = trimmed.replace(/^:::details\s*/, "").trim();
        if (explicitTitle) summaryText = explicitTitle;
      }

      const bodyLines: string[] = [];
      while (
        i < lines.length &&
        !lines[i].includes("</details>") &&
        !lines[i].trim().startsWith(":::")
      ) {
        bodyLines.push(lines[i]);
        i++;
      }
      if (i < lines.length) i++; // consume closing tag

      renderedBlocks.push(
        <details key={`details-${renderedBlocks.length}-${i}`} className="chat-details">
          <summary className="chat-summary">
            <span className="summary-chevron">▶</span>
            <span className="summary-title">{summaryText}</span>
          </summary>
          <div className="chat-details-body">
            {bodyLines.map((bLine, bIdx) => (
              <p key={bIdx} className="chat-paragraph">
                {formatInline(bLine)}
              </p>
            ))}
          </div>
        </details>
      );
      continue;
    }

    // 4. Horizontal Rule Dividers (---, ***, ___)
    if (/^(\*{3,}|-{3,}|_{3,})$/.test(trimmed)) {
      flushList();
      renderedBlocks.push(
        <hr key={`hr-${renderedBlocks.length}-${i}`} className="chat-divider" />
      );
      i++;
      continue;
    }

    // 5. Headings (# H1, ## H2, ### H3, #### H4)
    const headingMatch = rawLine.match(/^(#{1,4})\s+(.+)$/);
    if (headingMatch) {
      flushList();
      const level = headingMatch[1].length;
      const headingText = headingMatch[2];
      const HeadingTag = `h${level}` as "h1" | "h2" | "h3" | "h4";
      renderedBlocks.push(
        <HeadingTag
          key={`heading-${renderedBlocks.length}-${i}`}
          className={`chat-heading chat-h${level}`}
        >
          {formatInline(headingText)}
        </HeadingTag>
      );
      i++;
      continue;
    }

    // 6. Blockquote or GitHub-style Callouts (> [!NOTE], > [!TIP], > quote)
    if (trimmed.startsWith(">")) {
      flushList();
      const quoteLines: string[] = [];
      while (i < lines.length && lines[i].trim().startsWith(">")) {
        quoteLines.push(lines[i].trim().replace(/^>\s?/, ""));
        i++;
      }

      // Check if first line has callout type: [!NOTE], [!TIP], [!WARNING], [!IMPORTANT], [!CAUTION]
      const calloutMatch = quoteLines[0]?.match(/^\[!(NOTE|TIP|WARNING|IMPORTANT|CAUTION)\]\s*(.*)$/i);

      if (calloutMatch) {
        const calloutType = calloutMatch[1].toUpperCase();
        const firstLineRemaining = calloutMatch[2];
        const contentLines = firstLineRemaining
          ? [firstLineRemaining, ...quoteLines.slice(1)]
          : quoteLines.slice(1);
        if (!contentLines.some((cl) => cl.trim())) {
          // "> [!NOTE]" with its text on the next line, outside the quote (seen from the model): take that line.
          while (i < lines.length && !lines[i].trim()) i++;
          if (i < lines.length && !/^(#{1,4}\s|\||>)/.test(lines[i].trim())) {
            contentLines.push(lines[i].trim().replace(/^(?:[-*•]|\d+[.)])\s+/, ""));
            i++;
          }
        }

        const calloutMeta: Record<string, { icon: React.ReactNode; title: string }> = {
          NOTE: { icon: <InfoIcon size={14} />, title: "Note" },
          TIP: { icon: <SparklesIcon size={14} />, title: "Tip" },
          WARNING: { icon: <AlertTriangleIcon size={14} />, title: "Important" },
          IMPORTANT: { icon: <PinIcon size={14} />, title: "Important" },
          CAUTION: { icon: <AlertTriangleIcon size={16} />, title: "Caution" },
        };
        const meta = calloutMeta[calloutType] || { icon: <InfoIcon size={16} />, title: calloutType };

        renderedBlocks.push(
          <div
            key={`callout-${renderedBlocks.length}-${i}`}
            className={`chat-callout callout-${calloutType.toLowerCase()}`}
          >
            <div className="callout-header">
              <span className="callout-icon">{meta.icon}</span>
              <span className="callout-title">{meta.title}</span>
            </div>
            <div className="callout-content">
              {contentLines.map((cl, clIdx) => (
                <p key={clIdx} className="callout-text">
                  {formatInline(cl)}
                </p>
              ))}
            </div>
          </div>
        );
      } else {
        const quoteFullText = quoteLines.join(" ");
        const isOfficialDisclaimer =
          quoteFullText.toLowerCase().includes("may contain inaccuracies") ||
          (quoteFullText.toLowerCase().includes("verify with official") &&
            quoteFullText.toLowerCase().includes("sources"));

        if (!isOfficialDisclaimer) {
          // Standard blockquote
          renderedBlocks.push(
            <blockquote
              key={`blockquote-${renderedBlocks.length}-${i}`}
              className="chat-blockquote"
            >
              {quoteLines.map((ql, qlIdx) => (
                <p key={qlIdx} className="quote-text">
                  {formatInline(ql)}
                </p>
              ))}
            </blockquote>
          );
        }
      }
      continue;
    }

    // 7. Markdown Tables
    if (isTableStart(lines, i)) {
      flushList();
      const headerLine = lines[i].trim();
      const delimiterLine = lines[i + 1].trim();
      i += 2; // move past header & delimiter

      const cleanCells = (rowText: string) =>
        rowText
          .replace(/^\|/, "")
          .replace(/\|$/, "")
          .split("|")
          .map((c) => c.trim());

      const headers = cleanCells(headerLine);
      const delimiters = cleanCells(delimiterLine);

      // Determine text alignments per column
      const alignments = delimiters.map((d) => {
        if (d.startsWith(":") && d.endsWith(":")) return "center";
        if (d.endsWith(":")) return "right";
        return "left";
      });

      const rows: string[][] = [];
      while (i < lines.length && lines[i].trim().includes("|") && lines[i].trim() !== "") {
        rows.push(cleanCells(lines[i].trim()));
        i++;
      }

      renderedBlocks.push(
        <div key={`table-wrap-${renderedBlocks.length}-${i}`} className="chat-table-wrapper">
          <table className={`chat-markdown-table cols-${Math.min(headers.length, 5)}`}>
            <thead>
              <tr>
                {headers.map((h, hIdx) => (
                  <th
                    key={hIdx}
                    style={{ textAlign: (alignments[hIdx] || "left") as any }}
                  >
                    {formatInline(h)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, rIdx) => (
                <tr key={rIdx}>
                  {row.map((cell, cIdx) => (
                    <td
                      key={cIdx}
                      data-label={headers[cIdx] ? headers[cIdx].replace(/\*\*/g, "") : undefined}
                      className={/^[\s*₹+−\-—–\d,./%]+$/.test(cell) && /\d|—/.test(cell) ? "is-num" : undefined}
                      style={{ textAlign: (alignments[cIdx] || "left") as any }}
                    >
                      {formatInline(cell)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
      continue;
    }

    // 8. Bullet List Items (•, - , * )
    if (trimmed.startsWith("•") || trimmed.startsWith("- ") || trimmed.startsWith("* ")) {
      flushSteps();
      const itemContent = trimmed.replace(/^[•\-*]\s*/, "");
      currentList.push(itemContent);
      i++;
      continue;
    }

    // 9. Numbered List Items (e.g. 1. Item)
    const numMatch = trimmed.match(/^(\d+)[.)]\s+(.*)/);
    if (numMatch) {
      if (currentList.length > 0) flushList();
      currentSteps.push({ n: numMatch[1], text: numMatch[2] });
      i++;
      continue;
    }

    // 9.5 Standalone Image (![alt](url))
    const imgBlockMatch = trimmed.match(/^!\[(.*?)\]\((.*?)\)$/);
    if (imgBlockMatch) {
      flushList();
      const [, altText, imgUrl] = imgBlockMatch;
      renderedBlocks.push(
        <div key={`img-block-${renderedBlocks.length}-${i}`} className="chat-image-block">
          <img
            src={imgUrl}
            alt={altText || "SR University Placement Highlights"}
            className="chat-embedded-image"
            loading="lazy"
            onClick={() => window.open(imgUrl, "_blank")}
          />
          {altText && <span className="chat-image-caption">{altText}</span>}
        </div>
      );
      i++;
      continue;
    }

    // 10. Empty line / Paragraph
    if (!trimmed) {
      // A blank line inside a list or a run of steps does not end it; between paragraphs the spacing comes
      // from the stylesheet (one consistent gap), so blank lines render nothing.
      const next = lines.slice(i + 1).find((l) => l.trim());
      const nextT = (next || "").trim();
      const continuesList = currentList.length > 0 && /^(?:•|- |\* )/.test(nextT);
      const continuesSteps = currentSteps.length > 0 && /^\d+[.)]\s+/.test(nextT);
      if (!continuesList && !continuesSteps) flushList();
      i++;
      continue;
    }
    flushList();
    // A short line that is bold from end to end ("**Hostel Facilities**") is a section title: shown as one.
    const boldTitle = trimmed.match(/^\*\*([^*]{2,48})\*\*:?$/);
    if (boldTitle && boldTitle[1].trim().split(/\s+/).length <= 7 && !/[.?!]$/.test(boldTitle[1].trim())) {
      renderedBlocks.push(
        <h3 key={`bt-${renderedBlocks.length}-${i}`} className="chat-heading chat-h3">
          {formatInline(boldTitle[1].trim())}
        </h3>
      );
      i++;
      continue;
    }
    paragraphIdx.push(renderedBlocks.length);
    renderedBlocks.push(
      <p key={`p-${renderedBlocks.length}-${i}`} className="chat-paragraph">
        {formatInline(rawLine)}
      </p>
    );
    i++;
  }

  flushList();

  // The first block, when it is a paragraph followed by more content, is the direct answer (lead); a last
  // paragraph that asks the student something is the follow-up line, set apart from the answer.
  if (!isStreaming && renderedBlocks.length > 1) {
    const first = paragraphIdx[0];
    if (first === 0) {
      const el = renderedBlocks[0] as React.ReactElement<{ className?: string }>;
      renderedBlocks[0] = React.cloneElement(el, { className: "chat-paragraph chat-lead" });
    }
    const last = paragraphIdx[paragraphIdx.length - 1];
    if (last === renderedBlocks.length - 1 && last !== 0) {
      const el = renderedBlocks[last] as React.ReactElement<{ className?: string; children?: React.ReactNode }>;
      const lastLine = lines.filter((l) => l.trim()).pop() || "";
      if (/\?\s*\**\s*$/.test(lastLine.trim())) {
        renderedBlocks[last] = React.cloneElement(el, { className: "chat-paragraph chat-followup" });
      }
    }
  }

  return (
    <div className="markdown-content">
      {renderedBlocks}
      {isStreaming && <span className="streaming-caret" aria-hidden="true" />}
    </div>
  );
}
