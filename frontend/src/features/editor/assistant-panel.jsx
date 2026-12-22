import {useEffect, useRef, useState} from 'react';
import {ErrorNote} from '../../components/feedback.jsx';
import {get, post} from '../../lib/api.js';
import {aiError, isWriter} from '../../lib/labels.js';
import {useAction} from '../../lib/use-load.js';
import ManualEdit from './manual-edit.jsx';

const TASKS = {
  improve: {label: 'Improve the writing', hint: 'Anything to keep in mind? (optional)'},
  translate: {label: 'Translate', hint: 'Anything to keep in mind? (optional)'},
  summarize: {label: 'Summarize', hint: 'Anything to focus on? (optional)', inserts: true},
  sections: {label: 'Propose sections', hint: 'What should the sections cover? (optional)', inserts: true},
  agenda: {label: 'Write an agenda', hint: 'What is the meeting about?', inserts: true, needsInstruction: true},
  letter: {label: 'Write a letter', hint: 'Who is it for, and what should it say?', inserts: true, needsInstruction: true},
};
const POLL_MS = 1500;

export default function AssistantPanel({base, document, content, selected, reload, onProposed}) {
  const [task, setTask] = useState('improve');
  const [seconds, setSeconds] = useState(0);
  const [result, setResult] = useState(null);
  const {busy, error, run} = useAction();
  const mounted = useRef(true);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  useEffect(() => {
    if (busy !== 'ai') return undefined;
    setSeconds(0);
    const timer = setInterval(() => setSeconds((value) => value + 1), 1000);
    return () => clearInterval(timer);
  }, [busy]);

  const writer = isWriter(document.format);
  const {hint, needsInstruction, inserts} = TASKS[task];
  const selection = {versionNumber: content.versionNumber, blockIndexes: selected};
  const none = selected.length === 0;

  const suggest = (event) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const body = {...selection, task, instruction: form.get('instruction')};
    if (task === 'translate') body.targetLanguage = form.get('targetLanguage');
    setResult(null);
    run('ai', async () => {
      let request = await post(`${base}/ai/suggest`, body);
      while (mounted.current && (request.status === 'pending' || request.status === 'running')) {
        await new Promise((resolve) => setTimeout(resolve, POLL_MS));
        request = await get(`${base}/edit-requests/${request.id}`);
      }
      if (!mounted.current) return;
      if (request.status === 'completed' && request.changes.length) await onProposed();
      else setResult({tone: request.status === 'refused' ? 'refused' : 'error', text: aiError(request.errorCode ?? 'AI_NO_PROPOSAL')});
    });
  };
  const proofread = (event) => {
    event.preventDefault();
    const language = new FormData(event.currentTarget).get('language');
    setResult(null);
    run('proofread', async () => {
      const {matches} = await post(`${base}/proofread`, {...selection, language});
      if (matches.some((match) => match.changeId)) await onProposed();
      else {
        await reload();
        setResult(matches.length
          ? {tone: 'info', text: `LanguageTool has no replacement to offer, but it noted: ${matches.map((match) => `“${match.text}”: ${match.message}`).join(' ')}`}
          : {tone: 'info', text: 'LanguageTool found no mistakes in the selected text.'});
      }
    });
  };

  return (
    <>
      <p className={none ? 'selection-note is-empty' : 'selection-note'}>
        {none ? 'Select at least one paragraph in the document to start.' : `Working on: ${selected.map((index) => content.blocks[index]?.location).join(', ')}`}
      </p>
      <ErrorNote error={error} />
      {result && <p className={`note note-${result.tone}`} role="status">{result.text}</p>}

      <form className="tool" onSubmit={suggest}>
        <h2>Ask the assistant</h2>
        <fieldset className="tasks" disabled={Boolean(busy)}>
          <legend className="visually-hidden">Task</legend>
          {Object.entries(TASKS).map(([name, item]) => (
            <label key={name} className={item.inserts && !writer ? 'is-disabled' : ''}>
              <input type="radio" name="task" value={name} checked={task === name} disabled={item.inserts && !writer} onChange={() => setTask(name)} />
              {item.label}
            </label>
          ))}
        </fieldset>
        {!writer && <p className="hint">New text can only be added to Writer and Word documents.</p>}
        {task === 'translate' && (
          <label>Into<select name="targetLanguage">{['French', 'English', 'Spanish', 'German'].map((name) => <option key={name}>{name}</option>)}</select></label>
        )}
        <label>{hint}<textarea name="instruction" rows={2} maxLength={1000} required={Boolean(needsInstruction)} /></label>
        {inserts && <p className="hint">The new text goes after the last selected paragraph.</p>}
        <button className="button-main" disabled={none || Boolean(busy)}>
          {busy === 'ai' ? `Writing a proposal… ${seconds} s` : 'Get a proposal'}
        </button>
        {busy === 'ai' && <p className="hint" role="status">The AI runs on this computer and often needs 30 to 60 seconds. The document does not change.</p>}
      </form>

      <form className="tool" onSubmit={proofread}>
        <h2>Check the grammar</h2>
        <div className="inline">
          <label>Language
            <select name="language"><option value="en-US">English (US)</option><option value="en-GB">English (UK)</option><option value="fr">French</option></select>
          </label>
          <button disabled={none || Boolean(busy)}>{busy === 'proofread' ? 'Checking…' : 'Check with LanguageTool'}</button>
        </div>
      </form>

      <ManualEdit base={base} content={content} writer={writer} selected={selected} onProposed={onProposed} />
    </>
  );
}
