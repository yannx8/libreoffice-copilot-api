/**
 * Word-level difference between two texts: [{type: 'same' | 'removed' | 'added', text}].
 * A text that is mostly rewritten comes back as one removed and one added part, because scattered words are unreadable.
 */
export function diffWords(before, after) {
  const a = before.match(/\s+|[^\s]+/g) ?? [];
  const b = after.match(/\s+|[^\s]+/g) ?? [];
  // common[i][j]: length of the longest common sequence of a[i..] and b[j..].
  const common = Array.from({length: a.length + 1}, () => new Uint16Array(b.length + 1));
  for (let i = a.length - 1; i >= 0; i--) {
    for (let j = b.length - 1; j >= 0; j--) {
      common[i][j] = a[i] === b[j] ? common[i + 1][j + 1] + 1 : Math.max(common[i + 1][j], common[i][j + 1]);
    }
  }
  const parts = [];
  const add = (type, text) => {
    if (parts.at(-1)?.type === type) parts.at(-1).text += text;
    else parts.push({type, text});
  };
  let i = 0;
  let j = 0;
  while (i < a.length || j < b.length) {
    if (i < a.length && j < b.length && a[i] === b[j]) {
      add('same', a[i++]);
      j++;
    } else if (j === b.length || (i < a.length && common[i + 1][j] >= common[i][j + 1])) add('removed', a[i++]);
    else add('added', b[j++]);
  }
  const words = (text) => text.match(/\S+/g)?.length ?? 0;
  const kept = parts.reduce((total, part) => total + (part.type === 'same' ? words(part.text) : 0), 0);
  if (before && after && kept < Math.max(words(before), words(after)) / 2) {
    return [{type: 'removed', text: before}, {type: 'added', text: after}];
  }
  return parts;
}
