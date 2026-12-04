import { useRef, useState } from "react";

function UploadBox({ onFiles, busy }) {
  const input = useRef(null);
  const [over, setOver] = useState(false);
  return (
    <div
      className={`dropzone${over ? " is-over" : ""}`}
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        onFiles([...e.dataTransfer.files]);
      }}
    >
      <button type="button" className="btn btn-primary" disabled={busy} onClick={() => input.current.click()}>
        {busy ? "Uploading" : "Upload documents"}
      </button>
      <p>or drop PDF, Word and text files here</p>
      <input
        ref={input}
        type="file"
        multiple
        hidden
        accept=".pdf,.docx,.txt,.md"
        onChange={(e) => {
          onFiles([...e.target.files]);
          e.target.value = "";
        }}
      />
    </div>
  );
}

function DocumentStatus({ doc }) {
  if (doc.status === "ready") {
    const pages = `${doc.num_pages} ${doc.num_pages === 1 ? "page" : "pages"}`;
    return (
      <span className="status">
        <span className="dot dot-ready" />
        Ready, {pages}, {doc.num_chunks} passages
      </span>
    );
  }
  if (doc.status === "failed") {
    return (
      <span className="status">
        <span className="dot dot-failed" />
        Could not be processed
      </span>
    );
  }
  return (
    <span className="status">
      <span className="dot dot-busy" />
      {doc.status === "queued" ? "Waiting to start" : "Reading and indexing"}
    </span>
  );
}

export default function Sidebar({
  user,
  documents,
  conversations,
  conversationId,
  scope,
  uploading,
  notice,
  onDismissNotice,
  onUpload,
  onToggleScope,
  onDeleteDocument,
  onSelectConversation,
  onDeleteConversation,
  onNewChat,
  onSignOut,
}) {
  return (
    <aside className="sidebar">
      <header className="side-head">
        <span className="brand">DocQA</span>
        <div className="who">
          <span className="who-email" title={user.email}>
            {user.email}
          </span>
          <button className="link" onClick={onSignOut}>
            Sign out
          </button>
        </div>
      </header>

      <section className="side-block">
        <UploadBox onFiles={onUpload} busy={uploading} />
        {notice && (
          <p className="error" role="alert">
            {notice}{" "}
            <button className="link" onClick={onDismissNotice}>
              Dismiss
            </button>
          </p>
        )}
      </section>

      <section className="side-block side-docs">
        <h2>Documents</h2>
        {documents.length === 0 ? (
          <p className="empty">No documents yet. Upload one to start asking questions.</p>
        ) : (
          <ul className="doc-list">
            {documents.map((doc) => (
              <li key={doc.id} className={scope.includes(doc.id) ? "doc is-scoped" : "doc"}>
                <label className="doc-main">
                  <input
                    type="checkbox"
                    checked={scope.includes(doc.id)}
                    disabled={doc.status !== "ready"}
                    onChange={() => onToggleScope(doc.id)}
                    aria-label={`Only search ${doc.filename}`}
                  />
                  <span className="doc-name" title={doc.filename}>
                    {doc.filename}
                  </span>
                </label>
                <div className="doc-meta">
                  <DocumentStatus doc={doc} />
                  <button className="link danger" onClick={() => onDeleteDocument(doc)}>
                    Remove
                  </button>
                </div>
                {doc.status === "failed" && doc.error && <p className="doc-error">{doc.error}</p>}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="side-block side-chats">
        <div className="row">
          <h2>Chats</h2>
          <button className="link" onClick={onNewChat}>
            New chat
          </button>
        </div>
        {conversations.length === 0 ? (
          <p className="empty">Your questions will be saved here.</p>
        ) : (
          <ul className="chat-list">
            {conversations.map((c) => (
              <li key={c.id} className={c.id === conversationId ? "chat-item is-active" : "chat-item"}>
                <button className="chat-title" onClick={() => onSelectConversation(c.id)} title={c.title}>
                  {c.title}
                </button>
                <button
                  className="link danger"
                  onClick={() => onDeleteConversation(c)}
                  aria-label={`Delete chat ${c.title}`}
                >
                  Delete
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>
    </aside>
  );
}
