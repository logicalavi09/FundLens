import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Bot, MessageSquarePlus, Send, Trash2, UserRound } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { api, apiPaths, errorMessage } from '../lib/api'
import { formatDateTime } from '../lib/format'
import FundSearchPicker from '../components/FundSearchPicker.jsx'
import { Notice, PageHeader, Spinner, StatusDot } from '../components/ui'

const SUGGESTIONS = [
  'Explain how this fund has performed over 1, 3 and 5 years.',
  'How volatile has this fund been, and what was its worst drawdown?',
  'What should I understand before comparing this fund with another?',
]

function AnswerText({ text }) {
  const paragraphs = String(text || '')
    .split(/\n{1,}/)
    .map((line) => line.trim())
    .filter(Boolean)
  return (
    <div className="space-y-2.5 text-[0.95rem] leading-relaxed">
      {paragraphs.map((paragraph, index) => (
        <p key={index} className="whitespace-pre-wrap">{paragraph}</p>
      ))}
    </div>
  )
}

function SourceList({ sources }) {
  if (!sources?.length) return null
  return (
    <div className="mt-4 border-t border-line pt-3">
      <p className="text-xs font-semibold text-ink-soft">Sources cited</p>
      <ol className="mt-2 space-y-1.5 list-none p-0">
        {sources.map((source, index) => (
          <li key={`${source.document_id}-${source.chunk_index ?? index}`} className="text-xs text-muted leading-relaxed">
            <span className="num font-semibold text-ink-soft">[{index + 1}]</span> {source.title}
            {source.source ? ` — ${source.source}` : ''}
            {source.page_number ? `, page ${source.page_number}` : ''}
            {typeof source.similarity === 'number' ? ` · relevance ${source.similarity.toFixed(2)}` : ''}
          </li>
        ))}
      </ol>
    </div>
  )
}

function GuardrailNotice() {
  return (
    <Notice tone="info" title="No recommendation given">
      The request asked for advice the explainer does not give. FundLens can describe what the historical data shows,
      but it will not tell you to buy, sell or hold a fund.
    </Notice>
  )
}

export default function AIExplainerPage() {
  const { isAuthenticated, loading: authLoading } = useAuth()
  const [searchParams] = useSearchParams()
  const [status, setStatus] = useState(null)
  const [statusError, setStatusError] = useState('')
  const [selected, setSelected] = useState([])
  const [mode, setMode] = useState('explain')

  const [question, setQuestion] = useState('')
  const [explaining, setExplaining] = useState(false)
  const [explanation, setExplanation] = useState(null)
  const [explainError, setExplainError] = useState('')

  const [conversations, setConversations] = useState([])
  const [activeId, setActiveId] = useState(null)
  const [messages, setMessages] = useState([])
  const [chatInput, setChatInput] = useState('')
  const [sending, setSending] = useState(false)
  const [chatError, setChatError] = useState('')
  const [loadingConversation, setLoadingConversation] = useState(false)
  const threadEndRef = useRef(null)
  const bootstrapped = useRef(false)

  useEffect(() => {
    let active = true
    api
      .get(apiPaths.aiStatus)
      .then((response) => {
        if (active) setStatus(response.data)
      })
      .catch((err) => {
        if (active) setStatusError(errorMessage(err))
      })
    return () => {
      active = false
    }
  }, [])

  useEffect(() => {
    if (bootstrapped.current) return
    bootstrapped.current = true
    const raw = searchParams.get('funds') || searchParams.get('fund') || ''
    const ids = [...new Set(raw.split(',').filter(Boolean))].slice(0, 4)
    if (!ids.length) return
    Promise.all(ids.map((id) => api.get(apiPaths.fund(id)).then((res) => res.data).catch(() => null))).then((funds) => {
      setSelected(funds.filter(Boolean))
    })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const loadConversations = useCallback(async () => {
    try {
      const response = await api.get(apiPaths.conversations)
      setConversations(response.data.items || [])
    } catch (err) {
      setChatError(errorMessage(err))
    }
  }, [])

  useEffect(() => {
    if (mode === 'chat' && isAuthenticated) loadConversations()
  }, [mode, isAuthenticated, loadConversations])

  useEffect(() => {
    if (threadEndRef.current) threadEndRef.current.scrollIntoView({ block: 'nearest' })
  }, [messages, sending])

  const selectedIds = useMemo(() => selected.map((fund) => fund.id), [selected])
  const providerReady = Boolean(status?.configured)

  const runExplain = async (promptText) => {
    setExplainError('')
    if (selected.length === 0) {
      setExplainError('Select at least one fund so the explanation is tied to verified metrics.')
      return
    }
    setExplaining(true)
    try {
      const response = await api.post(apiPaths.aiExplain, {
        fund_ids: selectedIds,
        question: promptText.trim() || null,
      })
      setExplanation(response.data)
    } catch (err) {
      setExplanation(null)
      setExplainError(errorMessage(err))
    } finally {
      setExplaining(false)
    }
  }

  const handleExplainSubmit = (event) => {
    event.preventDefault()
    runExplain(question)
  }

  const openConversation = async (conversationId) => {
    setChatError('')
    setActiveId(conversationId)
    setLoadingConversation(true)
    try {
      const response = await api.get(apiPaths.conversation(conversationId))
      setMessages(response.data.messages || [])
    } catch (err) {
      setChatError(errorMessage(err))
      setMessages([])
    } finally {
      setLoadingConversation(false)
    }
  }

  const newConversation = () => {
    setActiveId(null)
    setMessages([])
    setChatError('')
  }

  const sendChat = async (event) => {
    event.preventDefault()
    const text = chatInput.trim()
    if (!text) return
    setChatError('')
    setSending(true)
    try {
      const response = await api.post(apiPaths.aiChat, {
        message: text,
        conversation_id: activeId,
        fund_ids: selectedIds,
      })
      const data = response.data
      setMessages((current) => [...current, data.user_message, data.assistant_message])
      setActiveId(data.conversation_id)
      setChatInput('')
      loadConversations()
    } catch (err) {
      setChatError(errorMessage(err))
    } finally {
      setSending(false)
    }
  }

  const removeConversation = async (conversationId) => {
    if (!window.confirm('Delete this conversation? This cannot be undone.')) return
    try {
      await api.delete(apiPaths.conversation(conversationId))
      if (activeId === conversationId) newConversation()
      setConversations((items) => items.filter((item) => item.conversation_id !== conversationId))
    } catch (err) {
      setChatError(errorMessage(err))
    }
  }

  return (
    <div>
      <PageHeader
        title="Ask the explainer"
        lead="Get a plain-language reading of verified metrics, grounded in a curated knowledge base. The explainer describes evidence; it does not recommend funds."
      />

      {statusError ? (
        <Notice tone="warn" title="Could not read explainer status">
          {statusError}
        </Notice>
      ) : null}

      {status ? (
        <div className="panel flex flex-col gap-2 px-4 py-3 text-sm sm:flex-row sm:items-center sm:justify-between">
          <span className="flex items-center gap-2">
            <StatusDot tone={providerReady ? 'ok' : 'warn'} />
            {providerReady ? (
              <span>
                Provider <strong>{status.provider}</strong>
                {status.model ? ` · ${status.model}` : ''} · {status.document_count} knowledge document
                {status.document_count === 1 ? '' : 's'}
              </span>
            ) : (
              <span>The AI provider is not configured on the server yet.</span>
            )}
          </span>
          <span className="text-xs text-muted">
            {status.embeddings_configured ? `Embeddings: ${status.embedding_model}` : 'Embeddings not configured'}
          </span>
        </div>
      ) : null}

      {status && !providerReady ? (
        <div className="mt-4">
          <Notice tone="warn" title="AI answers are unavailable until a provider key is set">
            Set <code>GROQ_API_KEY</code> or <code>OPENAI_API_KEY</code> (and model names) in the backend environment,
            then restart the API. Charts, comparisons and every number on FundLens keep working without it.
          </Notice>
        </div>
      ) : null}

      <div className="mt-5 flex gap-1 border-b border-line" role="tablist" aria-label="Explainer mode">
        <button
          type="button"
          role="tab"
          aria-selected={mode === 'explain'}
          onClick={() => setMode('explain')}
          className={`cursor-pointer border-0 border-b-2 bg-transparent px-4 py-2 text-sm font-semibold -mb-px ${
            mode === 'explain' ? 'border-brass text-ink' : 'border-transparent text-muted hover:text-ink'
          }`}
        >
          One-off explanation
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={mode === 'chat'}
          onClick={() => setMode('chat')}
          className={`cursor-pointer border-0 border-b-2 bg-transparent px-4 py-2 text-sm font-semibold -mb-px ${
            mode === 'chat' ? 'border-brass text-ink' : 'border-transparent text-muted hover:text-ink'
          }`}
        >
          Conversation
        </button>
      </div>

      <div className="mt-5 panel p-4 md:p-5">
        <FundSearchPicker selected={selected} onChange={setSelected} max={4} placeholder="Add funds for context (optional for general questions)" />
        <p className="mt-2 text-xs text-muted">
          Selected funds are sent as structured, verified metrics — never raw NAV rows. Without a fund, questions are
          answered from the knowledge base only.
        </p>
      </div>

      {mode === 'explain' ? (
        <section className="mt-6">
          <form onSubmit={handleExplainSubmit} className="panel p-4 md:p-5">
            <label className="label" htmlFor="explain-question">
              Add a focus question (optional)
            </label>
            <div className="flex flex-col gap-3 sm:flex-row">
              <input
                id="explain-question"
                className="field flex-1"
                maxLength={1000}
                value={question}
                onChange={(event) => setQuestion(event.target.value)}
                placeholder="For example: which of these had the steadier ride?"
              />
              <button type="submit" className="btn btn-primary" disabled={explaining || selected.length === 0}>
                {explaining ? 'Explaining…' : 'Explain these funds'}
              </button>
            </div>
            <div className="mt-3 flex flex-wrap gap-2">
              {SUGGESTIONS.map((suggestion) => (
                <button
                  key={suggestion}
                  type="button"
                  className="tag cursor-pointer hover:!border-ink bg-transparent border border-line"
                  onClick={() => {
                    setQuestion(suggestion)
                    runExplain(suggestion)
                  }}
                  disabled={explaining || selected.length === 0}
                >
                  {suggestion}
                </button>
              ))}
            </div>
          </form>

          {explainError ? (
            <div className="mt-4">
              <Notice tone="error" title="Could not generate the explanation">
                {explainError}
              </Notice>
            </div>
          ) : null}

          {explanation ? (
            <article className="mt-5 panel p-5 md:p-6">
              {explanation.guardrail_triggered ? (
                <div className="mb-4">
                  <GuardrailNotice />
                </div>
              ) : null}
              <AnswerText text={explanation.answer} />
              <SourceList sources={explanation.sources} />
              <p className="mt-4 text-xs text-muted">
                {explanation.provider}
                {explanation.model ? ` · ${explanation.model}` : ''}
                {explanation.latency_ms ? ` · ${explanation.latency_ms} ms` : ''} · Educational information only, not
                investment advice.
              </p>
            </article>
          ) : null}

          {!explanation && !explaining && !explainError ? (
            <div className="mt-5 panel px-6 py-8 text-center">
              <Bot size={24} className="mx-auto text-brass" aria-hidden="true" />
              <h2 className="mt-3 text-lg">Pick a fund and ask for a reading</h2>
              <p className="mx-auto mt-2 max-w-xl text-sm leading-relaxed text-muted">
                The explainer receives computed metrics for the funds you select: returns by window, volatility, Sharpe
                ratio, drawdown and rolling return ranges. It cites relevant passages from the knowledge base when
                available. You can try it without signing in.
              </p>
            </div>
          ) : null}
        </section>
      ) : (
        <section className="mt-6 grid gap-5 lg:grid-cols-[260px_minmax(0,1fr)]">
          <aside className="panel p-3">
            {!isAuthenticated ? (
              <p className="p-2 text-sm text-muted">
                {authLoading ? 'Checking your session…' : 'Sign in to start a conversation and keep its history.'}
              </p>
            ) : (
              <>
                <button type="button" className="btn btn-primary w-full" onClick={newConversation}>
                  <MessageSquarePlus size={15} aria-hidden="true" /> New conversation
                </button>
                <ul className="mt-3 space-y-1 list-none p-0 max-h-[420px] overflow-y-auto">
                  {conversations.length === 0 ? (
                    <li className="px-2 py-2 text-xs text-muted">No conversations yet.</li>
                  ) : null}
                  {conversations.map((conversation) => (
                    <li key={conversation.conversation_id} className="flex items-stretch gap-1">
                      <button
                        type="button"
                        onClick={() => openConversation(conversation.conversation_id)}
                        className={`min-w-0 flex-1 rounded px-2.5 py-2 text-left text-sm cursor-pointer border-0 ${
                          activeId === conversation.conversation_id
                            ? 'bg-[#e6eeea] font-semibold text-ink'
                            : 'bg-transparent text-ink-soft hover:bg-[#eef4f1]'
                        }`}
                      >
                        <span className="block truncate">{conversation.title}</span>
                        <span className="mt-0.5 block text-[0.7rem] font-normal text-muted">
                          {conversation.message_count} messages · {formatDateTime(conversation.last_message_at)}
                        </span>
                      </button>
                      <button
                        type="button"
                        aria-label={`Delete conversation ${conversation.title}`}
                        onClick={() => removeConversation(conversation.conversation_id)}
                        className="rounded px-1.5 text-muted hover:text-down hover:bg-[#f8e7e4] cursor-pointer bg-transparent border-0"
                      >
                        <Trash2 size={14} aria-hidden="true" />
                      </button>
                    </li>
                  ))}
                </ul>
              </>
            )}
          </aside>

          <div className="panel flex min-h-[460px] flex-col">
            {!isAuthenticated ? (
              <div className="flex flex-1 flex-col items-center justify-center px-6 py-10 text-center">
                <UserRound size={24} className="text-brass" aria-hidden="true" />
                <h2 className="mt-3 text-lg">Conversations are tied to your account</h2>
                <p className="mt-2 max-w-md text-sm text-muted">
                  Sign in to keep follow-up questions and answers together. The one-off explanation tab works without
                  an account.
                </p>
                <Link to="/login" state={{ from: '/ask' }} className="btn btn-primary mt-4">
                  Sign in
                </Link>
              </div>
            ) : (
              <>
                <div className="flex-1 space-y-4 overflow-y-auto px-4 py-4 md:px-5 max-h-[520px]">
                  {loadingConversation ? <Spinner label="Loading conversation" /> : null}
                  {!loadingConversation && messages.length === 0 ? (
                    <div className="py-8 text-center text-sm text-muted">
                      Ask a question about the selected funds or about mutual fund concepts. Answers stay grounded in
                      the verified metrics and knowledge documents.
                    </div>
                  ) : null}
                  {messages.map((message) => (
                    <div key={message.id} className={message.role === 'user' ? 'flex justify-end' : ''}>
                      <div
                        className={`max-w-[92%] rounded-[6px] px-4 py-3 text-sm ${
                          message.role === 'user' ? 'bg-ink text-paper' : 'bg-[#f1f6f3] border border-line'
                        }`}
                      >
                        {message.role === 'assistant' ? (
                          <>
                            <AnswerText text={message.content} />
                            <SourceList sources={message.sources} />
                          </>
                        ) : (
                          <p className="whitespace-pre-wrap">{message.content}</p>
                        )}
                      </div>
                    </div>
                  ))}
                  {sending ? (
                    <div className="text-sm text-muted flex items-center gap-2" role="status">
                      <span className="inline-block h-2 w-2 rounded-full bg-brass animate-pulse" /> Reading the metrics
                      and knowledge base…
                    </div>
                  ) : null}
                  <div ref={threadEndRef} />
                </div>

                {chatError ? (
                  <div className="px-4 pb-2">
                    <Notice tone="error">{chatError}</Notice>
                  </div>
                ) : null}

                <form onSubmit={sendChat} className="border-t border-line p-3 md:p-4 flex gap-2">
                  <label htmlFor="chat-input" className="sr-only">
                    Message
                  </label>
                  <textarea
                    id="chat-input"
                    className="field flex-1 resize-none"
                    rows={2}
                    maxLength={2000}
                    value={chatInput}
                    onChange={(event) => setChatInput(event.target.value)}
                    onKeyDown={(event) => {
                      if (event.key === 'Enter' && !event.shiftKey) {
                        event.preventDefault()
                        if (!sending && chatInput.trim()) sendChat(event)
                      }
                    }}
                    placeholder="Ask about the selected funds or a mutual fund concept"
                  />
                  <button type="submit" className="btn btn-primary self-end" disabled={sending || !chatInput.trim()}>
                    <Send size={15} aria-hidden="true" /> Send
                  </button>
                </form>
              </>
            )}
          </div>
        </section>
      )}
    </div>
  )
}
