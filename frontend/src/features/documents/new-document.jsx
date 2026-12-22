import {useState} from 'react';
import {ErrorNote} from '../../components/feedback.jsx';
import Icon from '../../components/icon.jsx';
import {get, post} from '../../lib/api.js';
import {useAction, useLoad} from '../../lib/use-load.js';

const LONG_FIELDS = ['message', 'topics', 'summary', 'sender_address', 'participants'];
const labelOf = (field) => (field[0].toUpperCase() + field.slice(1)).replaceAll('_', ' ');
const open = (document) => { window.location.hash = `/documents/${document.id}`; };

export default function NewDocument() {
  const [templateId, setTemplateId] = useState(null);
  const templates = useLoad('templates', () => get('/templates'));
  const {busy, error, run} = useAction();
  const template = templates.data?.find((item) => item.id === templateId);

  const importFile = async (event) => {
    const input = event.currentTarget;
    const form = new FormData();
    form.append('file', input.files[0]);
    const created = await run('import', () => post('/documents/import', form));
    input.value = '';
    if (created) open(created);
  };
  const create = async (event) => {
    event.preventDefault();
    const {documentTitle, ...fields} = Object.fromEntries(new FormData(event.currentTarget));
    const created = await run('create', () => post('/documents/from-template', {templateId, title: documentTitle, fields}));
    if (created) open(created);
  };

  return (
    <section className="new-document" aria-label="New document">
      <div className="toolbar">
        <label className={busy ? 'button-main is-disabled' : 'button-main'}>
          <Icon name="upload" />{busy === 'import' ? 'Importing…' : 'Import a file'}
          <input className="visually-hidden" type="file" accept=".odt,.docx,.ods,.odp" disabled={Boolean(busy)} onChange={importFile} />
        </label>
        <span className="hint">ODT, DOCX, ODS or ODP</span>
        <span className="toolbar-label">or start from</span>
        {templates.data?.map((item) => (
          <button
            key={item.id} type="button" aria-expanded={templateId === item.id}
            onClick={() => setTemplateId(templateId === item.id ? null : item.id)}
          >{item.name}</button>
        ))}
      </div>
      <ErrorNote error={error ?? templates.error} />
      {template && (
        <form className="fields" key={template.id} onSubmit={create}>
          <label>Document name<input name="documentTitle" defaultValue={template.name} maxLength={120} required /></label>
          {template.allowedFields.map((field) => (
            <label key={field} className={LONG_FIELDS.includes(field) ? 'wide' : ''}>{labelOf(field)}
              {LONG_FIELDS.includes(field)
                ? <textarea name={field} rows={3} maxLength={2000} required />
                : <input name={field} maxLength={2000} required />}
            </label>
          ))}
          <button className="button-main" disabled={Boolean(busy)}>{busy === 'create' ? 'Creating…' : 'Create document'}</button>
        </form>
      )}
    </section>
  );
}
