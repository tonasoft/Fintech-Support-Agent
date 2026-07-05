const { useState, useEffect, useRef, useCallback } = React;

function fmtMoney(n) {
  if (typeof n !== "number") return n;
  const sign = n < 0 ? "-" : "";
  return `${sign}$${Math.abs(n).toFixed(2)}`;
}

function AccountsSidebar({ accounts, refreshKey }) {
  const [data, setData] = useState(accounts || []);

  useEffect(() => {
    fetch("/api/bank/accounts")
      .then((r) => r.json())
      .then(setData)
      .catch(() => {});
  }, [refreshKey]);

  return (
    <div className="sidebar">
      <h2>Accounts</h2>
      {data.map((a) => (
        <div className="account-card" key={a.id}>
          <div className="account-nickname">{a.nickname}</div>
          <div className="account-id">{a.id}</div>
          <div className="account-balance">{fmtMoney(a.balance)}</div>
        </div>
      ))}
      <p className="hint">Try: "What's my checking balance?", "Show my last 5 transactions",
      "Transfer $200 to John", "Flag that QuickCash charge as suspicious".</p>
    </div>
  );
}

function ToolCallCard({ event }) {
  const { name, args, result, meta } = event;
  let variant = "neutral";
  let label = "Tool call";
  if (meta?.awaiting_confirmation) { variant = "warn"; label = "Awaiting confirmation"; }
  else if (meta?.blocked) { variant = "danger"; label = "BLOCKED by confirmation gate"; }
  else if (meta?.executed) { variant = "success"; label = "Executed"; }
  else if (meta?.error || result?.error) { variant = "danger"; label = "Error"; }

  return (
    <div className={`tool-card tool-${variant}`}>
      <div className="tool-card-header">
        <span className="tool-card-badge">⚙ function call</span>
        <span className="tool-card-name">{name}</span>
        <span className={`tool-card-label label-${variant}`}>{label}</span>
      </div>
      <div className="tool-card-body">
        <div className="tool-card-col">
          <div className="tool-card-caption">args</div>
          <pre>{JSON.stringify(args, null, 2)}</pre>
        </div>
        <div className="tool-card-col">
          <div className="tool-card-caption">result</div>
          <pre>{JSON.stringify(result, null, 2)}</pre>
        </div>
      </div>
    </div>
  );
}

function ConfirmationPrompt({ event, onRespond, disabled }) {
  if (!event?.meta?.awaiting_confirmation) return null;
  const r = event.result;
  return (
    <div className="confirm-box">
      <div>
        Confirm: transfer <strong>{fmtMoney(r.amount)}</strong> from{" "}
        <strong>{r.from_account_id}</strong> to <strong>{r.to_account_id}</strong>
        {r.memo ? <> ({r.memo})</> : null}?
      </div>
      <div className="confirm-actions">
        <button className="btn-confirm" disabled={disabled} onClick={() => onRespond("Yes, I confirm the transfer.")}>
          Yes, confirm
        </button>
        <button className="btn-cancel" disabled={disabled} onClick={() => onRespond("No, cancel the transfer.")}>
          No, cancel
        </button>
      </div>
    </div>
  );
}

function Message({ msg }) {
  if (msg.role === "tool_events") {
    return (
      <div className="tool-events">
        {msg.events.map((e, i) => <ToolCallCard event={e} key={i} />)}
      </div>
    );
  }
  return (
    <div className={`bubble-row ${msg.role}`}>
      <div className={`bubble ${msg.role}`}>{msg.content}</div>
    </div>
  );
}

function App() {
  const [messages, setMessages] = useState([
    { role: "assistant", content: "Hi, I'm the Nimbus Bank support assistant. I can check balances, list transactions, transfer funds, or flag suspicious activity. How can I help?" },
  ]);
  const [input, setInput] = useState("");
  const [sessionId, setSessionId] = useState(null);
  const [busy, setBusy] = useState(false);
  const [accountsRefresh, setAccountsRefresh] = useState(0);
  const [lastPendingEvent, setLastPendingEvent] = useState(null);
  const scrollRef = useRef(null);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [messages]);

  const send = useCallback(async (text) => {
    if (!text.trim() || busy) return;
    setBusy(true);
    setMessages((m) => [...m, { role: "user", content: text }]);
    setInput("");

    try {
      const resp = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: sessionId, message: text }),
      });
      const data = await resp.json();
      if (!resp.ok) {
        setMessages((m) => [...m, { role: "assistant", content: `⚠ ${data.detail || "Something went wrong."}` }]);
        setBusy(false);
        return;
      }
      setSessionId(data.session_id);

      if (data.events && data.events.length) {
        setMessages((m) => [...m, { role: "tool_events", events: data.events }]);
        const pending = [...data.events].reverse().find((e) => e.meta?.awaiting_confirmation);
        setLastPendingEvent(pending || null);
        if (data.events.some((e) => e.meta?.executed || e.meta?.error)) {
          setAccountsRefresh((n) => n + 1);
        }
      } else {
        setLastPendingEvent(null);
      }

      setMessages((m) => [...m, { role: "assistant", content: data.reply }]);
    } catch (err) {
      setMessages((m) => [...m, { role: "assistant", content: `⚠ Network error: ${err.message}` }]);
    }
    setBusy(false);
  }, [busy, sessionId]);

  return (
    <div className="app">
      <AccountsSidebar refreshKey={accountsRefresh} />
      <div className="chat-panel">
        <div className="chat-header">
          <h1>Nimbus Bank Support</h1>
          <span className="model-pill">GPT-4o · function calling</span>
        </div>
        <div className="chat-scroll" ref={scrollRef}>
          {messages.map((m, i) => <Message msg={m} key={i} />)}
          {lastPendingEvent && (
            <ConfirmationPrompt event={lastPendingEvent} disabled={busy} onRespond={(t) => { setLastPendingEvent(null); send(t); }} />
          )}
          {busy && <div className="typing">assistant is thinking…</div>}
        </div>
        <form className="input-bar" onSubmit={(e) => { e.preventDefault(); send(input); }}>
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask about your balance, transactions, or send a transfer…"
            disabled={busy}
          />
          <button type="submit" disabled={busy || !input.trim()}>Send</button>
        </form>
      </div>
    </div>
  );
}

ReactDOM.createRoot(document.getElementById("root")).render(<App />);
