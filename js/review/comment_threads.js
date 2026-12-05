/**
 * Inline Code Review Comment Rendering, Bot Suggestions, Patch Application, & Suppressions (`comment_threads.js`).
 *
 * Shared 100% byte-identically across `hardware` (`SHUB`) and `firmware` (`XERXES`)
 * Code Review workstations. Zero browser globals: all DOM construction, syntax
 * highlighting, and HTTP requests flow through an explicit `RuntimeContext` (`ctx`).
 */

import { bindDelegatedEvent, createEl } from "../core/dom.js";
import { escapeHtml, sanitizeAuthor } from "../core/sanitize.js";
import { highlightCodeBlock } from "../diff/diff_engine.js";

const FILE_REF_REGEX =
  /(@\[([^\]]+)\]|(?:^|(?<=\s))@([a-zA-Z0-9_./\\-]+(?::L?\d+(?:-L?\d+)?)?))/g;
const TRAILING_PUNCT_REGEX = /[.,;:!?)]+$/;
const FENCED_CODE_REGEX = /```(\w*)\r?\n([\s\S]*?)```/g;
const INLINE_CODE_REGEX = /`([^`\r\n]+)`/g;
const CLOSED_CARD_OPACITY = "0.72";
const BOT_AUTHOR_NAMES = Object.freeze(["SHUB", "XERXES", "BOT"]);

/**
 * Canonical lifecycle statuses for Code Review comments.
 */
export const COMMENT_STATUS = Object.freeze({
  OPEN: "OPEN",
  RESOLVED: "RESOLVED",
  CLOSED: "CLOSED",
  REJECTED: "REJECTED",
});

/**
 * Canonical suppression scopes for bot review findings.
 */
export const SUPPRESS_SCOPE = Object.freeze({
  LINE: "LINE",
  FILE: "FILE",
  DOC_RULE: "DOC_RULE",
});

/**
 * Normalize the lifecycle status of a review comment (`OPEN`, `RESOLVED`, `CLOSED`, or `REJECTED`).
 *
 * Falls back to `comment.resolved ? "RESOLVED" : "OPEN"` when `comment.status` is absent.
 *
 * @param {object|null|undefined} comment - Review comment model.
 * @returns {string} `"OPEN"` | `"RESOLVED"` | `"CLOSED"` | `"REJECTED"`.
 */
export function resolveCommentStatus(comment) {
  if (!comment) {
    return COMMENT_STATUS.OPEN;
  }
  const raw = String(comment.status || "").trim().toUpperCase();
  if (raw === COMMENT_STATUS.REJECTED) {
    return COMMENT_STATUS.REJECTED;
  }
  if (raw === COMMENT_STATUS.CLOSED) {
    return COMMENT_STATUS.CLOSED;
  }
  if (raw === COMMENT_STATUS.RESOLVED) {
    return COMMENT_STATUS.RESOLVED;
  }
  if (raw === COMMENT_STATUS.OPEN) {
    return comment.resolved ? COMMENT_STATUS.RESOLVED : COMMENT_STATUS.OPEN;
  }
  return comment.resolved ? COMMENT_STATUS.RESOLVED : COMMENT_STATUS.OPEN;
}

/**
 * Determine whether `comment` was authored by an automated diff-review bot (`SHUB` / `XERXES`).
 *
 * @param {object|null|undefined} comment - Review comment model.
 * @returns {boolean} True when the comment is a bot finding.
 */
export function isBotComment(comment) {
  if (!comment || typeof comment !== "object") {
    return false;
  }
  if (comment.is_bot) {
    return true;
  }
  if (comment.rule_id && String(comment.rule_id).trim()) {
    return true;
  }
  const upperAuthor = String(comment.author || "").trim().toUpperCase();
  return BOT_AUTHOR_NAMES.includes(upperAuthor);
}

/**
 * Determine whether `comment` should be displayed in active diff/file views.
 *
 * `OPEN` and `RESOLVED` comments are visible by default; `CLOSED` and `REJECTED`
 * comments are hidden unless `showClosed` is enabled. When `botOnly` is enabled,
 * only bot-authored findings are shown.
 *
 * @param {object|null|undefined} comment - Review comment model.
 * @param {boolean} [showClosed] - Whether closed/rejected comments should be shown.
 * @param {boolean} [botOnly] - Whether to restrict to bot findings only.
 * @returns {boolean} True when comment should be displayed.
 */
export function isCommentVisible(comment, showClosed = false, botOnly = false) {
  if (botOnly && !isBotComment(comment)) {
    return false;
  }
  if (showClosed) {
    return true;
  }
  const status = resolveCommentStatus(comment);
  return status !== COMMENT_STATUS.CLOSED && status !== COMMENT_STATUS.REJECTED;
}

/**
 * Resolve badge CSS class and display label for a comment lifecycle status.
 *
 * @param {string} status - `"OPEN"` | `"RESOLVED"` | `"CLOSED"` | `"REJECTED"`.
 * @returns {{badgeClass: string, displayLabel: string}}
 */
export function resolveStatusBadge(status) {
  const upper = String(status || "").toUpperCase();
  switch (upper) {
    case COMMENT_STATUS.RESOLVED:
      return { badgeClass: "quake-badge-green", displayLabel: "RESOLVED" };
    case COMMENT_STATUS.CLOSED:
      return { badgeClass: "quake-badge-default", displayLabel: "CLOSED" };
    case COMMENT_STATUS.REJECTED:
      return { badgeClass: "quake-badge-rejected", displayLabel: "REJECTED" };
    default:
      return { badgeClass: "quake-badge-amber", displayLabel: "OPEN" };
  }
}

/**
 * Reverse basic HTML entity escaping inside fenced code blocks prior to syntax highlighting.
 *
 * @param {string} str - Escaped HTML text.
 * @returns {string} Raw code string.
 */
export function unescapeHtml(str) {
  if (!str) {
    return "";
  }
  return String(str)
    .replace(/&amp;/g, "&")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"')
    .replace(/&#039;/g, "'");
}

/**
 * Convert `@path/to/file.py:42` and `@[path/to/file.py:42]` references in already-escaped
 * comment prose into delegated `.quake-file-ref` elements with `data-action="goto-ref"`
 * (zero inline `onclick=` attributes).
 *
 * @param {string} escapedText - HTML-escaped prose text.
 * @returns {string} HTML string with interactive `.quake-file-ref` spans.
 */
export function parseFileReferences(escapedText) {
  if (!escapedText) {
    return "";
  }
  return String(escapedText).replace(
    FILE_REF_REGEX,
    (match, _full, bracketed, plain) => {
      let trailingPunct = "";
      let rawRef = bracketed || plain;
      if (plain) {
        const punctMatch = plain.match(TRAILING_PUNCT_REGEX);
        if (punctMatch) {
          trailingPunct = punctMatch[0];
          rawRef = plain.slice(0, -trailingPunct.length);
        }
      }
      if (!rawRef) {
        return match;
      }
      if (plain && !(rawRef.includes("/") || rawRef.includes(".") || rawRef.includes(":"))) {
        return match;
      }

      const trimmed = rawRef.trim();
      let filePart = trimmed;
      let linePart = null;
      if (trimmed.includes(":")) {
        const colonIdx = trimmed.indexOf(":");
        filePart = trimmed.slice(0, colonIdx);
        const rawLine = trimmed.slice(colonIdx + 1).replace(/^L/i, "");
        const parsedLine = Number.parseInt(rawLine, 10);
        if (Number.isFinite(parsedLine) && parsedLine > 0) {
          linePart = parsedLine;
        }
      }

      const unescapedFile = unescapeHtml(filePart);
      const unescapedTrimmed = unescapeHtml(trimmed);
      const safeFileAttr = escapeHtml(unescapedFile);
      const safeLabel = escapeHtml(unescapedTrimmed);
      const lineAttr = linePart !== null ? ` data-line="${linePart}"` : "";
      return `<span class="quake-file-ref" data-action="goto-ref" data-file="${safeFileAttr}"${lineAttr} title="Jump to @${safeLabel}">📁 @${safeLabel}</span>${trailingPunct}`;
    },
  );
}

/**
 * Render a Markdown-lite review comment body safely into HTML:
 * - Escapes raw HTML tags to prevent XSS
 * - Syntax-highlights fenced ```` ```lang ```` code blocks via `highlightCodeBlock`
 * - Preserves inline `` `code` `` spans
 * - Converts `@file:line` references into delegated `.quake-file-ref` spans
 *
 * @param {import("../core/runtime_context.js").RuntimeContext} ctx - Runtime context.
 * @param {string} text - Raw comment Markdown text.
 * @param {string} [defaultLang] - Fallback language for unlabeled fenced blocks.
 * @returns {string} Safe HTML fragment.
 */
export function renderCommentBody(ctx, text, defaultLang = "plaintext") {
  if (!text) {
    return "";
  }
  let html = escapeHtml(text);
  const codeBlocks = [];

  html = html.replace(FENCED_CODE_REGEX, (_match, lang, code) => {
    const unescaped = unescapeHtml(code);
    const highlighted = highlightCodeBlock(ctx, unescaped, lang || defaultLang);
    const token = `__CR_CODE_BLOCK_${codeBlocks.length}__`;
    codeBlocks.push(`<pre class="hljs comment-code-block"><code>${highlighted}</code></pre>`);
    return token;
  });

  const inlineCodes = [];
  html = html.replace(INLINE_CODE_REGEX, (_match, code) => {
    const token = `__CR_INLINE_CODE_${inlineCodes.length}__`;
    inlineCodes.push(`<code class="comment-inline-code">${code}</code>`);
    return token;
  });

  html = parseFileReferences(html);

  for (let idx = 0; idx < inlineCodes.length; idx += 1) {
    html = html.replace(`__CR_INLINE_CODE_${idx}__`, inlineCodes[idx]);
  }
  for (let idx = 0; idx < codeBlocks.length; idx += 1) {
    html = html.replace(`__CR_CODE_BLOCK_${idx}__`, codeBlocks[idx]);
  }

  return html;
}

/**
 * Resolve badge CSS class and display label for a comment severity string.
 *
 * @param {string} severity - `"MUST_FIX"` | `"PROPOSAL"` | `"NIT"`.
 * @returns {{badgeClass: string, displayLabel: string}}
 */
export function resolveSeverityBadge(severity) {
  const upper = String(severity || "").toUpperCase();
  switch (upper) {
    case "MUST_FIX":
      return { badgeClass: "quake-badge-red", displayLabel: "MUST FIX" };
    case "PROPOSAL":
      return { badgeClass: "quake-badge-gold", displayLabel: "PROPOSAL" };
    default:
      return { badgeClass: "quake-badge-cyan", displayLabel: "NIT" };
  }
}

/**
 * Build a syntax-colored unified diff preview element for a comment's `suggested_patch`.
 *
 * @param {import("../core/runtime_context.js").RuntimeContext} ctx - Runtime context.
 * @param {string} patchText - Unified diff patch string.
 * @returns {HTMLElement} `.inline-comment-patch-box` element.
 */
export function renderUnifiedPatchPreview(ctx, patchText) {
  const rawLines = String(patchText || "").replace(/\r\n/g, "\n").split("\n");
  const lineEls = [];
  for (const line of rawLines) {
    if (!line && lineEls.length === rawLines.length - 1) {
      continue;
    }
    let lineClass = "patch-line patch-line-ctx";
    if (line.startsWith("+++") || line.startsWith("---")) {
      lineClass = "patch-line patch-line-header";
    } else if (line.startsWith("@@")) {
      lineClass = "patch-line patch-line-hunk";
    } else if (line.startsWith("+")) {
      lineClass = "patch-line patch-line-add";
    } else if (line.startsWith("-")) {
      lineClass = "patch-line patch-line-del";
    }
    lineEls.push(
      createEl(ctx, "div", {
        className: lineClass,
        text: line,
      }),
    );
  }
  return createEl(ctx, "div", {
    className: "inline-comment-patch-box",
    children: [
      createEl(ctx, "div", {
        className: "snippet-label",
        text: "SUGGESTED PATCH:",
      }),
      createEl(ctx, "div", {
        className: "patch-lines",
        children: lineEls,
      }),
    ],
  });
}

/**
 * Build a `.inline-comment-card` DOM element for an inline diff comment with delegated
 * lifecycle status (`Resolve`, `Reject`, `Close`, `Reopen`), Bot Patch (`Accept Patch`,
 * `Accept & Amend`), `🔇 Suppress` (`Line`, `File`, `Docs`), Edit, Delete, and `@file:line` handlers.
 *
 * @param {import("../core/runtime_context.js").RuntimeContext} ctx - Runtime context.
 * @param {object} comment - Review comment model.
 * @param {object} [options] - Card rendering options.
 * @param {string} [options.language] - Active file language for snippet/code highlighting.
 * @param {Array<string>} [options.authorBlacklist] - Dynamic personal tokens to redact.
 * @param {string} [options.botName] - Repository bot persona name (`"SHUB"` | `"XERXES"`).
 * @param {string} [options.botIcon] - Bot avatar SVG asset URL.
 * @param {boolean} [options.canAmendHead] - True when viewing `HEAD` so `Accept & Amend` is available.
 * @param {Function|null} [options.onStatusChange] - `(commentId, newStatus) => void` callback.
 * @param {Function|null} [options.onApplyPatch] - `(commentId, amend) => void` callback.
 * @param {Function|null} [options.onSuppress] - `(commentId, scope, reason) => void` callback.
 * @param {Function|null} [options.onEdit] - `(commentId) => void` callback.
 * @param {Function|null} [options.onDelete] - `(commentId) => void` callback.
 * @param {Function|null} [options.onGotoRef] - `(filePath, lineNo) => void` callback.
 * @returns {HTMLElement} Rendered `.inline-comment-card` element.
 */
export function createInlineCommentCard(ctx, comment, options = {}) {
  const language = options.language || "plaintext";
  const blacklist = options.authorBlacklist || [];
  const { badgeClass, displayLabel } = resolveSeverityBadge(comment.severity);
  const commentStatus = resolveCommentStatus(comment);
  const { badgeClass: statusBadgeClass, displayLabel: statusLabel } =
    resolveStatusBadge(commentStatus);
  const isBot = isBotComment(comment);
  const hasPatch = Boolean(comment.suggested_patch && String(comment.suggested_patch).trim());

  const startLine = Number(comment.start_line || 1);
  const endLine = Number(comment.end_line || startLine);
  const rangeText = startLine !== endLine ? `Lines L${startLine}-L${endLine}` : `Lines L${startLine}`;

  const safeAuthor = sanitizeAuthor(comment.author, blacklist);
  const botPersona = String(options.botName || safeAuthor || "BOT");
  const createdRaw = String(comment.created_at || "");
  const timePart = createdRaw.length >= 19 ? ` (${createdRaw.slice(11, 19)})` : "";
  const cidStr = String(comment.id || "");

  const actionButtons = [];
  if (commentStatus === COMMENT_STATUS.OPEN) {
    if (hasPatch) {
      actionButtons.push(
        createEl(ctx, "button", {
          className: "quake-btn quake-btn-green",
          style: { padding: "1px 6px", fontSize: "8px" },
          attrs: {
            type: "button",
            title: "Apply suggested patch to working tree and mark RESOLVED",
          },
          dataset: {
            action: "apply-comment-patch",
            commentId: cidStr,
          },
          text: "✓ Accept Patch",
        }),
      );
      if (options.canAmendHead) {
        actionButtons.push(
          createEl(ctx, "button", {
            className: "quake-btn quake-btn-gold",
            style: { padding: "1px 6px", fontSize: "8px" },
            attrs: {
              type: "button",
              title: "Apply suggested patch, amend HEAD commit, and mark RESOLVED",
            },
            dataset: {
              action: "apply-comment-patch-amend",
              commentId: cidStr,
            },
            text: "✓⚡ Accept & Amend",
          }),
        );
      }
    }
    actionButtons.push(
      createEl(ctx, "button", {
        className: "quake-btn quake-btn-green",
        style: { padding: "1px 6px", fontSize: "8px" },
        attrs: { type: "button", title: "Mark comment as RESOLVED" },
        dataset: {
          action: "set-comment-status",
          status: COMMENT_STATUS.RESOLVED,
          commentId: cidStr,
        },
        text: "Resolve ✓",
      }),
      createEl(ctx, "button", {
        className: "quake-btn quake-btn-red",
        style: { padding: "1px 6px", fontSize: "8px" },
        attrs: {
          type: "button",
          title: "Reject finding and persist dismissal fingerprint",
        },
        dataset: {
          action: "set-comment-status",
          status: COMMENT_STATUS.REJECTED,
          commentId: cidStr,
        },
        text: "✕ Reject",
      }),
    );
    if (isBot) {
      actionButtons.push(
        createEl(ctx, "button", {
          className: "quake-btn quake-btn-purple",
          style: { padding: "1px 6px", fontSize: "8px" },
          attrs: {
            type: "button",
            title: "Insert inline line, file, or documentation rule suppression pragma",
          },
          dataset: {
            action: "toggle-suppress-menu",
            commentId: cidStr,
          },
          text: "🔇 Suppress ▾",
        }),
      );
    }
  } else if (commentStatus === COMMENT_STATUS.RESOLVED) {
    actionButtons.push(
      createEl(ctx, "button", {
        className: "quake-btn quake-btn-cyan",
        style: { padding: "1px 6px", fontSize: "8px" },
        attrs: { type: "button", title: "Verify and CLOSE resolved comment" },
        dataset: {
          action: "set-comment-status",
          status: COMMENT_STATUS.CLOSED,
          commentId: cidStr,
        },
        text: "Close ✓✓",
      }),
      createEl(ctx, "button", {
        className: "quake-btn quake-btn-default",
        style: { padding: "1px 6px", fontSize: "8px" },
        attrs: { type: "button", title: "Reopen comment to OPEN" },
        dataset: {
          action: "set-comment-status",
          status: COMMENT_STATUS.OPEN,
          commentId: cidStr,
        },
        text: "Reopen ↺",
      }),
    );
  } else {
    actionButtons.push(
      createEl(ctx, "button", {
        className: "quake-btn quake-btn-default",
        style: { padding: "1px 6px", fontSize: "8px" },
        attrs: { type: "button", title: "Reopen closed/rejected comment to OPEN" },
        dataset: {
          action: "set-comment-status",
          status: COMMENT_STATUS.OPEN,
          commentId: cidStr,
        },
        text: "Reopen ↺",
      }),
    );
  }

  actionButtons.push(
    createEl(ctx, "button", {
      className: "quake-btn quake-btn-default",
      style: { padding: "1px 6px", fontSize: "8px" },
      attrs: { type: "button" },
      dataset: { action: "edit-comment", commentId: cidStr },
      text: "Edit ✎",
    }),
    createEl(ctx, "button", {
      className: "quake-btn quake-btn-default",
      style: { padding: "1px 6px", fontSize: "8px" },
      attrs: { type: "button" },
      dataset: { action: "delete-comment", commentId: cidStr },
      text: "Delete ✕",
    }),
  );

  const leftBadges = [
    createEl(ctx, "span", {
      className: `quake-badge ${badgeClass}`,
      text: `[${displayLabel}]`,
    }),
    createEl(ctx, "span", {
      className: `quake-badge ${statusBadgeClass}`,
      dataset: { commentStatus },
      text: `[${statusLabel}]`,
    }),
  ];

  if (isBot) {
    const botBadgeChildren = [];
    if (options.botIcon) {
      botBadgeChildren.push(
        createEl(ctx, "img", {
          className: "bot-avatar-icon",
          attrs: { src: String(options.botIcon), alt: "", width: "12", height: "12" },
        }),
      );
    }
    botBadgeChildren.push(
      createEl(ctx, "span", {
        text: `[${safeAuthor !== "User" ? safeAuthor : botPersona}]`,
      }),
    );
    leftBadges.push(
      createEl(ctx, "span", {
        className: "quake-badge quake-badge-bot",
        children: botBadgeChildren,
      }),
    );
  }

  if (comment.rule_id && String(comment.rule_id).trim()) {
    const ruleStr = String(comment.rule_id).trim();
    const docPath = comment.doc_path ? String(comment.doc_path).trim() : "";
    if (docPath) {
      leftBadges.push(
        createEl(ctx, "span", {
          className: "quake-badge quake-badge-cyan quake-file-ref",
          attrs: { title: `Inspect rule ${ruleStr} in @${docPath}` },
          dataset: { action: "goto-ref", file: docPath },
          text: `[RULE: ${ruleStr}]`,
        }),
      );
    } else {
      leftBadges.push(
        createEl(ctx, "span", {
          className: "quake-badge quake-badge-cyan",
          text: `[RULE: ${ruleStr}]`,
        }),
      );
    }
  }

  leftBadges.push(
    createEl(ctx, "span", {
      style: { fontSize: "9px", color: "var(--quake-gold)", fontWeight: "700" },
      text: rangeText,
    }),
    createEl(ctx, "span", {
      className: "inline-comment-author",
      style: { fontSize: "8px", color: "var(--quake-text-dim)" },
      text: `by ${safeAuthor}${timePart}`,
    }),
  );

  const children = [
    createEl(ctx, "div", {
      className: "inline-comment-header",
      children: [
        createEl(ctx, "div", {
          style: { display: "flex", alignItems: "center", gap: "6px", flexWrap: "wrap" },
          children: leftBadges,
        }),
        createEl(ctx, "div", {
          style: { display: "flex", alignItems: "center", gap: "4px", flexWrap: "wrap" },
          children: actionButtons,
        }),
      ],
    }),
  ];

  let suppressBarEl = null;
  let suppressReasonInput = null;
  if (isBot && commentStatus === COMMENT_STATUS.OPEN) {
    suppressReasonInput = createEl(ctx, "input", {
      className: "quake-input suppress-reason-input",
      attrs: {
        type: "text",
        placeholder: "Optional suppression reason...",
      },
    });
    suppressBarEl = createEl(ctx, "div", {
      className: "inline-suppress-bar",
      style: { display: "none" },
      children: [
        createEl(ctx, "span", {
          className: "suppress-bar-label",
          text: "SUPPRESS PRAGMA:",
        }),
        suppressReasonInput,
        createEl(ctx, "button", {
          className: "quake-btn quake-btn-default",
          style: { padding: "1px 6px", fontSize: "8px" },
          attrs: {
            type: "button",
            title: "Insert inline bot-review: ignore[RULE_ID] on target line",
          },
          dataset: {
            action: "confirm-suppress",
            scope: SUPPRESS_SCOPE.LINE,
            commentId: cidStr,
          },
          text: "Suppress Line",
        }),
        createEl(ctx, "button", {
          className: "quake-btn quake-btn-default",
          style: { padding: "1px 6px", fontSize: "8px" },
          attrs: {
            type: "button",
            title: "Insert file-level bot-review: ignore-file[RULE_ID] at top of file",
          },
          dataset: {
            action: "confirm-suppress",
            scope: SUPPRESS_SCOPE.FILE,
            commentId: cidStr,
          },
          text: "Suppress File",
        }),
        createEl(ctx, "button", {
          className: "quake-btn quake-btn-purple",
          style: { padding: "1px 6px", fontSize: "8px" },
          attrs: {
            type: "button",
            title: "Add <!-- bot-review: disable --> to the rule section in Markdown docs",
          },
          dataset: {
            action: "confirm-suppress",
            scope: SUPPRESS_SCOPE.DOC_RULE,
            commentId: cidStr,
          },
          text: "Suppress in Docs",
        }),
      ],
    });
    children.push(suppressBarEl);
  }

  if (comment.code_snippet) {
    const highlightedSnippet = highlightCodeBlock(ctx, String(comment.code_snippet), language);
    const snippetPre = createEl(ctx, "pre", { className: "hljs snippet-pre" });
    snippetPre.innerHTML = `<code>${highlightedSnippet}</code>`;
    children.push(
      createEl(ctx, "div", {
        className: "inline-comment-snippet",
        children: [
          createEl(ctx, "div", { className: "snippet-label", text: "SNIPPET:" }),
          snippetPre,
        ],
      }),
    );
  }

  const bodyEl = createEl(ctx, "div", { className: "inline-comment-body" });
  bodyEl.innerHTML = renderCommentBody(ctx, String(comment.body || ""), language);
  children.push(bodyEl);

  if (hasPatch) {
    children.push(renderUnifiedPatchPreview(ctx, String(comment.suggested_patch)));
  }

  if (comment.resolution_notes && String(comment.resolution_notes).trim()) {
    const notesColor =
      commentStatus === COMMENT_STATUS.REJECTED ? "var(--quake-red)" : "var(--quake-green)";
    const notesPrefix =
      commentStatus === COMMENT_STATUS.REJECTED ? "Rejected:" : "Resolution:";
    const notesEl = createEl(ctx, "div", {
      className: "inline-comment-resolution",
      style: {
        marginTop: "6px",
        paddingTop: "4px",
        borderTop: "1px dashed var(--quake-border)",
        fontSize: "9px",
        color: notesColor,
      },
    });
    notesEl.innerHTML = `<strong>${notesPrefix}</strong> ${renderCommentBody(
      ctx,
      String(comment.resolution_notes).trim(),
      language,
    )}`;
    children.push(notesEl);
  }

  const isDimmed =
    commentStatus === COMMENT_STATUS.CLOSED || commentStatus === COMMENT_STATUS.REJECTED;
  const cardStyle = isDimmed ? { opacity: CLOSED_CARD_OPACITY } : undefined;
  const cardClasses = ["inline-comment-card"];
  if (isBot) {
    cardClasses.push("bot-comment-card");
  }
  const card = createEl(ctx, "div", {
    className: cardClasses.join(" "),
    style: cardStyle,
    dataset: {
      commentId: cidStr,
      commentStatus,
      isBot: isBot ? "1" : "0",
    },
    children,
  });

  // Prevent clicks inside comment cards from bubbling up to diff row selection
  card.addEventListener("click", (event) => {
    event.stopPropagation();
  });

  bindDelegatedEvent(card, "click", "[data-action]", (event, actionEl) => {
    event.stopPropagation();
    const action = actionEl.dataset.action;
    if (action === "set-comment-status" && typeof options.onStatusChange === "function") {
      options.onStatusChange(
        actionEl.dataset.commentId || cidStr,
        actionEl.dataset.status || COMMENT_STATUS.RESOLVED,
      );
    } else if (action === "apply-comment-patch" && typeof options.onApplyPatch === "function") {
      options.onApplyPatch(actionEl.dataset.commentId || cidStr, false);
    } else if (
      action === "apply-comment-patch-amend" &&
      typeof options.onApplyPatch === "function"
    ) {
      options.onApplyPatch(actionEl.dataset.commentId || cidStr, true);
    } else if (action === "toggle-suppress-menu" && suppressBarEl) {
      const nextHidden = suppressBarEl.style.display !== "none";
      suppressBarEl.style.display = nextHidden ? "none" : "flex";
      if (!nextHidden && suppressReasonInput && typeof suppressReasonInput.focus === "function") {
        suppressReasonInput.focus();
      }
    } else if (action === "confirm-suppress" && typeof options.onSuppress === "function") {
      const scope = actionEl.dataset.scope || SUPPRESS_SCOPE.LINE;
      const reason = suppressReasonInput ? String(suppressReasonInput.value || "").trim() : "";
      options.onSuppress(actionEl.dataset.commentId || cidStr, scope, reason);
    } else if (action === "edit-comment" && typeof options.onEdit === "function") {
      options.onEdit(actionEl.dataset.commentId || cidStr);
    } else if (action === "delete-comment" && typeof options.onDelete === "function") {
      options.onDelete(actionEl.dataset.commentId || cidStr);
    } else if (action === "goto-ref" && typeof options.onGotoRef === "function") {
      const targetFile = actionEl.dataset.file || "";
      const rawLine = actionEl.dataset.line;
      const parsedLine = rawLine ? Number.parseInt(rawLine, 10) : null;
      options.onGotoRef(targetFile, Number.isFinite(parsedLine) ? parsedLine : null);
    }
  });

  return card;
}

/**
 * Update the lifecycle status (`OPEN`, `RESOLVED`, `CLOSED`, `REJECTED`) of an existing
 * review comment via `POST /api/comment/status`.
 *
 * @param {import("../core/runtime_context.js").RuntimeContext} ctx - Runtime context.
 * @param {string} commentId - Target comment ID.
 * @param {string} status - `"OPEN"` | `"RESOLVED"` | `"CLOSED"` | `"REJECTED"`.
 * @param {string} [notes] - Optional resolution/rejection/reopen notes.
 * @returns {Promise<object>} Parsed JSON response.
 */
export async function updateReviewCommentStatus(ctx, commentId, status, notes = "") {
  const payload = { id: commentId, status };
  if (notes) {
    payload.notes = notes;
  }
  return ctx.postJson("/api/comment/status", payload);
}

/**
 * Run the offline local-LLM bot diff reviewer (`SHUB` / `XERXES`) via `POST /api/review/bot_run`.
 *
 * @param {import("../core/runtime_context.js").RuntimeContext} ctx - Runtime context.
 * @param {object} [params] - `{ commit, filePath, useCache }`.
 * @returns {Promise<object>} Parsed JSON bot review summary.
 */
export async function runBotReview(ctx, params = {}) {
  const payload = {
    commit: params.commit || "working",
    use_cache: params.useCache !== false,
  };
  if (params.filePath) {
    payload.file_path = params.filePath;
  }
  return ctx.postJson("/api/review/bot_run", payload);
}

/**
 * Apply one or more comment `suggested_patch` diffs via `POST /api/comment/apply_patch`.
 *
 * @param {import("../core/runtime_context.js").RuntimeContext} ctx - Runtime context.
 * @param {object} params - `{ ids, id, amend }`.
 * @returns {Promise<object>} Parsed JSON patch application outcome.
 */
export async function applyCommentPatch(ctx, params = {}) {
  const payload = {
    amend: Boolean(params.amend),
  };
  if (Array.isArray(params.ids) && params.ids.length > 0) {
    payload.ids = params.ids;
  } else if (params.id) {
    payload.id = params.id;
  }
  return ctx.postJson("/api/comment/apply_patch", payload);
}

/**
 * Insert a line, file, or documentation-level suppression pragma for a bot comment
 * via `POST /api/comment/suppress`.
 *
 * @param {import("../core/runtime_context.js").RuntimeContext} ctx - Runtime context.
 * @param {object} params - `{ id, scope, reason }`.
 * @returns {Promise<object>} Parsed JSON suppression outcome.
 */
export async function suppressReviewComment(ctx, params = {}) {
  return ctx.postJson("/api/comment/suppress", {
    id: params.id,
    scope: params.scope || SUPPRESS_SCOPE.LINE,
    reason: params.reason || "",
  });
}

/**
 * Submit a new inline or file-level review comment to `POST /api/comment`.
 *
 * @param {import("../core/runtime_context.js").RuntimeContext} ctx - Runtime context.
 * @param {object} payload - Comment creation payload.
 * @returns {Promise<object>} Parsed JSON response.
 */
export async function postReviewComment(ctx, payload) {
  return ctx.postJson("/api/comment", payload);
}

/**
 * Update an existing review comment body via `POST /api/comment/edit`.
 *
 * @param {import("../core/runtime_context.js").RuntimeContext} ctx - Runtime context.
 * @param {string} commentId - Target comment ID.
 * @param {string} newBody - Updated Markdown body.
 * @returns {Promise<object>} Parsed JSON response.
 */
export async function editReviewComment(ctx, commentId, newBody) {
  return ctx.postJson("/api/comment/edit", { id: commentId, body: newBody });
}

/**
 * Delete an existing review comment via `DELETE /api/comment?id=...`.
 *
 * @param {import("../core/runtime_context.js").RuntimeContext} ctx - Runtime context.
 * @param {string} commentId - Target comment ID.
 * @returns {Promise<object>} Parsed JSON response.
 */
export async function deleteReviewComment(ctx, commentId) {
  return ctx.fetchJson(`/api/comment?id=${encodeURIComponent(commentId)}`, {
    method: "DELETE",
  });
}
