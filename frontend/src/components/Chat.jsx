import { useEffect, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { api, streamChat } from "../api.js";

const EXAMPLES = [
  "What are the key points in this document?",
  "Which dates or deadlines should I know about?",
  "What evidence supports the main conclusion?",
];

const FOLLOW_UPS = [
  "Can you summarize that?",
  "What are the key dates or amounts?",
  "Which source supports this?",
];

function Icon({ name }) {
  const paths = {
    menu: <><path d="M4 7h16M4 12h16M4 17h16" /></>,
    send: <><path d="m22 2-7 20-4-9-9-4Z" /><path d="M22 2 11 13" /></>,
    copy: <><rect x="8" y="8" width="12" height="12" rx="2" /><path d="M16 8V5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h3" /></>,
    refresh: <><path d="M20 7v5h-5" /><path d="M20 12a8 8 0 1 0 2 5" /></>,
    stop: <rect x="6" y="6" width="12" height="12" rx="2" />,
  };
  return (
    <svg className="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {paths[name]}
    </svg>
  );
}

function sourcePageLabel(source) {
  if (!source.filename.toLowerCase().endsWith(".pdf")) return "Document passage";
  return source.page_start === source.page_end
    ? `Page ${source.page_start}`
    : `Pages ${source.page_start}–${source.page_end}`;
}

export function remarkCitations() {
  return (tree) => {
    function walk(node) {
      if (!Array.isArray(node.children)) return;
      const children = [];
      for (const child of node.children) {
        if (child.type === "text" && typeof child.value === "string") {
          const pattern = /【(\d+)】|\[(\d+)\]/g;
          let cursor = 0;
          let found = false;
          let match;
          while ((match = pattern.exec(child.value)) !== null) {
            found = true;
            if (match.index > cursor) {
              children.push({ type: "text", value: child.value.slice(cursor, match.index) });
            }
            const number = match[1] || match[2];
            children.push({
              type: "link",
              url: `citation:${number}`,
              children: [{ type: "text", value: number }],
            });
            cursor = match.index + match[0].length;
          }
          if (found && cursor < child.value.length) {
            children.push({ type: "text", value: child.value.slice(cursor) });
          }
          if (!found) children.push(child);
        } else {
          if (child.type !== "link") walk(child);
          children.push(child);
        }
      }
      node.children = children;
    }
    walk(tree);
  };
}

export function safeMarkdownUrl(url) {
  if (url.startsWith("citation:")) return url;
  const protocol = url.match(/^([a-z][a-z\d+.-]*):/i)?.[1]?.toLowerCase();
  return !protocol || ["http", "https", "mailto", "tel"].includes(protocol) ? url : "";
}

export function AnswerMarkdown({ content, sources, onCitation }) {
  return (
    <div className="answer-content">
      <ReactMarkdown
        remarkPlugins={[remarkGfm, remarkCitations]}
        urlTransform={safeMarkdownUrl}
        components={{
          a: ({ href, children }) => {
            const match = /^citation:(\d+)$/.exec(href || "");
            if (match) {
              const number = Number(match[1]);
              const source = sources.find((item) => item.n === number);
              if (!source) {
                return <span className="cite cite-missing" aria-label={`Source ${number} unavailable`}>{number}</span>;
              }
              return (
                <button
                  type="button"
                  className="cite"
                  aria-label={`Open source ${number}`}
                  onClick={() => onCitation(number)}
                >
                  {number}
                </button>
              );
            }
            if (!href) return <>{children}</>;
            return <a href={href} target="_blank" rel="noreferrer">{children}</a>;
          },
          table: ({ children }) => (
            <div className="markdown-table-wrap">
              <table>{children}</table>
            </div>
          ),
        }}
      >
        {content}
      </ReactMarkdown>
    </div>
  );
}

function SourceSection({ sources, loading, activeNumber, onSelect, sectionRef }) {
  const activeSource = sources.find((source) => source.n === activeNumber);
  if (!loading && sources.length === 0) return null;

  return (
    <section className={`sources${loading ? " is-loading" : ""}`} aria-label="Sources" ref={sectionRef}>
      <h2 className="sources-heading">Sources</h2>
      {sources.length > 0 ? (
        <div className="source-cards">
          {sources.map((source) => (
            <button
              type="button"
              key={source.n}
              className={`source-card${source.n === activeNumber ? " is-active" : ""}`}
              aria-expanded={source.n === activeNumber}
              onClick={() => onSelect(source.n)}
              title={`${source.filename} · ${sourcePageLabel(source)}`}
            >
              <span className="source-card-heading">
                <span className="source-number">{source.n}</span>
                <span className="source-name">{source.filename}</span>
              </span>
              <span className="source-page">{sourcePageLabel(source)}</span>
              <span className="source-preview">{source.snippet}</span>
            </button>
          ))}
        </div>
      ) : (
        <div className="source-cards source-placeholders" aria-hidden="true">
          <div className="source-card-skeleton" />
          <div className="source-card-skeleton" />
        </div>
      )}
      <div className={`source-expanded${activeSource ? " is-open" : ""}`} aria-hidden={!activeSource}>
        <div className="source-expanded-inner">
          {activeSource && (
            <div className="source-highlight">
              <p className="source-expanded-label">
                {activeSource.filename} · {sourcePageLabel(activeSource)}
              </p>
              <blockquote>{activeSource.snippet}</blockquote>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}

function AnswerSkeleton() {
  return (
    <div className="answer-loading" aria-label="Searching your documents">
      <p className="searching-label">Searching your documents...</p>
      <span className="skeleton-line skeleton-long" />
      <span className="skeleton-line skeleton-medium" />
      <span className="skeleton-line skeleton-short" />
    </div>
  );
}

function Turn({ question, answer, onAsk, onRetry }) {
  const sources = answer.sources || [];
  const [activeNumber, setActiveNumber] = useState(null);
  const [copied, setCopied] = useState(false);
  const sourceSectionRef = useRef(null);

  function selectSource(number) {
    setActiveNumber((current) => (current === number ? null : number));
    window.requestAnimationFrame(() => {
      sourceSectionRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    });
  }

  async function copyAnswer() {
    try {
      await navigator.clipboard.writeText(answer.content);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1600);
    } catch {
      onRetry("copy");
    }
  }

  return (
    <article className="turn">
      <p className="question">{question.content}</p>
      <SourceSection
        sources={sources}
        loading={Boolean(answer.pending)}
        activeNumber={activeNumber}
        onSelect={selectSource}
        sectionRef={sourceSectionRef}
      />
      {answer.pending ? (
        <AnswerSkeleton />
      ) : answer.content ? (
        <>
          <AnswerMarkdown content={answer.content} sources={sources} onCitation={selectSource} />
          <div className="answer-actions">
            <button type="button" className="quiet-action" onClick={copyAnswer}>
              <Icon name="copy" />
              {copied ? "Copied" : "Copy"}
            </button>
            <button type="button" className="quiet-action" onClick={() => onRetry(question.content)}>
              <Icon name="refresh" />
              Regenerate
            </button>
          </div>
          <div className="follow-ups" aria-label="Suggested follow-up questions">
            {FOLLOW_UPS.map((suggestion) => (
              <button type="button" className="follow-up" key={suggestion} onClick={() => onAsk(suggestion)}>
                {suggestion}
              </button>
            ))}
          </div>
        </>
      ) : (
        <p className="answer-empty">No answer was produced. Try asking again.</p>
      )}
    </article>
  );
}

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

function resizeTextarea(textarea) {
  textarea.style.height = "auto";
  textarea.style.height = `${Math.min(textarea.scrollHeight, 160)}px`;
}

export default function Chat({
  documents,
  scope,
  onClearScope,
  conversationId,
  onConversationCreated,
  onOpenSidebar,
}) {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [error, setError] = useState(null);
  const abortRef = useRef(null);
  const skipLoad = useRef(null);
  const bottomRef = useRef(null);
  const threadRef = useRef(null);
  const inputRef = useRef(null);
  const shouldAutoScroll = useRef(true);

  const ready = documents.filter((document) => document.status === "ready");
  const scopedCount = scope.length;
  const turns = toTurns(messages);

  useEffect(() => {
    if (!inputRef.current) return;
    resizeTextarea(inputRef.current);
  }, [input]);

  useEffect(() => {
    if (shouldAutoScroll.current) {
      const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      bottomRef.current?.scrollIntoView({
        block: "end",
        behavior: reducedMotion ? "auto" : "smooth",
      });
    }
  }, [messages]);

  useEffect(() => {
    setError(null);
    if (conversationId == null) {
      setMessages([]);
      return undefined;
    }
    if (skipLoad.current === conversationId) {
      skipLoad.current = null;
      return undefined;
    }

    let cancelled = false;
    async function loadMessages() {
      try {
        const rows = await api.messages(conversationId);
        if (!cancelled) {
          shouldAutoScroll.current = true;
          setMessages(rows);
        }
      } catch {
        if (!cancelled) {
          setError({
            message: "We couldn't load this conversation. Check your connection and try again.",
            retry: loadMessages,
          });
        }
      }
    }
    loadMessages();
    return () => {
      cancelled = true;
    };
  }, [conversationId]);

  const updateLast = (fn) =>
    setMessages((list) => (list.length ? [...list.slice(0, -1), fn(list[list.length - 1])] : list));

  async function ask(question) {
    const text = question.trim();
    if (!text || streaming || ready.length === 0) return;
    setInput("");
    setError(null);
    shouldAutoScroll.current = true;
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
            updateLast((message) => ({ ...message, sources: data }));
          } else if (name === "token") {
            updateLast((message) => ({ ...message, content: message.content + data.text }));
          } else if (name === "error") {
            setError({
              message: "I couldn't complete that answer. Check your connection and try again.",
              retry: () => ask(text),
            });
          }
        },
      });
    } catch (err) {
      if (err.name !== "AbortError") {
        setError({
          message: "I couldn't complete that answer. Check your connection and try again.",
          retry: () => ask(text),
        });
      }
    } finally {
      updateLast((message) => ({ ...message, pending: false }));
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

  function handleThreadScroll() {
    const thread = threadRef.current;
    if (!thread) return;
    shouldAutoScroll.current = thread.scrollHeight - thread.scrollTop - thread.clientHeight < 96;
  }

  const scopeText = scopedCount > 0
    ? `Searching ${scopedCount} selected ${scopedCount === 1 ? "document" : "documents"}`
    : `Searching all ${ready.length} ${ready.length === 1 ? "document" : "documents"}`;

  return (
    <main className="chat">
      <header className="chat-topbar">
        <button type="button" className="icon-button mobile-menu" aria-label="Open menu" onClick={onOpenSidebar}>
          <Icon name="menu" />
        </button>
        <span className="mobile-brand">DocQA</span>
      </header>
      <div className="thread" ref={threadRef} onScroll={handleThreadScroll}>
        <div className="thread-inner">
          {turns.length === 0 ? (
            <div className="welcome">
              <h1>{ready.length ? "What would you like to know?" : "Ask your documents"}</h1>
              <p>
                {ready.length
                  ? "Clear, cited answers drawn from the documents you choose."
                  : "Upload a document to get clear answers with sources you can verify."}
              </p>
              <div className="examples">
                {EXAMPLES.map((example) => (
                  <button
                    type="button"
                    key={example}
                    className="example"
                    disabled={ready.length === 0 || streaming}
                    onClick={() => ask(example)}
                  >
                    {example}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            turns.map((turn, index) => (
              <Turn
                key={turn.question.id ?? `local-${index}`}
                {...turn}
                onAsk={ask}
                onRetry={(value) => {
                  if (value === "copy") {
                    setError({ message: "Copy isn't available in this browser. Select the answer text to copy it." });
                  } else {
                    ask(value);
                  }
                }}
              />
            ))
          )}
          {error && (
            <div className="inline-notice chat-error" role="alert">
              <p>{error.message}</p>
              {error.retry && (
                <button type="button" className="notice-retry" onClick={error.retry}>
                  Retry
                </button>
              )}
            </div>
          )}
          <div ref={bottomRef} />
        </div>
      </div>

      <div className="composer">
        <div className="composer-inner">
          <form
            className="composer-form"
            onSubmit={(event) => {
              event.preventDefault();
              ask(input);
            }}
          >
            <textarea
              ref={inputRef}
              value={input}
              onChange={(event) => setInput(event.target.value)}
              onKeyDown={onKeyDown}
              rows={1}
              maxLength={2000}
              placeholder={ready.length ? "Ask a question about your documents" : "Upload a document to start asking"}
              disabled={ready.length === 0 || streaming}
              aria-label="Your question"
            />
            <div className="composer-actions">
              {streaming && (
                <button
                  type="button"
                  className="stop-button"
                  aria-label="Stop generating"
                  onClick={() => abortRef.current?.abort()}
                >
                  <Icon name="stop" />
                </button>
              )}
              <button
                type="submit"
                className="send-button"
                disabled={!input.trim() || ready.length === 0 || streaming}
                aria-label="Send question"
              >
                <Icon name="send" />
              </button>
            </div>
          </form>
          {ready.length > 0 && (
            <p className="scope">
              {scopeText}
              {scopedCount > 0 && (
                <>
                  <span className="scope-separator">·</span>
                  <button type="button" className="link" onClick={onClearScope}>
                    Search all
                  </button>
                </>
              )}
            </p>
          )}
        </div>
      </div>
    </main>
  );
}
