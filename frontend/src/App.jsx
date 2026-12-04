import { useCallback, useEffect, useRef, useState } from "react";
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
  const [notice, setNotice] = useState(null);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const uploadedFiles = useRef(new Map());

  const refreshDocuments = useCallback(async () => {
    try {
      setDocuments(await api.documents());
    } catch {
      setNotice({
        message: "We couldn't load your documents. Check your connection and try again.",
        retry: refreshDocuments,
      });
    }
  }, []);

  const refreshConversations = useCallback(async () => {
    try {
      setConversations(await api.conversations());
    } catch {
      setNotice({
        message: "We couldn't load your chats. Check your connection and try again.",
        retry: refreshConversations,
      });
    }
  }, []);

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
    setNotice(null);
    const failedFiles = [];
    for (const file of files) {
      try {
        const document = await api.upload(file);
        uploadedFiles.current.set(document.id, file);
      } catch {
        failedFiles.push(file);
      }
    }
    setUploading(false);
    if (failedFiles.length) {
      setNotice({
        message: failedFiles.length === 1
          ? "We couldn't upload that file. Check its type and size, then retry."
          : `We couldn't upload ${failedFiles.length} files. Check their type and size, then retry.`,
        retry: () => handleUpload(failedFiles),
      });
    }
    refreshDocuments();
  }

  async function handleRetryDocument(doc, file) {
    try {
      await api.deleteDocument(doc.id);
      uploadedFiles.current.delete(doc.id);
      setScope((ids) => ids.filter((id) => id !== doc.id));
      await handleUpload([file]);
    } catch {
      setNotice({
        message: "We couldn't restart this document. Choose it again to retry.",
        retry: () => handleRetryDocument(doc, file),
      });
    }
  }

  async function handleDeleteDocument(doc) {
    if (!window.confirm(`Remove ${doc.filename}? Its indexed passages are deleted too.`)) return;
    try {
      await api.deleteDocument(doc.id);
      uploadedFiles.current.delete(doc.id);
      setScope((ids) => ids.filter((id) => id !== doc.id));
      refreshDocuments();
    } catch {
      setNotice({
        message: "We couldn't remove that document. Check your connection and retry.",
        retry: refreshDocuments,
      });
    }
  }

  async function handleDeleteConversation(conversation) {
    try {
      await api.deleteConversation(conversation.id);
      if (conversation.id === conversationId) setConversationId(null);
      refreshConversations();
    } catch {
      setNotice({
        message: "We couldn't delete that chat. Check your connection and retry.",
        retry: refreshConversations,
      });
    }
  }

  const toggleScope = (id) =>
    setScope((ids) => (ids.includes(id) ? ids.filter((x) => x !== id) : [...ids, id]));

  return (
    <div className="workspace">
      {sidebarOpen && (
        <button
          type="button"
          className="drawer-backdrop is-open"
          aria-label="Close navigation menu"
          onClick={() => setSidebarOpen(false)}
        />
      )}
      <Sidebar
        user={user}
        documents={documents}
        conversations={conversations}
        conversationId={conversationId}
        scope={scope}
        uploading={uploading}
        notice={notice}
        isOpen={sidebarOpen}
        onClose={() => setSidebarOpen(false)}
        onRetryNotice={() => {
          const retry = notice?.retry;
          setNotice(null);
          retry?.();
        }}
        onDismissNotice={() => setNotice(null)}
        onUpload={handleUpload}
        onToggleScope={toggleScope}
        onDeleteDocument={handleDeleteDocument}
        onRetryDocument={handleRetryDocument}
        onSelectConversation={setConversationId}
        onDeleteConversation={handleDeleteConversation}
        onNewChat={() => {
          setConversationId(null);
          setSidebarOpen(false);
        }}
        onSignOut={onSignOut}
      />
      <Chat
        documents={documents}
        scope={scope}
        onClearScope={() => setScope([])}
        conversationId={conversationId}
        onOpenSidebar={() => setSidebarOpen(true)}
        onConversationCreated={(id) => {
          setConversationId(id);
          refreshConversations();
        }}
      />
    </div>
  );
}
