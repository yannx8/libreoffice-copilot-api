import {useState} from 'react';
import {ErrorNote} from '../../components/feedback.jsx';
import {post} from '../../lib/api.js';
import {STYLES} from '../../lib/labels.js';
import {useAction} from '../../lib/use-load.js';

const KINDS = {
  replace_text: {label: 'Rewrite the paragraph', target: true},
  find_replace: {label: 'Find and replace'},
  apply_style: {label: 'Change the style', target: true, writer: true},
  insert_paragraphs: {label: 'Add a heading or paragraph', target: true, writer: true},
  insert_table: {label: 'Add a table', target: true, writer: true},
  insert_page_numbers: {label: 'Add page numbers', writer: true},
};
const StyleSelect = () => (
  <label>Style<select name="style">{Object.entries(STYLES).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
);

function buildOperation(kind, form, blockIndex) {
  const value = (name) => form.get(name);
  switch (kind) {
    case 'replace_text': return {type: kind, blockIndex, text: value('text')};
    case 'find_replace': return {type: kind, find: value('find'), replace: value('replace')};
    case 'apply_style': return {type: kind, blockIndex, style: value('style')};
    case 'insert_paragraphs': return {type: kind, blockIndex, paragraphs: [{style: value('style'), text: value('text')}]};
    case 'insert_table': {
      const rows = value('rows').split(/\r?\n/).filter((line) => line.trim()).map((line) => line.split(';').map((cell) => cell.trim()));
      const width = Math.max(...rows.map((row) => row.length));
      return {type: kind, blockIndex, rows: rows.map((row) => [...row, ...Array(width - row.length).fill('')])};
    }
    default: return {type: kind};
  }
}

export default function ManualEdit({base, content, writer, selected, onProposed}) {
  const [kind, setKind] = useState('replace_text');
  const {busy, error, run} = useAction();
  const index = selected.at(-1);
  const missingTarget = KINDS[kind].target && index === undefined;
  const submit = (event) => {
    event.preventDefault();
    const operation = buildOperation(kind, new FormData(event.currentTarget), index);
    run('propose', async () => {
      await post(`${base}/changes`, {versionNumber: content.versionNumber, operation});
      await onProposed();
    });
  };
  return (
    <form className="tool" onSubmit={submit}>
      <h2>Edit it yourself</h2>
      <label>What to do
        <select value={kind} onChange={(event) => setKind(event.target.value)}>
          {Object.entries(KINDS).filter(([, item]) => writer || !item.writer).map(([name, item]) => <option key={name} value={name}>{item.label}</option>)}
        </select>
      </label>
      {KINDS[kind].target && <p className="hint">{missingTarget ? 'Select a paragraph first.' : `Applies to: ${content.blocks[index]?.location}`}</p>}
      {kind === 'replace_text' && !missingTarget && (
        <label>New text<textarea key={index} name="text" rows={4} maxLength={5000} defaultValue={content.blocks[index]?.text} /></label>
      )}
      {kind === 'find_replace' && (
        <><label>Find<input name="find" maxLength={200} required /></label><label>Replace with<input name="replace" maxLength={500} /></label></>
      )}
      {(kind === 'apply_style' || kind === 'insert_paragraphs') && <StyleSelect />}
      {kind === 'insert_paragraphs' && <label>Text<input name="text" maxLength={5000} required /></label>}
      {kind === 'insert_table' && (
        <label>Rows<textarea name="rows" rows={4} required placeholder={'Item; Cost\nScanners; 2,100,000'} />
          <span className="hint">One row per line, cells separated by a semicolon. The first row is the header.</span>
        </label>
      )}
      <ErrorNote error={error} />
      <button disabled={missingTarget || Boolean(busy)}>{busy ? 'Saving…' : 'Propose this edit'}</button>
    </form>
  );
}
