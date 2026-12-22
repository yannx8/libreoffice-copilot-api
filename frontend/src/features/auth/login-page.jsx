import {ErrorNote} from '../../components/feedback.jsx';
import {post} from '../../lib/api.js';
import {useAction} from '../../lib/use-load.js';

export default function LoginPage({expired, onLogin}) {
  const {busy, error, run} = useAction();
  const submit = async (event) => {
    event.preventDefault();
    const {email, password} = Object.fromEntries(new FormData(event.currentTarget));
    const session = await run('login', () => post('/auth/login', {email, password}));
    if (session) onLogin(session);
  };
  return (
    <main className="login">
      <form className="login-form" onSubmit={submit}>
        <img src="/favicon.svg" alt="" />
        <h1>LibreOffice Copilot</h1>
        <p>The assistant proposes. You approve. LibreOffice makes the change.</p>
        {expired && !error && <p className="note" role="status">Your session has ended. Sign in again.</p>}
        <ErrorNote error={error} />
        <label>Email<input name="email" type="email" autoComplete="username" required autoFocus /></label>
        <label>Password<input name="password" type="password" autoComplete="current-password" required /></label>
        <button className="button-main" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>
      </form>
    </main>
  );
}
