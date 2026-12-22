import {Empty, ErrorNote, Skeleton} from '../../components/feedback.jsx';
import {get, put} from '../../lib/api.js';
import {useAction, useLoad} from '../../lib/use-load.js';

const ACCESS = {reviewer: 'Reads, comments, approves or rejects', reader: 'Downloads exported PDFs only'};

export default function PeoplePanel({base}) {
  const members = useLoad(base, () => get(`${base}/members`));
  const {busy, error, run} = useAction();
  // TODO: P1 try this form in the browser. Done when the reviewer appears in the list and can open the document.
  const share = (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    run('share', async () => {
      await put(`${base}/members`, Object.fromEntries(new FormData(form)));
      form.reset();
      await members.reload();
    });
  };
  return (
    <>
      <h2>People with access</h2>
      <form className="tool" onSubmit={share}>
        <label>Email<input name="email" type="email" autoComplete="off" required /></label>
        <label>Access<select name="access"><option value="reviewer">Reviewer</option><option value="reader">Read only</option></select></label>
        <ErrorNote error={error} />
        <button className="button-main" disabled={Boolean(busy)}>{busy ? 'Sharing…' : 'Share'}</button>
      </form>
      {/* TODO: P3 add a Remove button per person. Needs the DELETE members route first. */}
      <ErrorNote error={members.error} onRetry={members.reload} />
      {!members.data && !members.error && <Skeleton lines={2} />}
      {members.data?.length === 0 && <Empty title="Only you">Nobody else can see this document.</Empty>}
      <ul className="rows">
        {members.data?.map((member) => (
          <li key={member.userId} className="row"><span className="row-main"><strong>{member.email}</strong><small>{ACCESS[member.access]}</small></span></li>
        ))}
      </ul>
    </>
  );
}
