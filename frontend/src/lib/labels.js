export const FORMATS = {odt: 'Writer', docx: 'Word', ods: 'Calc', odp: 'Impress'};
export const isWriter = (format) => format === 'odt' || format === 'docx';

export const STYLES = {
  body: 'Body text', title: 'Title', heading1: 'Heading 1', heading2: 'Heading 2', heading3: 'Heading 3', quotation: 'Quotation',
};

export const SOURCES = {ai: 'AI assistant', languagetool: 'LanguageTool', manual: 'Your edit'};
export const STATUSES = {
  proposed: 'Waiting for a decision', approved: 'Approved, not applied yet', rejected: 'Rejected', applied: 'Applied', stale: 'Out of date',
};

/** What to tell the user when an AI request ends without a proposal. */
export const AI_ERRORS = {
  INSTRUCTION_REFUSED: 'This request was refused. The assistant only works on document text: it cannot run commands, open files or create macros. The document was not changed.',
  AI_REFUSED: 'The assistant refused this request because it is not about writing document text. The document was not changed.',
  AI_UNAVAILABLE: 'The local AI is not running. Your document is safe. Use “Edit it yourself” or start the AI and try again.',
  AI_TIMEOUT: 'The local AI took too long. Try fewer paragraphs.',
  AI_INVALID_ANSWER: 'The AI answered in a form the app does not accept, so its answer was discarded. Try again.',
  AI_NO_PROPOSAL: 'The assistant has no change to suggest for this text.',
};
export const aiError = (code) => AI_ERRORS[code] ?? 'The assistant could not finish. The document was not changed. Try again.';

export const ACTIONS = {
  'document.created': 'created the document', 'member.set': 'shared the document',
  'ai.requested': 'asked the assistant for a proposal', 'ai.refused': 'had an unsafe request refused',
  'ai.completed': 'received an AI proposal', 'proofread.completed': 'checked the grammar',
  'change.proposed': 'proposed an edit', 'change.approved': 'approved a change', 'change.rejected': 'rejected a change',
  'change.applied': 'applied a change', 'change.stale': 'tried to apply an out-of-date change',
  'version.exported': 'exported a PDF', 'version.restored': 'restored an earlier version',
};

const DATE = new Intl.DateTimeFormat('en-GB', {day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit'});
export const formatDate = (value) => DATE.format(new Date(value));
export const plural = (count, word) => `${count} ${word}${count === 1 ? '' : 's'}`;
