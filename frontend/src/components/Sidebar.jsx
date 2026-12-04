import { useRef, useState } from "react";

function Icon({ name }) {
  const paths = {
    plus: <><path d="M12 5v14M5 12h14" /></>,
    trash: <><path d="M3 6h18M8 6V4h8v2M19 6l-1 14H6L5 6" /><path d="M10 11v5M14 11v5" /></>,
    close: <><path d="m6 6 12 12M18 6 6 18" /></>,
    upload: <><path d="M12 16V4M7 9l5-5 5 5" /><path d="M5 14v5h14v-5" /></>,
  };
  return (
    <svg className="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {paths[name]}
    </svg>
  );
}

function UploadBox({ onFiles, busy }) {
  const input = useRef(null);
  const [over, setOver] = useState(false);
  return (
    <div
      className={`dropzone${over ? " is-over" : ""}`}
      onDragOver={(event) => {
        event.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(event) => {
        event.preventDefault();
        setOver(false);
        onFiles([...event.dataTransfer.files]);
      }}
    >
      <button type="button" className="upload-button" disabled={busy} onClick={() => input.current?.click()}>
        <Icon name="upload" />
        <span>{busy ? "Uploading..." : "Upload documents"}</span>
      </button>
      <p>Drop PDF, Word, text, or Markdown files here</p>
      <input
        ref={input}
        type="file"
        multiple
        hidden
        accept=".pdf,.docx,.txt,.md"
        onChange={(event) => {
          onFiles([...event.target.files]);
          event.target.value = "";
        }}
      />
    </div>
  );
}

function DocumentStatus({ doc }) {
  const labels = {
    ready: "Ready",
    queued: "Queued",
    processing: "Indexing",
    failed: "Failed",
  };
  return (
    <span className={`status status-${doc.status}`}>
      <span className={`dot dot-${doc.status === "ready" ? "ready" : doc.status === "failed" ? "failed" : "busy"}`} />
      <span className="status-label">{labels[doc.status] || "Pending"}</span>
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
  isOpen,
  onClose,
  onRetryNotice,
  onDismissNotice,
  onUpload,
  onToggleScope,
  onDeleteDocument,
  onRetryDocument,
  onSelectConversation,
  onDeleteConversation,
  onNewChat,
  onSignOut,
}) {
  const retryInput = useRef(null);
  const [retryDocument, setRetryDocument] = useState(null);

  function chooseReplacement(doc) {
    setRetryDocument(doc);
    retryInput.current?.click();
  }

  return (
    <aside className={`sidebar${isOpen ? " is-open" : ""}`} aria-label="Workspace navigation">
      <input
        ref={retryInput}
        type="file"
        hidden
        accept=".pdf,.docx,.txt,.md"
        onChange={(event) => {
          const file = event.target.files?.[0];
          if (file && retryDocument) onRetryDocument(retryDocument, file);
          setRetryDocument(null);
          event.target.value = "";
        }}
      />
      <header className="side-head">
        <div className="brand-row">
          <span className="brand-mark" aria-hidden="true">D</span>
          <span className="brand">DocQA</span>
          <button type="button" className="icon-button sidebar-close" aria-label="Close menu" onClick={onClose}>
            <Icon name="close" />
          </button>
        </div>
        <div className="who">
          <span className="who-email" title={user.email}>{user.email}</span>
          <button type="button" className="link" onClick={onSignOut}>Sign out</button>
        </div>
      </header>

      <section className="side-block">
        <button type="button" className="new-chat-button" onClick={onNewChat}>
          <Icon name="plus" />
          <span>New chat</span>
        </button>
        <UploadBox onFiles={onUpload} busy={uploading} />
        {notice && (
          <div className="inline-notice upload-notice" role="alert">
            <p>{notice.message}</p>
            <div className="notice-actions">
              {notice.retry && (
                <button type="button" className="notice-retry" onClick={onRetryNotice}>Retry</button>
              )}
              <button type="button" className="notice-dismiss" onClick={onDismissNotice}>Dismiss</button>
            </div>
          </div>
        )}
      </section>

      <section className="side-block side-docs">
        <h2>Documents</h2>
        {documents.length === 0 ? (
          <p className="empty">Your uploaded files will appear here.</p>
        ) : (
          <ul className="doc-list">
            {documents.map((doc) => (
              <li key={doc.id} className={`doc${scope.includes(doc.id) ? " is-scoped" : ""}`}>
                <div className="doc-row">
                  <input
                    type="checkbox"
                    checked={scope.includes(doc.id)}
                    disabled={doc.status !== "ready"}
                    onChange={() => onToggleScope(doc.id)}
                    aria-label={`Only search ${doc.filename}`}
                  />
                  <span className="doc-name" title={doc.filename}>{doc.filename}</span>
                  <DocumentStatus doc={doc} />
                  <button
                    type="button"
                    className="icon-button remove-button"
                    title={`Remove ${doc.filename}`}
                    aria-label={`Remove ${doc.filename}`}
                    onClick={() => onDeleteDocument(doc)}
                  >
                    <Icon name="trash" />
                  </button>
                </div>
                {doc.status === "ready" && (
                  <p className="doc-meta">
                    {doc.num_pages} {doc.num_pages === 1 ? "page" : "pages"} · {doc.num_chunks} passages
                  </p>
                )}
                {doc.status === "failed" && (
                  <div className="doc-error">
                    <p>We couldn't process this file. Choose it again to retry.</p>
                    <button type="button" className="link" onClick={() => chooseReplacement(doc)}>Retry</button>
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="side-block side-chats">
        <h2>Recent chats</h2>
        {conversations.length === 0 ? (
          <p className="empty">Your questions will be saved here.</p>
        ) : (
          <ul className="chat-list">
            {conversations.map((conversation) => (
              <li
                key={conversation.id}
                className={`chat-item${conversation.id === conversationId ? " is-active" : ""}`}
              >
                <button
                  type="button"
                  className="chat-title"
                  onClick={() => {
                    onSelectConversation(conversation.id);
                    onClose();
                  }}
                  title={conversation.title}
                >
                  {conversation.title}
                </button>
                <button
                  type="button"
                  className="icon-button chat-delete"
                  onClick={() => onDeleteConversation(conversation)}
                  aria-label={`Delete chat ${conversation.title}`}
                  title="Delete chat"
                >
                  <Icon name="trash" />
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>
    </aside>
  );
}
