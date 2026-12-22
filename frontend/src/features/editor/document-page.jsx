import {useMemo, useState} from 'react';
import {ErrorNote, FormatBadge, Skeleton} from '../../components/feedback.jsx';
import Icon from '../../components/icon.jsx';
import {get} from '../../lib/api.js';
import {useLoad} from '../../lib/use-load.js';
import ActivityPanel from './activity-panel.jsx';
import AssistantPanel from './assistant-panel.jsx';
import DocumentSheet from './document-sheet.jsx';
import HistoryPanel from './history-panel.jsx';
import PeoplePanel from './people-panel.jsx';
import ReviewPanel from './review-panel.jsx';

const TABS = {
  owner: ['assistant', 'review', 'history', 'people', 'activity'],
  reviewer: ['review', 'history'],
  reader: ['history'],
};
const TAB_LABELS = {document: 'Document', assistant: 'Assistant', review: 'Review', history: 'Versions', people: 'People', activity: 'Activity'};
const MAX_SELECTED = 20; // The API's limit for one request.

export default function DocumentPage({id}) {
  const base = `/documents/${id}`;
  const [tab, setTab] = useState(null);
  const [onDocument, setOnDocument] = useState(true); // Small screens show one side at a time.
  const [selected, setSelected] = useState([]);
  const [previousTexts, setPreviousTexts] = useState(null);

  const page = useLoad(base, async () => {
    const document = await get(base);
    if (document.access === 'reader') return {document};
    const [content, changes] = await Promise.all([get(`${base}/content`), get(`${base}/changes?limit=100`)]);
    return {document, content, changes: changes.items};
  });
  const {document, content, changes} = page.data ?? {};
  const openChanges = useMemo(
    () => (changes ?? []).filter((change) => change.status === 'proposed' || change.status === 'approved'), [changes],
  );

  if (!page.data) {
    return (
      <main className="page">
        <a className="back" href="#/"><Icon name="back" />Documents</a>
        <ErrorNote error={page.error} onRetry={page.reload} />
        {!page.error && <Skeleton lines={8} />}
      </main>
    );
  }

  const isOwner = document.access === 'owner';
  const tabs = TABS[document.access];
  const current = tab ?? tabs[0];
  const show = (name) => { setTab(name); setOnDocument(false); };
  const toggle = (index) => setSelected((old) => {
    if (old.includes(index)) return old.filter((item) => item !== index);
    return old.length < MAX_SELECTED ? [...old, index].sort((a, b) => a - b) : old;
  });
  // A new version may have moved the paragraphs: drop the selection and mark what is different.
  const onNewVersion = async () => {
    setPreviousTexts(new Set(content.blocks.map((block) => block.text)));
    setSelected([]);
    await page.reload();
  };
  const shared = {base, document, content, reload: page.reload, onNewVersion};
  const panels = {
    assistant: <AssistantPanel {...shared} selected={selected} onProposed={async () => { await page.reload(); show('review'); }} />,
    review: <ReviewPanel {...shared} changes={changes} />,
    history: <HistoryPanel {...shared} />,
    people: <PeoplePanel base={base} />,
    activity: <ActivityPanel base={base} version={document.latestVersion} />,
  };

  return (
    <main className="workspace">
      <header className="document-head">
        <a className="back" href="#/"><Icon name="back" /><span>Documents</span></a>
        <h1>{document.title}</h1>
        <FormatBadge format={document.format} />
        {content && <span className="version-label">Version {content.versionNumber}</span>}
        {!isOwner && <span className="hint">Owner: {document.owner}</span>}
      </header>
      <ErrorNote error={page.error} onRetry={page.reload} />
      <div className={`split ${content && onDocument ? 'show-document' : 'show-panel'} ${content ? '' : 'split-single'}`}>
        {content && (
          <DocumentSheet
            content={content} openChanges={openChanges} selected={selected} previousTexts={previousTexts}
            onToggle={isOwner ? toggle : null} onOpenReview={() => show('review')}
          />
        )}
        <aside className="panel">
          <div className="panel-body" id="panel" role="tabpanel" aria-label={TAB_LABELS[current]}>
            {/* The assistant stays mounted so a running request survives a change of tab. */}
            {isOwner && <div hidden={current !== 'assistant'}>{panels.assistant}</div>}
            {current !== 'assistant' && panels[current]}
          </div>
        </aside>
        <div className="tabs" role="tablist" aria-label="Document tools">
          {content && (
            <button
              type="button" role="tab" className="tab-document" aria-selected={onDocument} onClick={() => setOnDocument(true)}
            >{TAB_LABELS.document}</button>
          )}
          {tabs.map((name) => (
            <button
              key={name} type="button" role="tab" aria-controls="panel" aria-selected={current === name}
              className={content && onDocument ? 'is-behind' : ''} onClick={() => show(name)}
            >
              {TAB_LABELS[name]}
              {name === 'review' && openChanges.length > 0 && <span className="count">{openChanges.length}</span>}
            </button>
          ))}
        </div>
        {isOwner && onDocument && selected.length > 0 && (
          <div className="selection-bar">
            <span>{selected.length} selected</span>
            <button type="button" className="button-main" onClick={() => show('assistant')}>Ask the assistant</button>
          </div>
        )}
      </div>
    </main>
  );
}
