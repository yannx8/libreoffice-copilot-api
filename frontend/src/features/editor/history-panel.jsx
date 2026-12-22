import {Empty, ErrorNote, Skeleton} from '../../components/feedback.jsx';
import Icon from '../../components/icon.jsx';
import {download, get, post} from '../../lib/api.js';
import {SOURCES, formatDate} from '../../lib/labels.js';
import {useAction, useLoad} from '../../lib/use-load.js';

const EDITS = {
  replace_text: 'text change', find_replace: 'find and replace', insert_paragraphs: 'new paragraphs',
  insert_table: 'new table', apply_style: 'style change', insert_page_numbers: 'page numbers',
};
function origin({number, restoredFrom, appliedChange}) {
  if (restoredFrom) return `Restored from version ${restoredFrom}`;
  if (appliedChange) return `${SOURCES[appliedChange.source]}: ${EDITS[appliedChange.operationType]}`;
  return number === 1 ? 'Original document' : 'New version';
}

export default function HistoryPanel({base, document, onNewVersion}) {
  const versions = useLoad(`${base}/${document.latestVersion}`, () => get(`${base}/versions`));
  const {busy, error, run} = useAction();
  const isOwner = document.access === 'owner';
  const save = (version, format) => run(`${format}-${version.id}`, () => download(`${base}/versions/${version.id}/file?format=${format}`));
  const exportPdf = (version) => run(`export-${version.id}`, async () => {
    await post(`${base}/export?version=${version.number}`);
    await versions.reload();
  });
  // TODO: P3 ask for confirmation before restoring. Done when Cancel leaves the version list unchanged.
  const restore = (version) => run(`restore-${version.id}`, async () => {
    await post(`${base}/restore/${version.id}`);
    await onNewVersion();
  });
  return (
    <>
      <h2>{document.access === 'reader' ? 'Final versions' : 'Versions'}</h2>
      <ErrorNote error={error ?? versions.error} onRetry={versions.error ? versions.reload : null} />
      {!versions.data && !versions.error && <Skeleton />}
      {versions.data?.length === 0 && <Empty title="No final version yet">A version appears here when the owner exports it to PDF.</Empty>}
      <ol className="versions">
        {versions.data?.map((version) => (
          <li key={version.id}>
            <div className="version-line"><strong>Version {version.number}</strong><small>{formatDate(version.createdAt)}</small></div>
            <p>{origin(version)}<small> · {version.createdBy}</small></p>
            <div className="actions">
              {version.hasPdf && <button type="button" disabled={Boolean(busy)} onClick={() => save(version, 'pdf')}><Icon name="download" />PDF</button>}
              {!version.hasPdf && isOwner && (
                <button type="button" disabled={Boolean(busy)} onClick={() => exportPdf(version)}><Icon name="file" />{busy === `export-${version.id}` ? 'Exporting…' : 'Export to PDF'}</button>
              )}
              {document.access !== 'reader' && (
                <button type="button" disabled={Boolean(busy)} onClick={() => save(version, 'original')}><Icon name="download" />{document.format.toUpperCase()}</button>
              )}
              {isOwner && version.number !== document.latestVersion && (
                <button type="button" disabled={Boolean(busy)} onClick={() => restore(version)}><Icon name="restore" />{busy === `restore-${version.id}` ? 'Restoring…' : 'Restore'}</button>
              )}
            </div>
          </li>
        ))}
      </ol>
      {isOwner && <p className="hint">Restoring adds a new version. Nothing is deleted.</p>}
    </>
  );
}
