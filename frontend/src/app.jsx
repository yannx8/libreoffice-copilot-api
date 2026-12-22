import {useEffect, useState} from 'react';
import AdminPage from './features/admin/admin-page.jsx';
import LoginPage from './features/auth/login-page.jsx';
import DocumentListPage from './features/documents/document-list-page.jsx';
import DocumentPage from './features/editor/document-page.jsx';
import {clearSession, loadSession, saveSession} from './lib/api.js';

const readHash = () => window.location.hash.slice(1) || '/';

export default function App() {
  const [session, setSession] = useState(loadSession);
  const [expired, setExpired] = useState(false);
  const [path, setPath] = useState(readHash);

  useEffect(() => {
    const onHash = () => setPath(readHash());
    const onExpired = () => { setSession(null); setExpired(true); };
    window.addEventListener('hashchange', onHash);
    window.addEventListener('session-expired', onExpired);
    return () => {
      window.removeEventListener('hashchange', onHash);
      window.removeEventListener('session-expired', onExpired);
    };
  }, []);

  if (!session) {
    return (
      <LoginPage
        expired={expired}
        onLogin={(next) => { saveSession(next); setExpired(false); setSession(next); }}
      />
    );
  }

  const {user} = session;
  const signOut = () => { clearSession(); window.location.hash = '/'; setSession(null); };
  const documentId = path.match(/^\/documents\/(\d+)$/)?.[1];
  let page = <DocumentListPage user={user} />;
  if (user.role === 'admin') page = <AdminPage />;
  else if (documentId) page = <DocumentPage key={documentId} id={documentId} />;

  return (
    <div className={documentId ? 'app app-fixed' : 'app'}>
      <header className="topbar">
        <a className="brand" href="#/"><img src="/favicon.svg" alt="" />LibreOffice Copilot</a>
        <span className="who">{user.email}<small>{user.role}</small></span>
        <button type="button" className="button-quiet" onClick={signOut}>Sign out</button>
      </header>
      {page}
    </div>
  );
}
