import { useEffect, useRef, useState } from "react";
import { api, streamChat } from "../api.js";

const EXAMPLES = [
  "Summarize the main points of this document",
  "What deadlines or dates are mentioned?",
  "List every requirement or rule it describes",
];

// Page numbers only mean something for PDFs; other formats are a single "page".
function sourceLabel(source) {
  if (!source.filename.toLowerCase().endsWith(".pdf")) return source.filename;
  const pages =
    source.page_start === source.page_end
      ? `page ${source.page_start}`
      : `pages ${source.page_start} to ${source.page_end}`;
  return `${source.filename}, ${pages}`;
}

function AnswerText({ content, sources, onCite }) {
  // The model writes citations as [1], [2]. Turn each one into a highlighter-style chip.
  const parts = content.split(/(\[\d+\])/g);
  return (
    <div className="answer">
      {parts.map((part, i) => {
        const match = part.match(/^\[(\d+)\]$/);
        const source = match && sources.find((s) => s.n === Number(match[1]));
        if (!source) return <span key={i}>{part}</span>;
        return (
          <button
            key={i}
            type="button"
            className="cite"
            title={sourceLabel(source)}
            onClick={() => onCite(source.n)}
          >
            {source.n}
          </button>
        );
      })}
    </div>
  );
}

function Turn({ question, answer }) {
  const [open, setOpen] = useState({});
  const sources = answer.sources || [];
  return (
    <article className="turn">
      <p className="question">{question.content}</p>
      {answer.content ? (
        <AnswerText
          content={answer.content}
          sources={sources}
          onCite={(n) => setOpen((o) => ({ ...o, [n]: true }))}
        />
      ) : (
        <p className="thinking">{answer.pending ? "Searching your documents" : "No answer was produced."}</p>
      )}
      {sources.length > 0 && (
        <div className="sources">
          {sources.map((s) => (
            <details
              key={s.n}
              className="source"
              open={Boolean(open[s.n])}
              onToggle={(e) => setOpen((o) => ({ ...o, [s.n]: e.currentTarget.open }))}
            >
              <summary>
                <span className="cite cite-static">{s.n}</span>
                <span className="source-name">{sourceLabel(s)}</span>
              </summary>
              <blockquote className="snippet">{s.snippet}</blockquote>
            </details>
          ))}
        </div>
      )}
    </article>
  );
}

// Pair every user message with the assistant message that follows it.
function toTurns(messages) {
  const turns = [];
  for (let i = 0; i < messages.length; i += 1) {
    if (messages[i].role !== "user") continue;
    const next = messages[i + 1];
    turns.push({
      question: messages[i],
      answer: next && next.role === "assistant" ? next : { content: "", sources: [] },
    });
  }
  return turns;
}

export default function Chat({ documents, scope, onClearScope, conversationId, onConversationCreated }) {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [error, setError] = useState("");
  const abortRef = useRef(null);
  const skipLoad = useRef(null); // id of a conversation we just created while streaming
  const bottomRef = useRef(null);

  const ready = documents.filter((d) => d.status === "ready");
  const scopedCount = scope.length;

  // Load saved messages when the user picks a conversation (or clear them for "New chat").
  useEffect(() => {
    setError("");
    if (conversationId == null) {
      setMessages([]);
      return undefined;
    }
    if (skipLoad.current === conversationId) {
      skipLoad.current = null; // we are already showing this conversation live
      return undefined;
    }
    let cancelled = false;
    api
      .messages(conversationId)
      .then((rows) => !cancelled && setMessages(rows))
      .catch((e) => !cancelled && setError(e.message));
    return () => {
      cancelled = true;
    };
  }, [conversationId]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ block: "end" });
  }, [messages]);

  const updateLast = (fn) =>
    setMessages((list) => (list.length ? [...list.slice(0, -1), fn(list[list.length - 1])] : list));

  async function ask(question) {
    const text = question.trim();
    if (!text || streaming || ready.length === 0) return;
    setInput("");
    setError("");
    setStreaming(true);
    setMessages((list) => [
      ...list,
      { role: "user", content: text },
      { role: "assistant", content: "", sources: [], pending: true },
    ]);

    const controller = new AbortController();
    abortRef.current = controller;
    const startedNew = conversationId == null;
    try {
      await streamChat({
        question: text,
        conversationId,
        documentIds: scope,
        signal: controller.signal,
        onEvent: (name, data) => {
          if (name === "meta" && startedNew) {
            skipLoad.current = data.conversation_id;
            onConversationCreated(data.conversation_id);
          } else if (name === "sources") {
            updateLast((m) => ({ ...m, sources: data }));
          } else if (name === "token") {
            updateLast((m) => ({ ...m, content: m.content + data.text }));
          } else if (name === "error") {
            setError(data.message);
          }
        },
      });
    } catch (err) {
      if (err.name !== "AbortError") setError(err.message);
    } finally {
      updateLast((m) => ({ ...m, pending: false }));
      setStreaming(false);
      abortRef.current = null;
    }
  }

  function onKeyDown(event) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      ask(input);
    }
  }

  const turns = toTurns(messages);
  const scopeText =
    scopedCount > 0
      ? `Searching ${scopedCount} selected ${scopedCount === 1 ? "document" : "documents"}`
      : `Searching all ${ready.length} ${ready.length === 1 ? "document" : "documents"}`;

  return (
    <main className="chat">
      <div className="thread">
        <div className="thread-inner">
          {turns.length === 0 ? (
            <div className="welcome">
              <h1>{ready.length ? "What do you want to know?" : "Start with a document"}</h1>
              <p>
                {ready.length
                  ? "Answers come only from your documents, and every claim links to the passage it came from."
                  : "Upload a PDF, Word file or text file on the left. When it shows as ready, ask anything it covers."}
              </p>
              {ready.length > 0 && (
                <div className="examples">
                  {EXAMPLES.map((example) => (
                    <button key={example} className="example" onClick={() => ask(example)}>
                      {example}
                    </button>
                  ))}
                </div>
              )}
            </div>
          ) : (
            turns.map((turn, i) => <Turn key={turn.question.id ?? `local-${i}`} {...turn} />)
          )}
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          <div ref={bottomRef} />
        </div>
      </div>

      <div className="composer">
        <div className="composer-inner">
          {ready.length > 0 && (
            <p className="scope">
              {scopeText}
              {scopedCount > 0 && (
                <>
                  {" "}
                  <button className="link" onClick={onClearScope}>
                    Search all
                  </button>
                </>
              )}
            </p>
          )}
          <form
            className="composer-form"
            onSubmit={(e) => {
              e.preventDefault();
              ask(input);
            }}
          >
            <textarea
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={onKeyDown}
              rows={2}
              maxLength={2000}
              placeholder={ready.length ? "Ask a question about your documents" : "Upload a document to start asking"}
              disabled={ready.length === 0}
              aria-label="Your question"
            />
            {streaming ? (
              <button type="button" className="btn btn-quiet" onClick={() => abortRef.current?.abort()}>
                Stop
              </button>
            ) : (
              <button className="btn btn-primary" disabled={!input.trim() || ready.length === 0}>
                Ask
              </button>
            )}
          </form>
        </div>
      </div>
    </main>
  );
}
