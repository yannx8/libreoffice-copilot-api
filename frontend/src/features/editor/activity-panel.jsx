import {ErrorNote, Skeleton} from '../../components/feedback.jsx';
import {get} from '../../lib/api.js';
import {ACTIONS, formatDate} from '../../lib/labels.js';
import {useLoad} from '../../lib/use-load.js';

export default function ActivityPanel({base, version}) {
  const events = useLoad(`${base}/${version}`, () => get(`${base}/audit?limit=100`));
  return (
    <>
      <h2>Activity</h2>
      <ErrorNote error={events.error} onRetry={events.reload} />
      {!events.data && !events.error && <Skeleton lines={6} />}
      <ol className="activity">
        {events.data?.map((event) => (
          <li key={event.id}><p><strong>{event.actor ?? 'The system'}</strong> {ACTIONS[event.action] ?? event.action}</p><small>{formatDate(event.createdAt)}</small></li>
        ))}
      </ol>
    </>
  );
}
