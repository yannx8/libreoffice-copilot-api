import {useState} from 'react';
import {ErrorNote} from '../../components/feedback.jsx';
import Icon from '../../components/icon.jsx';
import {post} from '../../lib/api.js';
import {diffWords} from '../../lib/diff.js';
import {SOURCES, STATUSES, STYLES, formatDate, plural} from '../../lib/labels.js';
import {useAction} from '../../lib/use-load.js';

function describe({operation, source}, blocks) {
  const place = blocks[operation.blockIndex]?.location ?? 'the text';
  switch (operation.type) {
    case 'replace_text': return source === 'languagetool' ? `Correct ${place}` : `Rewrite ${place}`;
    case 'find_replace': return `Replace in ${plural(operation.expectedCount, 'place')}`;
    case 'insert_paragraphs': return `Add ${plural(operation.paragraphs.length, 'paragraph')} after ${place}`;
    case 'insert_table': return `Add a table after ${place}`;
    case 'apply_style': return `Make ${place} “${STYLES[operation.style]}”`;
    default: return 'Add page numbers in the footer';
  }
}

function Preview({change, replacement}) {
  const {operation, originalText, proposedText} = change;
  if (operation.type === 'insert_table') {
    const [head, ...rows] = operation.rows;
    return (
      <div className="preview preview-table"><table>
        <thead><tr>{head.map((cell, index) => <th key={index}>{cell}</th>)}</tr></thead>
        <tbody>{rows.map((row, index) => <tr key={index}>{row.map((cell, column) => <td key={column}>{cell}</td>)}</tr>)}</tbody>
      </table></div>
    );
  }
  if (operation.type === 'insert_paragraphs') {
    return (
      <div className="preview">
        {operation.paragraphs.map((item, index) => <p key={index}><ins className={`text-${item.style}`}>{item.text}</ins></p>)}
      </div>
    );
  }
  if (operation.type === 'insert_page_numbers') return null;
  if (operation.type === 'apply_style') return <p className="preview">{originalText}</p>;
  return (
    <p className="preview">
      {diffWords(originalText ?? '', replacement ?? proposedText ?? '').map((part, index) => {
        if (part.type === 'removed') return <del key={index}>{part.text}</del>;
        if (part.type === 'added') return <ins key={index}>{part.text}</ins>;
        return <span key={index}>{part.text}</span>;
      })}
    </p>
  );
}

export default function ChangeCard({base, change, blocks, canApply, reload, onNewVersion}) {
  const alternatives = change.operation.alternatives ?? [];
  const [replacement, setReplacement] = useState(change.proposedText);
  const [comment, setComment] = useState('');
  const {busy, error, run} = useAction();
  const isOpen = change.status === 'proposed';
  const decide = (decision) => run(decision, async () => {
    const body = {decision, comment: comment.trim() || null};
    if (decision === 'approved' && alternatives.length) body.replacement = replacement;
    await post(`${base}/changes/${change.id}/decision`, body);
    await reload();
  });
  const apply = () => run('apply', async () => {
    try {
      await post(`${base}/changes/${change.id}/apply`);
    } catch (problem) {
      if (problem.code === 'CHANGE_STALE') await reload();
      throw problem;
    }
    await onNewVersion();
  });
  return (
    <article className={`change change-${change.status}`}>
      <header>
        <h3>{describe(change, blocks)}</h3>
        <small>{SOURCES[change.source]} · {STATUSES[change.status]}</small>
      </header>
      <Preview change={change} replacement={isOpen ? replacement : null} />
      {change.rationale && <p className="rationale">{change.rationale}</p>}
      {isOpen && alternatives.length > 1 && (
        <fieldset className="alternatives">
          <legend>Replace with</legend>
          {alternatives.map((text) => (
            <label key={text}><input type="radio" name={`replacement-${change.id}`} checked={replacement === text} onChange={() => setReplacement(text)} />{text || '(remove it)'}</label>
          ))}
        </fieldset>
      )}
      {change.decision && (
        <p className="decision">
          {change.decision.decision === 'approved' ? 'Approved' : 'Rejected'} by {change.decision.reviewer}, {formatDate(change.decision.createdAt)}
          {change.decision.comment && <q>{change.decision.comment}</q>}
        </p>
      )}
      <ErrorNote error={error} />
      {isOpen && (
        <>
          <label className="comment">Comment (optional)<input value={comment} maxLength={1000} onChange={(event) => setComment(event.target.value)} /></label>
          <div className="actions">
            <button type="button" className="button-approve" disabled={Boolean(busy)} onClick={() => decide('approved')}><Icon name="check" />{busy === 'approved' ? 'Approving…' : 'Approve'}</button>
            <button type="button" className="button-reject" disabled={Boolean(busy)} onClick={() => decide('rejected')}><Icon name="close" />{busy === 'rejected' ? 'Rejecting…' : 'Reject'}</button>
          </div>
        </>
      )}
      {change.status === 'approved' && (canApply
        ? <button type="button" className="button-main" disabled={Boolean(busy)} onClick={apply}>{busy ? 'LibreOffice is editing…' : 'Apply to the document'}</button>
        : <p className="hint">The owner can now apply it.</p>)}
    </article>
  );
}
