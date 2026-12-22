import {Empty} from '../../components/feedback.jsx';
import ChangeCard from './change-card.jsx';

export default function ReviewPanel({base, document, content, changes, reload, onNewVersion}) {
  const canApply = document.access === 'owner';
  const card = (change) => (
    <ChangeCard key={change.id} {...{base, change, canApply, reload, onNewVersion}} blocks={content.blocks} />
  );
  // Approved first: they are one click from being done. Corrections read in document order.
  const open = changes
    .filter((change) => change.status === 'approved' || change.status === 'proposed')
    .sort((a, b) => a.status.localeCompare(b.status) || a.id - b.id);
  const closed = changes.filter((change) => !open.includes(change));
  return (
    <>
      <h2>Waiting for you</h2>
      {open.length > 0 ? open.map(card) : (
        <Empty title="Nothing to review">
          {canApply ? 'Ask the assistant, check the grammar or propose your own edit. Every change waits here for approval.' : 'Changes appear here when the owner proposes them.'}
        </Empty>
      )}
      {closed.length > 0 && (
        <details className="closed"><summary>Earlier decisions ({closed.length})</summary>{closed.map(card)}</details>
      )}
    </>
  );
}
