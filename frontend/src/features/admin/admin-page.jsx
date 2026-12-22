import {ErrorNote, Skeleton} from '../../components/feedback.jsx';
import {get, post} from '../../lib/api.js';
import {formatDate} from '../../lib/labels.js';
import {useAction, useLoad} from '../../lib/use-load.js';

const SERVICES = {database: 'Database', ai: 'AI provider', languagetool: 'LanguageTool'};
const ROLES = {
  editor: 'creates and edits documents', reviewer: 'reviews shared documents', reader: 'reads final versions', admin: 'manages users',
};

export default function AdminPage() {
  const health = useLoad('health', () => get('/health'));
  const users = useLoad('users', () => get('/users?limit=100'));
  const {busy, error, run} = useAction();
  const create = async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    if (await run('create', () => post('/users', Object.fromEntries(new FormData(form))))) {
      form.reset();
      users.reload();
    }
  };
  return (
    <main className="page">
      <h1>Administration</h1>
      <section>
        <div className="section-head"><h2>Services</h2><button type="button" onClick={health.reload}>Check again</button></div>
        <ErrorNote error={health.error} />
        {!health.data && !health.error && <Skeleton lines={3} />}
        {health.data && (
          <ul className="rows">
            {Object.entries(health.data.checks).map(([name, state]) => (
              <li key={name} className="row">
                <span className="row-main"><strong>{SERVICES[name] ?? name}</strong>
                  {name === 'ai' && <small>{health.data.aiProvider} · {health.data.aiModel}</small>}
                </span>
                <span className={`status status-${state}`}>{state === 'up' ? 'Running' : 'Not answering'}</span>
              </li>
            ))}
          </ul>
        )}
        <p className="hint">The provider, model, file size limit and time limits are set in the server’s .env file.</p>
      </section>
      <section>
        <h2>Users</h2>
        <form className="fields fields-inline" onSubmit={create}>
          <label>Email<input name="email" type="email" autoComplete="off" required /></label>
          <label>Password<input name="password" type="password" autoComplete="new-password" minLength={10} maxLength={128} required /></label>
          <label>Role<select name="role" defaultValue="editor">{Object.keys(ROLES).map((role) => <option key={role}>{role}</option>)}</select></label>
          <button className="button-main" disabled={Boolean(busy)}>{busy ? 'Adding…' : 'Add user'}</button>
        </form>
        <ErrorNote error={error ?? users.error} />
        {!users.data && !users.error && <Skeleton lines={4} />}
        {users.data && (
          <ul className="rows">
            {users.data.items.map((user) => (
              <li key={user.id} className="row">
                <span className="row-main"><strong>{user.email}</strong><small>{user.role}: {ROLES[user.role]}</small></span>
                <span className="row-side"><small>{formatDate(user.createdAt)}</small></span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </main>
  );
}
