import {FORMATS} from '../lib/labels.js';
import Icon from './icon.jsx';

export function ErrorNote({error, onRetry}) {
  if (!error) return null;
  return (
    <div className="note note-error" role="alert">
      <Icon name="alert" />
      <p>{error.message ?? error}</p>
      {onRetry && <button type="button" className="button-quiet" onClick={onRetry}>Try again</button>}
    </div>
  );
}

export const Skeleton = ({lines = 4}) => (
  <div className="skeleton" role="status" aria-label="Loading">
    {Array.from({length: lines}, (_, index) => <span key={index} />)}
  </div>
);

export const Empty = ({title, children}) => (
  <div className="empty"><h3>{title}</h3><p>{children}</p></div>
);

export const FormatBadge = ({format}) => (
  <span className={`badge badge-${format}`} title={FORMATS[format]}>{format.toUpperCase()}</span>
);
