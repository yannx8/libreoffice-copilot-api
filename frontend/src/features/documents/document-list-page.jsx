import {useState} from 'react';
import {Empty, ErrorNote, FormatBadge, Skeleton} from '../../components/feedback.jsx';
import {get} from '../../lib/api.js';
import {formatDate} from '../../lib/labels.js';
import {useLoad} from '../../lib/use-load.js';
import NewDocument from './new-document.jsx';

const PAGE = 20;
const ACCESS = {owner: 'You own it', reviewer: 'You review it', reader: 'You read final versions'};

export default function DocumentListPage({user}) {
  const [offset, setOffset] = useState(0);
  const {data, error, reload} = useLoad(offset, () => get(`/documents?limit=${PAGE}&offset=${offset}`));
  const canCreate = user.role === 'editor';
  return (
    <main className="page">
      <h1>Documents</h1>
      {canCreate && <NewDocument />}
      <ErrorNote error={error} onRetry={reload} />
      {!data && !error && <Skeleton lines={5} />}
      {data?.total === 0 && (
        <Empty title="No documents yet">
          {canCreate ? 'Import a file or start from a template above.' : 'A document appears here when its owner shares it with you.'}
        </Empty>
      )}
      {data?.total > 0 && (
        <ul className="rows">
          {data.items.map((item) => (
            <li key={item.id}>
              <a className="row" href={`#/documents/${item.id}`}>
                <FormatBadge format={item.format} />
                <span className="row-main"><strong>{item.title}</strong><small>{ACCESS[item.access]}{item.access !== 'owner' && ` · ${item.owner}`}</small></span>
                <span className="row-side">Version {item.latestVersion}<small>{formatDate(item.createdAt)}</small></span>
              </a>
            </li>
          ))}
        </ul>
      )}
      {data?.total > PAGE && (
        <nav className="pager" aria-label="Pages">
          <button type="button" disabled={offset === 0} onClick={() => setOffset(offset - PAGE)}>Newer</button>
          <span>{offset + 1} to {Math.min(offset + PAGE, data.total)} of {data.total}</span>
          <button type="button" disabled={offset + PAGE >= data.total} onClick={() => setOffset(offset + PAGE)}>Older</button>
        </nav>
      )}
    </main>
  );
}
