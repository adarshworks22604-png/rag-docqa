import { useCallback, useEffect, useState } from "react";
import { api, session } from "./api.js";
import AuthScreen from "./components/AuthScreen.jsx";
import Sidebar from "./components/Sidebar.jsx";
import Chat from "./components/Chat.jsx";

export default function App() {
  const [user, setUser] = useState(null);
  const [booting, setBooting] = useState(Boolean(session.token));

  // Restore the session if a token is already stored.
  useEffect(() => {
    if (!session.token) return;
    api
      .me()
      .then(setUser)
      .catch(() => session.clear())
      .finally(() => setBooting(false));
  }, []);

  // api.js fires this event whenever the server says the token is no longer valid.
  useEffect(() => {
    const onSignedOut = () => setUser(null);
    window.addEventListener("docqa:signed-out", onSignedOut);
    return () => window.removeEventListener("docqa:signed-out", onSignedOut);
  }, []);

  if (booting) return null;
  if (!user) return <AuthScreen onSignedIn={setUser} />;
  return (
    <Workspace
      user={user}
      onSignOut={() => {
        session.clear();
        setUser(null);
      }}
    />
  );
}

function Workspace({ user, onSignOut }) {
  const [documents, setDocuments] = useState([]);
  const [conversations, setConversations] = useState([]);
  const [conversationId, setConversationId] = useState(null);
  const [scope, setScope] = useState([]); // document ids to search; empty means all of them
  const [uploading, setUploading] = useState(false);
  const [notice, setNotice] = useState("");

  const refreshDocuments = useCallback(
    () => api.documents().then(setDocuments).catch((e) => setNotice(e.message)),
    []
  );
  const refreshConversations = useCallback(
    () => api.conversations().then(setConversations).catch(() => {}),
    []
  );

  useEffect(() => {
    refreshDocuments();
    refreshConversations();
  }, [refreshDocuments, refreshConversations]);

  // While any document is still being processed, poll its status every 2 seconds.
  const busy = documents.some((d) => d.status === "queued" || d.status === "processing");
  useEffect(() => {
    if (!busy) return undefined;
    const timer = setInterval(refreshDocuments, 2000);
    return () => clearInterval(timer);
  }, [busy, refreshDocuments]);

  async function handleUpload(files) {
    if (!files.length) return;
    setUploading(true);
    setNotice("");
    const problems = [];
    for (const file of files) {
      try {
        await api.upload(file);
      } catch (err) {
        problems.push(`${file.name}: ${err.message}`);
      }
    }
    setUploading(false);
    if (problems.length) setNotice(problems.join(" "));
    refreshDocuments();
  }

  async function handleDeleteDocument(doc) {
    if (!window.confirm(`Remove ${doc.filename}? Its indexed passages are deleted too.`)) return;
    try {
      await api.deleteDocument(doc.id);
      setScope((ids) => ids.filter((id) => id !== doc.id));
      refreshDocuments();
    } catch (err) {
      setNotice(err.message);
    }
  }

  async function handleDeleteConversation(conversation) {
    try {
      await api.deleteConversation(conversation.id);
      if (conversation.id === conversationId) setConversationId(null);
      refreshConversations();
    } catch (err) {
      setNotice(err.message);
    }
  }

  const toggleScope = (id) =>
    setScope((ids) => (ids.includes(id) ? ids.filter((x) => x !== id) : [...ids, id]));

  return (
    <div className="workspace">
      <Sidebar
        user={user}
        documents={documents}
        conversations={conversations}
        conversationId={conversationId}
        scope={scope}
        uploading={uploading}
        notice={notice}
        onDismissNotice={() => setNotice("")}
        onUpload={handleUpload}
        onToggleScope={toggleScope}
        onDeleteDocument={handleDeleteDocument}
        onSelectConversation={setConversationId}
        onDeleteConversation={handleDeleteConversation}
        onNewChat={() => setConversationId(null)}
        onSignOut={onSignOut}
      />
      <Chat
        documents={documents}
        scope={scope}
        onClearScope={() => setScope([])}
        conversationId={conversationId}
        onConversationCreated={(id) => {
          setConversationId(id);
          refreshConversations();
        }}
      />
    </div>
  );
}
