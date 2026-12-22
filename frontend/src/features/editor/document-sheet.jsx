import {useMemo} from 'react';
import {plural} from '../../lib/labels.js';

const styleClass = (style) => `text-${(style ?? 'body').toLowerCase().replaceAll(' ', '-')}`;

/** Underline the open grammar corrections. The API counts characters, JavaScript counts UTF-16 units. */
function markCorrections(text, changes) {
  const characters = Array.from(text);
  const marks = changes
    .filter(({source, operation, originalText}) => (
      source === 'languagetool' && characters.slice(operation.start, operation.end).join('') === originalText
    ))
    .sort((a, b) => a.operation.start - b.operation.start);
  const parts = [];
  let position = 0;
  for (const {id, rationale, operation} of marks) {
    if (operation.start < position) continue;
    parts.push(characters.slice(position, operation.start).join(''));
    parts.push(<mark key={id} className="grammar" title={rationale}>{characters.slice(operation.start, operation.end).join('')}</mark>);
    position = operation.end;
  }
  return [...parts, characters.slice(position).join('')];
}

export default function DocumentSheet({content, openChanges, selected, previousTexts, onToggle, onOpenReview}) {
  const byBlock = useMemo(() => Map.groupBy(openChanges, (change) => change.operation.blockIndex), [openChanges]);
  return (
    <section className="desk" aria-label="Document">
      {onToggle && <p className="hint desk-hint">Select the paragraphs you want to work on.</p>}
      <ol className="sheet">
        {content.blocks.length === 0 && <li className="hint">This document has no text.</li>}
        {content.blocks.map((block) => {
          const changes = byBlock.get(block.index) ?? [];
          const isChanged = previousTexts && !previousTexts.has(block.text);
          const selectable = onToggle && block.kind !== 'value';
          const body = (
            <>
              {(block.kind !== 'paragraph' || !block.style) && <span className="location">{block.location}</span>}
              <span className={`block-text ${styleClass(block.style)}`}>
                {block.text ? markCorrections(block.text, changes) : <span className="hint">Empty paragraph</span>}
              </span>
            </>
          );
          return (
            <li key={block.index} className={`block ${selected.includes(block.index) ? 'is-selected' : ''} ${isChanged ? 'is-changed' : ''}`}>
              {selectable ? (
                <label className="block-line">
                  <input type="checkbox" checked={selected.includes(block.index)} onChange={() => onToggle(block.index)} />
                  {body}
                </label>
              ) : <div className="block-line">{body}</div>}
              {changes.length > 0 && (
                <button type="button" className="block-flag" onClick={onOpenReview}>{plural(changes.length, 'proposal')}</button>
              )}
              {isChanged && <span className="visually-hidden">Changed in this version</span>}
            </li>
          );
        })}
      </ol>
    </section>
  );
}
