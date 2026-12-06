import React, { useState, useEffect, useRef, useCallback } from 'react';
import {
  Sparkles,
  Send,
  Plus,
  Trash2,
  MessageSquare,
  User,
  Building,
  Shield,
  AlertTriangle,
  CheckCircle,
  Clock,
  FileText,
  Eye,
  ChevronDown,
  ChevronRight,
  Activity,
  Globe,
  Search,
  Brain,
  Terminal,
  Network,
  ExternalLink,
  PanelRightClose,
  PanelRightOpen,
  Bot,
  Layers,
} from 'lucide-react';

interface ToolTraceItem {
  step?: number;
  tool: string;
  label: string;
  args?: Record<string, any>;
  summary?: string;
  duration_ms?: number;
}

interface ActionReceipt {
  type: 'watchlist_added' | 'entity_blacklisted' | 'compliance_note_saved' | 'attestation_ready' | string;
  title: string;
  entity_id?: string;
  entity_name?: string;
  watchlist_name?: string;
  risk_level?: string;
  reason?: string;
  note_text?: string;
  risk_assessment?: string;
  action_taken?: string;
  search_history_id?: number;
  decision?: string;
  justification?: string;
  entity_identifier?: string;
  subject?: string;
}

interface ChatMessage {
  id: number | string;
  session_id: number;
  role: 'user' | 'assistant';
  content: string;
  reasoning_summary?: string | null;
  tool_calls_trace?: ToolTraceItem[];
  entities?: any[];
  actions_taken?: ActionReceipt[];
  suggested_followups?: string[];
  token_usage?: { total_tokens?: number; model?: string } | null;
  created_at?: string;
}

interface SessionSummary {
  id: number;
  title: string;
  focused_entity_id?: string | null;
  focused_entity_name?: string | null;
  last_search_history_id?: number | null;
  message_count?: number;
  entity_count?: number;
  created_at?: string;
  updated_at?: string;
}

interface AIInvestigatorChatProps {
  initialEntity?: any | null;
  onConsumeInitialEntity?: () => void;
  onDownloadAttestation?: (
    searchHistoryId: number,
    options?: { decision?: string; justification?: string; entity_identifier?: string }
  ) => void;
  showToast?: (message: string, type?: 'success' | 'error' | 'warning' | 'info') => void;
}

/**
 * Lightweight, safe Markdown renderer for structured compliance responses.
 */
const RichMarkdown: React.FC<{ content: string }> = ({ content }) => {
  if (!content) return null;

  const renderInline = (text: string): React.ReactNode[] => {
    const parts = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
    return parts.map((part, idx) => {
      if (part.startsWith('**') && part.endsWith('**')) {
        return (
          <strong key={idx} className="font-semibold text-slate-900">
            {part.slice(2, -2)}
          </strong>
        );
      }
      if (part.startsWith('`') && part.endsWith('`')) {
        return (
          <code
            key={idx}
            className="px-1.5 py-0.5 bg-slate-100 text-indigo-700 rounded text-[12px] font-mono border border-slate-200"
          >
            {part.slice(1, -1)}
          </code>
        );
      }
      return <React.Fragment key={idx}>{part}</React.Fragment>;
    });
  };

  const lines = content.split('\n');
  const elements: React.ReactNode[] = [];
  let listItems: { ordered: boolean; text: string }[] = [];
  let tableRows: string[][] = [];

  const flushList = (keyPrefix: string) => {
    if (listItems.length === 0) return;
    const isOrdered = listItems[0].ordered;
    const Tag = isOrdered ? 'ol' : 'ul';
    elements.push(
      <Tag
        key={`list-${keyPrefix}`}
        className={`my-2 space-y-1 pl-5 ${isOrdered ? 'list-decimal' : 'list-disc'} text-slate-700`}
      >
        {listItems.map((item, i) => (
          <li key={i} className="leading-relaxed">
            {renderInline(item.text)}
          </li>
        ))}
      </Tag>
    );
    listItems = [];
  };

  const flushTable = (keyPrefix: string) => {
    if (tableRows.length === 0) return;
    const separatorRe = new RegExp('^[\\s:-]+$');
    const filtered = tableRows.filter(
      (row) => !row.every((cell) => separatorRe.test(cell))
    );
    if (filtered.length > 0) {
      const [header, ...body] = filtered;
      elements.push(
        <div key={`tbl-${keyPrefix}`} className="my-3 overflow-x-auto rounded-lg border border-slate-200">
          <table className="min-w-full text-xs text-left">
            <thead className="bg-slate-100 text-slate-700 font-semibold border-b border-slate-200">
              <tr>
                {header.map((cell, ci) => (
                  <th key={ci} className="px-3 py-2">
                    {renderInline(cell.trim())}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 bg-white">
              {body.map((row, ri) => (
                <tr key={ri} className="hover:bg-slate-50">
                  {row.map((cell, ci) => (
                    <td key={ci} className="px-3 py-2 text-slate-700">
                      {renderInline(cell.trim())}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
    }
    tableRows = [];
  };

  lines.forEach((rawLine, idx) => {
    const line = rawLine.trimEnd();
    const trimmed = line.trim();

    // Table detection
    if (trimmed.startsWith('|') && trimmed.endsWith('|') && trimmed.length > 2) {
      flushList(String(idx));
      const cells = trimmed
        .slice(1, -1)
        .split('|')
        .map((c) => c.trim());
      tableRows.push(cells);
      return;
    } else if (tableRows.length > 0) {
      flushTable(String(idx));
    }

    if (!trimmed) {
      flushList(String(idx));
      return;
    }

    // Headings
    if (trimmed.startsWith('#### ')) {
      flushList(String(idx));
      elements.push(
        <h5 key={idx} className="text-xs font-bold uppercase tracking-wider text-slate-600 mt-3 mb-1">
          {renderInline(trimmed.slice(5))}
        </h5>
      );
      return;
    }
    if (trimmed.startsWith('### ')) {
      flushList(String(idx));
      elements.push(
        <h4 key={idx} className="text-sm font-bold text-slate-900 mt-3.5 mb-1.5">
          {renderInline(trimmed.slice(4))}
        </h4>
      );
      return;
    }
    if (trimmed.startsWith('## ')) {
      flushList(String(idx));
      elements.push(
        <h3 key={idx} className="text-base font-bold text-slate-900 mt-4 mb-1.5 border-b border-slate-100 pb-1">
          {renderInline(trimmed.slice(3))}
        </h3>
      );
      return;
    }

    // Bullet list
    const bulletMatch = trimmed.match(/^[-*•]\s+(.*)$/);
    if (bulletMatch) {
      if (listItems.length > 0 && listItems[0].ordered) flushList(String(idx));
      listItems.push({ ordered: false, text: bulletMatch[1] });
      return;
    }

    // Numbered list
    const orderedMatch = trimmed.match(/^\d+\.\s+(.*)$/);
    if (orderedMatch) {
      if (listItems.length > 0 && !listItems[0].ordered) flushList(String(idx));
      listItems.push({ ordered: true, text: orderedMatch[1] });
      return;
    }

    flushList(String(idx));

    if (trimmed.startsWith('> ')) {
      elements.push(
        <blockquote
          key={idx}
          className="my-2 pl-3 border-l-3 border-indigo-400 bg-indigo-50/50 py-1.5 pr-3 rounded-r text-slate-700 italic"
        >
          {renderInline(trimmed.slice(2))}
        </blockquote>
      );
      return;
    }

    if (/^---+$/.test(trimmed)) {
      elements.push(<hr key={idx} className="my-3 border-slate-200" />);
      return;
    }

    elements.push(
      <p key={idx} className="my-1.5 leading-relaxed text-slate-700">
        {renderInline(trimmed)}
      </p>
    );
  });

  flushList('end');
  flushTable('end');

  return <div className="text-[13.5px] space-y-1">{elements}</div>;
};

const STARTER_PROMPTS = [
  {
    title: 'PEP Mandate & Risk Deep-Dive',
    prompt: 'Investigate Aziz Akhannouch — retrieve his full dossier, political positions, aliases, and explain our Enhanced Due Diligence obligations.',
    badge: 'PEP Screening',
  },
  {
    title: 'Homonym & False-Positive Check',
    prompt: 'Search for Mohammed Alami. My client was born in 1989 in Tangier and works as a software engineer — help me verify if any PEP/sanctions hit is a false positive.',
    badge: 'KYC Disambiguation',
  },
  {
    title: 'International Sanctions Analysis',
    prompt: 'Screen Vladimir Putin and summarize all international sanctions programs, birth details, aliases, and compliance freeze obligations.',
    badge: 'Sanctions',
  },
  {
    title: 'End-to-End Screening + Attestation',
    prompt: 'Screen Société Marocaine de Négoce International — if no confirmed sanctions match is found, prepare a CONFORME LBC/FT attestation.',
    badge: 'LBC/FT Workflow',
  },
];

const AIInvestigatorChat: React.FC<AIInvestigatorChatProps> = ({
  initialEntity,
  onConsumeInitialEntity,
  onDownloadAttestation,
  showToast,
}) => {
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<number | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [focusedEntity, setFocusedEntity] = useState<any | null>(null);
  const [sessionEntities, setSessionEntities] = useState<any[]>([]);
  const [inputValue, setInputValue] = useState('');
  const [isStreaming, setIsStreaming] = useState(false);
  const [liveSteps, setLiveSteps] = useState<
    { label: string; summary?: string; duration_ms?: number; status: 'running' | 'done' }[]
  >([]);
  const [liveStatusText, setLiveStatusText] = useState('');
  const [expandedTraces, setExpandedTraces] = useState<Set<string | number>>(new Set());
  const [dossierOpen, setDossierOpen] = useState(true);
  const [sessionsSidebarOpen, setSessionsSidebarOpen] = useState(true);
  const [isLoadingSessions, setIsLoadingSessions] = useState(false);

  const messagesEndRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLTextAreaElement | null>(null);
  const handledInitialEntityRef = useRef<string | null>(null);

  const getToken = () => localStorage.getItem('access_token') || '';

  const scrollToBottom = useCallback(() => {
    setTimeout(() => {
      messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
    }, 60);
  }, []);

  const fetchSessions = useCallback(async () => {
    setIsLoadingSessions(true);
    try {
      const resp = await fetch('/api/v1/agent-chat/sessions', {
        headers: { Authorization: `Bearer ${getToken()}` },
      });
      if (resp.ok) {
        const data = await resp.json();
        setSessions(data.items || []);
        return data.items || [];
      }
    } catch (err) {
      console.error('Failed to fetch investigation sessions:', err);
    } finally {
      setIsLoadingSessions(false);
    }
    return [];
  }, []);

  const loadSession = useCallback(
    async (sessionId: number) => {
      try {
        const resp = await fetch(`/api/v1/agent-chat/sessions/${sessionId}`, {
          headers: { Authorization: `Bearer ${getToken()}` },
        });
        if (resp.ok) {
          const data = await resp.json();
          setActiveSessionId(sessionId);
          setMessages(data.messages || []);
          setFocusedEntity(data.focused_entity || null);
          setSessionEntities(data.session_entities || []);
          scrollToBottom();
        }
      } catch (err) {
        console.error('Failed to load session:', err);
      }
    },
    [scrollToBottom]
  );

  const createNewSession = useCallback(
    async (entityToFocus?: any | null): Promise<number | null> => {
      try {
        const resp = await fetch('/api/v1/agent-chat/sessions', {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            Authorization: `Bearer ${getToken()}`,
          },
          body: JSON.stringify({
            focused_entity: entityToFocus || null,
          }),
        });
        if (resp.ok) {
          const data = await resp.json();
          const newSession = data.session;
          setSessions((prev) => [newSession, ...prev.filter((s) => s.id !== newSession.id)]);
          setActiveSessionId(newSession.id);
          setMessages([]);
          setFocusedEntity(data.focused_entity || null);
          setSessionEntities(data.session_entities || []);
          return newSession.id;
        }
      } catch (err) {
        console.error('Failed to create investigation session:', err);
        showToast?.('Could not create investigation session.', 'error');
      }
      return null;
    },
    [showToast]
  );

  const deleteSession = async (sessionId: number, e: React.MouseEvent) => {
    e.stopPropagation();
    try {
      const resp = await fetch(`/api/v1/agent-chat/sessions/${sessionId}`, {
        method: 'DELETE',
        headers: { Authorization: `Bearer ${getToken()}` },
      });
      if (resp.ok) {
        const remaining = sessions.filter((s) => s.id !== sessionId);
        setSessions(remaining);
        if (activeSessionId === sessionId) {
          if (remaining.length > 0) {
            loadSession(remaining[0].id);
          } else {
            setActiveSessionId(null);
            setMessages([]);
            setFocusedEntity(null);
            setSessionEntities([]);
          }
        }
      }
    } catch (err) {
      console.error('Failed to delete session:', err);
    }
  };

  const sendMessage = useCallback(
    async (rawText: string, options?: { sessionIdOverride?: number; pinEntity?: any }) => {
      const text = rawText.trim();
      if (!text || isStreaming) return;

      let targetSessionId = options?.sessionIdOverride ?? activeSessionId;
      if (!targetSessionId) {
        targetSessionId = await createNewSession(options?.pinEntity || null);
        if (!targetSessionId) return;
      }

      const tempUserMsg: ChatMessage = {
        id: `temp-u-${Date.now()}`,
        session_id: targetSessionId,
        role: 'user',
        content: text,
        created_at: new Date().toISOString(),
      };

      setInputValue('');
      setMessages((prev) => [...prev, tempUserMsg]);
      setIsStreaming(true);
      setLiveSteps([]);
      setLiveStatusText('Connecting to Sonar AI Investigator...');
      scrollToBottom();

      try {
        const response = await fetch(`/api/v1/agent-chat/sessions/${targetSessionId}/stream`, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            Authorization: `Bearer ${getToken()}`,
          },
          body: JSON.stringify({
            message: text,
            pin_entity: options?.pinEntity || null,
          }),
        });

        if (!response.ok || !response.body) {
          const errText = await response.text();
          throw new Error(errText || `HTTP ${response.status}`);
        }

        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = '';
        let receivedDone = false;

        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });

          const parts = buffer.split('\n\n');
          buffer = parts.pop() || '';

          for (const block of parts) {
            const dataLine = block
              .split('\n')
              .find((l) => l.startsWith('data: '));
            if (!dataLine) continue;

            try {
              const evt = JSON.parse(dataLine.slice(6));
              if (evt.type === 'thinking') {
                setLiveStatusText(evt.message || 'Reasoning...');
              } else if (evt.type === 'tool_start') {
                setLiveStatusText(evt.label || `Running ${evt.tool}...`);
                setLiveSteps((prev) => [
                  ...prev,
                  { label: evt.label || evt.tool, status: 'running' },
                ]);
                scrollToBottom();
              } else if (evt.type === 'tool_end') {
                setLiveSteps((prev) => {
                  const updated = [...prev];
                  for (let i = updated.length - 1; i >= 0; i--) {
                    if (updated[i].status === 'running') {
                      updated[i] = {
                        label: evt.label || updated[i].label,
                        summary: evt.summary,
                        duration_ms: evt.duration_ms,
                        status: 'done',
                      };
                      break;
                    }
                  }
                  return updated;
                });
                setLiveStatusText('Synthesizing compliance findings...');
              } else if (evt.type === 'entity_spotlight' && evt.entity) {
                setFocusedEntity(evt.entity);
                setDossierOpen(true);
              } else if (evt.type === 'action_taken' && evt.action) {
                showToast?.(evt.action.title || 'Compliance action completed', 'success');
              } else if (evt.type === 'done' && evt.payload) {
                receivedDone = true;
                const { session, user_message, assistant_message, focused_entity, session_entities } =
                  evt.payload;
                setMessages((prev) => [
                  ...prev.filter((m) => m.id !== tempUserMsg.id),
                  user_message,
                  assistant_message,
                ]);
                if (focused_entity) {
                  setFocusedEntity(focused_entity);
                }
                if (Array.isArray(session_entities)) {
                  setSessionEntities(session_entities);
                }
                if (session) {
                  setSessions((prev) => [
                    {
                      ...session,
                      message_count: (prev.find((p) => p.id === session.id)?.message_count || 0) + 2,
                      entity_count: (session_entities || []).length,
                    },
                    ...prev.filter((p) => p.id !== session.id),
                  ]);
                }
                scrollToBottom();
              } else if (evt.type === 'error') {
                throw new Error(evt.message || 'Agent stream error');
              }
            } catch (parseErr: any) {
              if (parseErr?.message && !parseErr.message.includes('JSON')) {
                throw parseErr;
              }
            }
          }
        }

        if (!receivedDone && targetSessionId) {
          await loadSession(targetSessionId);
        }
      } catch (err: any) {
        console.error('AI Investigator error:', err);
        showToast?.(`AI Investigator error: ${err.message || 'Failed'}`, 'error');
        setMessages((prev) => [
          ...prev,
          {
            id: `err-${Date.now()}`,
            session_id: targetSessionId!,
            role: 'assistant',
            content: `**Investigation interrupted:** ${err.message || 'Unable to reach AI Investigator service.'}`,
          },
        ]);
      } finally {
        setIsStreaming(false);
        setLiveSteps([]);
        setLiveStatusText('');
        scrollToBottom();
      }
    },
    [activeSessionId, createNewSession, isStreaming, loadSession, scrollToBottom, showToast]
  );

  // Initial mount: either launch deep-dive for `initialEntity` or load most recent session
  useEffect(() => {
    let mounted = true;
    const init = async () => {
      const list = await fetchSessions();
      if (!mounted) return;
      if (!initialEntity && list.length > 0 && !activeSessionId) {
        await loadSession(list[0].id);
      }
    };
    init();
    return () => {
      mounted = false;
    };
  }, []);

  // Handle "Discuss with AI" jump from any search result card
  useEffect(() => {
    if (!initialEntity) return;
    const entityKey = `${initialEntity.id || initialEntity.caption}-${Date.now()}`;
    if (handledInitialEntityRef.current === initialEntity.id) return;
    handledInitialEntityRef.current = initialEntity.id || entityKey;

    const startEntityInvestigation = async () => {
      const name = initialEntity.caption || initialEntity.name || 'this entity';
      const sid = await createNewSession(initialEntity);
      onConsumeInitialEntity?.();
      if (sid) {
        setDossierOpen(true);
        await sendMessage(
          `Provide a complete compliance briefing on **${name}** (ID: \`${initialEntity.id}\`). Summarize their full biographical/corporate profile, aliases, why they appear on sanctions or PEP lists, check any internal history, and advise our compliance next steps.`,
          { sessionIdOverride: sid, pinEntity: initialEntity }
        );
      }
    };
    startEntityInvestigation();
  }, [initialEntity, createNewSession, onConsumeInitialEntity, sendMessage]);

  const switchFocusedEntity = async (entity: any) => {
    setFocusedEntity(entity);
    setDossierOpen(true);
    if (activeSessionId && entity?.id) {
      try {
        await fetch(`/api/v1/agent-chat/sessions/${activeSessionId}`, {
          method: 'PATCH',
          headers: {
            'Content-Type': 'application/json',
            Authorization: `Bearer ${getToken()}`,
          },
          body: JSON.stringify({ focused_entity_id: String(entity.id) }),
        });
      } catch {
        // non-blocking
      }
    }
  };

  const toggleTrace = (msgId: string | number) => {
    setExpandedTraces((prev) => {
      const next = new Set(prev);
      if (next.has(msgId)) next.delete(msgId);
      else next.add(msgId);
      return next;
    });
  };

  const getEntityTopics = (ent: any): string[] => ent?.properties?.topics || [];
  const isEntitySanctioned = (ent: any) =>
    getEntityTopics(ent).some((t) => String(t).toLowerCase().includes('sanction'));
  const isEntityPep = (ent: any) =>
    getEntityTopics(ent).some((t) => String(t).toLowerCase().includes('pep'));

  return (
    <div className="h-[calc(100vh-5.75rem)] flex bg-white rounded-xl shadow-sm border border-slate-200 overflow-hidden">
      {/* LEFT PANE: Persistent Investigation Threads */}
      {sessionsSidebarOpen && (
        <aside className="w-64 bg-slate-50/80 border-r border-slate-200 flex flex-col flex-shrink-0">
          <div className="p-3 border-b border-slate-200">
            <button
              onClick={() => {
                handledInitialEntityRef.current = null;
                createNewSession(null);
              }}
              disabled={isStreaming}
              className="w-full flex items-center justify-center gap-2 px-3 py-2.5 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-semibold shadow-sm transition-colors disabled:opacity-50"
            >
              <Plus className="h-4 w-4" />
              New Investigation
            </button>
          </div>

          <div className="px-3 py-2 text-[10px] font-bold uppercase tracking-wider text-slate-400 flex items-center justify-between">
            <span>Saved Investigations ({sessions.length})</span>
          </div>

          <div className="flex-1 overflow-y-auto px-2 pb-3 space-y-1">
            {isLoadingSessions && sessions.length === 0 ? (
              <div className="text-xs text-slate-400 text-center py-6">Loading sessions...</div>
            ) : sessions.length === 0 ? (
              <div className="text-xs text-slate-400 text-center py-8 px-3">
                No saved investigations yet. Start a conversation to screen &amp; analyze individuals or companies.
              </div>
            ) : (
              sessions.map((s) => {
                const active = s.id === activeSessionId;
                return (
                  <div
                    key={s.id}
                    onClick={() => !isStreaming && loadSession(s.id)}
                    className={`group relative rounded-lg px-2.5 py-2 cursor-pointer transition-colors border ${
                      active
                        ? 'bg-white border-indigo-200 shadow-sm'
                        : 'border-transparent hover:bg-slate-100/90'
                    }`}
                  >
                    <div className="flex items-start justify-between gap-1.5">
                      <div className="min-w-0 flex-1">
                        <div
                          className={`text-xs font-semibold truncate ${
                            active ? 'text-indigo-950' : 'text-slate-700'
                          }`}
                        >
                          {s.title || 'Investigation'}
                        </div>
                        {s.focused_entity_name && (
                          <div className="mt-0.5 inline-flex items-center gap-1 text-[10px] text-indigo-700 bg-indigo-50 px-1.5 py-0.5 rounded max-w-full truncate">
                            <User className="h-2.5 w-2.5 flex-shrink-0" />
                            <span className="truncate">{s.focused_entity_name}</span>
                          </div>
                        )}
                        <div className="mt-1 flex items-center gap-2 text-[10px] text-slate-400">
                          <span>{s.message_count ?? 0} msgs</span>
                          {s.updated_at && (
                            <span>
                              •{' '}
                              {new Date(s.updated_at).toLocaleDateString(undefined, {
                                month: 'short',
                                day: 'numeric',
                              })}
                            </span>
                          )}
                        </div>
                      </div>
                      <button
                        onClick={(e) => deleteSession(s.id, e)}
                        className="opacity-0 group-hover:opacity-100 p-1 text-slate-400 hover:text-red-600 rounded transition-opacity"
                        title="Delete session"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </div>
                );
              })
            )}
          </div>
        </aside>
      )}

      {/* CENTER PANE: Conversational Agent Stream */}
      <div className="flex-1 flex flex-col min-w-0 bg-white">
        {/* Top Investigation Header */}
        <div className="h-13 px-4 py-2.5 border-b border-slate-200 flex items-center justify-between bg-white flex-shrink-0">
          <div className="flex items-center gap-2.5 min-w-0">
            <button
              onClick={() => setSessionsSidebarOpen((v) => !v)}
              className="p-1.5 text-slate-500 hover:text-slate-800 hover:bg-slate-100 rounded-md transition-colors"
              title={sessionsSidebarOpen ? 'Hide threads' : 'Show threads'}
            >
              <MessageSquare className="h-4 w-4" />
            </button>
            <div className="h-8 w-8 rounded-lg bg-gradient-to-br from-indigo-600 to-violet-600 flex items-center justify-center text-white shadow-sm flex-shrink-0">
              <Sparkles className="h-4 w-4" />
            </div>
            <div className="min-w-0">
              <div className="flex items-center gap-2">
                <h2 className="text-sm font-bold text-slate-900 truncate">
                  {sessions.find((s) => s.id === activeSessionId)?.title || 'Sonar AI Investigator'}
                </h2>
                <span className="hidden sm:inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-indigo-50 text-indigo-700 border border-indigo-200">
                  <Activity className="h-2.5 w-2.5" />
                  Multi-Tool Agent
                </span>
              </div>
              <p className="text-[11px] text-slate-500 truncate">
                Interactive dossier analysis, homonym disambiguation &amp; compliance actions
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            {sessionEntities.length > 0 && (
              <span className="hidden md:inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-slate-100 text-slate-700 text-xs font-medium">
                <Layers className="h-3.5 w-3.5 text-indigo-600" />
                {sessionEntities.length} {sessionEntities.length === 1 ? 'Subject' : 'Subjects'}
              </span>
            )}
            <button
              onClick={() => setDossierOpen((v) => !v)}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium border transition-colors ${
                dossierOpen
                  ? 'bg-indigo-50 border-indigo-200 text-indigo-700'
                  : 'bg-white border-slate-200 text-slate-600 hover:bg-slate-50'
              }`}
              title="Toggle Entity Dossier Inspector"
            >
              {dossierOpen ? (
                <PanelRightClose className="h-3.5 w-3.5" />
              ) : (
                <PanelRightOpen className="h-3.5 w-3.5" />
              )}
              <span className="hidden sm:inline">Dossier</span>
            </button>
          </div>
        </div>

        {/* Conversation Body */}
        <div className="flex-1 overflow-y-auto px-4 sm:px-6 py-5 space-y-5 bg-gradient-to-b from-slate-50/40 to-white">
          {messages.length === 0 && !isStreaming ? (
            <div className="max-w-2xl mx-auto py-6">
              <div className="text-center mb-7">
                <div className="mx-auto h-12 w-12 rounded-2xl bg-gradient-to-br from-indigo-600 to-violet-600 text-white flex items-center justify-center shadow-md mb-3">
                  <Bot className="h-6 w-6" />
                </div>
                <h3 className="text-lg font-bold text-slate-900">
                  Investigate People &amp; Entities with Sonar AI
                </h3>
                <p className="mt-1.5 text-sm text-slate-600 max-w-lg mx-auto">
                  Go beyond keyword search. Ask about any individual or company, explore their political mandates, sanctions basis, aliases, and disambiguate homonyms in a live multi-turn session.
                </p>
              </div>

              {/* Agent Capabilities Strip */}
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 mb-6">
                {[
                  { icon: Search, label: 'Multi-List Search', desc: 'OFAC, EU, UN & Moroccan PEPs' },
                  { icon: Eye, label: 'Deep Dossiers', desc: 'Aliases, DOB, roles & notes' },
                  { icon: Shield, label: 'KYC Verification', desc: 'False-positive matrix' },
                  { icon: FileText, label: 'Direct Actions', desc: 'Watchlist, Blacklist & PDF' },
                ].map((cap, idx) => (
                  <div
                    key={idx}
                    className="p-3 rounded-xl bg-white border border-slate-200/90 shadow-sm text-left"
                  >
                    <cap.icon className="h-4 w-4 text-indigo-600 mb-1.5" />
                    <div className="text-xs font-semibold text-slate-900">{cap.label}</div>
                    <div className="text-[11px] text-slate-500 mt-0.5">{cap.desc}</div>
                  </div>
                ))}
              </div>

              {/* Starter Investigation Prompts */}
              <div className="space-y-2">
                <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 px-1">
                  Try an Investigation Scenario
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                  {STARTER_PROMPTS.map((item, idx) => (
                    <button
                      key={idx}
                      onClick={() => sendMessage(item.prompt)}
                      className="text-left p-3.5 rounded-xl bg-white hover:bg-indigo-50/50 border border-slate-200 hover:border-indigo-300 transition-all shadow-sm group"
                    >
                      <div className="flex items-center justify-between mb-1">
                        <span className="text-xs font-bold text-slate-900 group-hover:text-indigo-700">
                          {item.title}
                        </span>
                        <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-slate-100 text-slate-600 group-hover:bg-indigo-100 group-hover:text-indigo-700">
                          {item.badge}
                        </span>
                      </div>
                      <p className="text-xs text-slate-500 line-clamp-2 leading-relaxed">
                        {item.prompt}
                      </p>
                    </button>
                  ))}
                </div>
              </div>
            </div>
          ) : (
            messages.map((msg, msgIndex) => {
              const isUser = msg.role === 'user';
              const traces = msg.tool_calls_trace || [];
              const msgEntities = msg.entities || [];
              const msgActions = msg.actions_taken || [];
              const followups = msg.suggested_followups || [];
              const isLastAssistant = !isUser && msgIndex === messages.length - 1 && !isStreaming;
              const traceOpen = expandedTraces.has(msg.id);

              if (isUser) {
                return (
                  <div key={msg.id} className="flex justify-end">
                    <div className="max-w-2xl rounded-2xl rounded-br-sm bg-slate-900 text-white px-4 py-3 shadow-sm text-[13.5px] leading-relaxed">
                      {msg.content}
                    </div>
                  </div>
                );
              }

              return (
                <div key={msg.id} className="flex items-start gap-3 max-w-4xl">
                  <div className="h-8 w-8 rounded-lg bg-gradient-to-br from-indigo-600 to-violet-600 text-white flex items-center justify-center flex-shrink-0 mt-0.5 shadow-sm">
                    <Sparkles className="h-4 w-4" />
                  </div>

                  <div className="flex-1 min-w-0 space-y-3">
                    {/* Expandable Agent Tool Execution & Reasoning Trace */}
                    {(traces.length > 0 || msg.reasoning_summary) && (
                      <div className="rounded-lg border border-indigo-100 bg-indigo-50/50 overflow-hidden">
                        <button
                          onClick={() => toggleTrace(msg.id)}
                          className="w-full px-3 py-1.5 flex items-center justify-between text-left text-xs text-indigo-900 hover:bg-indigo-50 transition-colors"
                        >
                          <div className="flex items-center gap-2 min-w-0">
                            <Terminal className="h-3.5 w-3.5 text-indigo-600 flex-shrink-0" />
                            <span className="font-semibold">
                              {traces.length > 0
                                ? `Agent executed ${traces.length} tool step${traces.length > 1 ? 's' : ''}`
                                : 'Agent reasoning trace'}
                            </span>
                            {traces.length > 0 && (
                              <span className="text-indigo-600/80 truncate hidden sm:inline">
                                — {traces.map((t) => t.summary || t.label).join(' • ')}
                              </span>
                            )}
                          </div>
                          {traceOpen ? (
                            <ChevronDown className="h-3.5 w-3.5 text-indigo-600 flex-shrink-0" />
                          ) : (
                            <ChevronRight className="h-3.5 w-3.5 text-indigo-600 flex-shrink-0" />
                          )}
                        </button>

                        {traceOpen && (
                          <div className="px-3 pb-3 pt-1.5 border-t border-indigo-100 space-y-2 text-xs">
                            {traces.map((t, ti) => (
                              <div
                                key={ti}
                                className="p-2 rounded bg-white border border-indigo-100 flex items-start justify-between gap-2"
                              >
                                <div className="min-w-0">
                                  <div className="font-semibold text-slate-800 flex items-center gap-1.5">
                                    <CheckCircle className="h-3.5 w-3.5 text-emerald-600 flex-shrink-0" />
                                    <span>{t.label}</span>
                                  </div>
                                  {t.summary && (
                                    <div className="text-slate-600 mt-0.5 pl-5">{t.summary}</div>
                                  )}
                                  {t.args && Object.keys(t.args).length > 0 && (
                                    <div className="mt-1 pl-5 font-mono text-[11px] text-slate-400 truncate">
                                      {JSON.stringify(t.args)}
                                    </div>
                                  )}
                                </div>
                                {t.duration_ms !== undefined && (
                                  <span className="text-[10px] font-mono text-slate-400 whitespace-nowrap">
                                    {t.duration_ms}ms
                                  </span>
                                )}
                              </div>
                            ))}
                            {msg.reasoning_summary && (
                              <div className="p-2.5 rounded bg-slate-900 text-slate-200 text-[11px] leading-relaxed font-mono whitespace-pre-wrap max-h-44 overflow-y-auto">
                                <div className="text-indigo-300 font-sans font-semibold mb-1 flex items-center gap-1">
                                  <Brain className="h-3 w-3" /> Internal Reasoning
                                </div>
                                {msg.reasoning_summary}
                              </div>
                            )}
                          </div>
                        )}
                      </div>
                    )}

                    {/* Main Conversational Analysis Card */}
                    <div className="bg-white rounded-2xl rounded-tl-sm border border-slate-200 px-4 py-3.5 shadow-sm">
                      <RichMarkdown content={msg.content} />
                    </div>

                    {/* Inline Interactive Person / Entity Cards */}
                    {msgEntities.length > 0 && (
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                        {msgEntities.slice(0, 4).map((ent, ei) => {
                          const sanctioned = isEntitySanctioned(ent);
                          const pep = isEntityPep(ent);
                          const isFocused = focusedEntity?.id === ent.id;
                          const birth = ent.properties?.birthDate?.[0];
                          const nat = (
                            ent.properties?.nationality ||
                            ent.properties?.country ||
                            []
                          )
                            .slice(0, 2)
                            .join(', ')
                            .toUpperCase();
                          const pos = ent.properties?.position?.[0];

                          return (
                            <div
                              key={ent.id || ei}
                              onClick={() => switchFocusedEntity(ent)}
                              className={`p-3 rounded-xl border transition-all cursor-pointer ${
                                isFocused
                                  ? 'bg-indigo-50/60 border-indigo-400 shadow-sm'
                                  : 'bg-white border-slate-200 hover:border-indigo-300 hover:shadow-sm'
                              }`}
                            >
                              <div className="flex items-start justify-between gap-2">
                                <div className="flex items-center gap-2 min-w-0">
                                  <div
                                    className={`h-8 w-8 rounded-lg flex items-center justify-center flex-shrink-0 ${
                                      sanctioned
                                        ? 'bg-red-100 text-red-700'
                                        : pep
                                        ? 'bg-amber-100 text-amber-700'
                                        : 'bg-slate-100 text-slate-600'
                                    }`}
                                  >
                                    {ent.schema === 'Person' ? (
                                      <User className="h-4 w-4" />
                                    ) : (
                                      <Building className="h-4 w-4" />
                                    )}
                                  </div>
                                  <div className="min-w-0">
                                    <div className="text-xs font-bold text-slate-900 truncate">
                                      {ent.caption || ent.name}
                                    </div>
                                    <div className="text-[11px] text-slate-500 flex items-center gap-1.5 flex-wrap">
                                      <span>{ent.schema || 'Entity'}</span>
                                      {birth && <span>• DOB: {birth}</span>}
                                      {nat && <span>• {nat}</span>}
                                    </div>
                                  </div>
                                </div>

                                <div className="flex flex-col items-end gap-1 flex-shrink-0">
                                  {sanctioned && (
                                    <span className="px-1.5 py-0.5 rounded bg-red-100 text-red-800 text-[10px] font-bold">
                                      SANCTIONED
                                    </span>
                                  )}
                                  {pep && (
                                    <span className="px-1.5 py-0.5 rounded bg-amber-100 text-amber-800 text-[10px] font-bold">
                                      PEP
                                    </span>
                                  )}
                                </div>
                              </div>

                              {pos && (
                                <div className="mt-2 text-[11px] text-slate-600 bg-slate-50 px-2 py-1 rounded truncate">
                                  {pos}
                                </div>
                              )}

                              <div className="mt-2.5 pt-2 border-t border-slate-100 flex items-center justify-between text-[11px]">
                                <span className="text-slate-400">
                                  {(ent.datasets || []).length} official list(s)
                                </span>
                                <div className="flex items-center gap-2">
                                  <button
                                    type="button"
                                    onClick={(e) => {
                                      e.stopPropagation();
                                      switchFocusedEntity(ent);
                                    }}
                                    className="font-semibold text-indigo-600 hover:text-indigo-800"
                                  >
                                    Inspect Dossier →
                                  </button>
                                </div>
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    )}

                    {/* Executed Compliance Action Receipts */}
                    {msgActions.length > 0 && (
                      <div className="space-y-2">
                        {msgActions.map((act, ai) => (
                          <div
                            key={ai}
                            className={`p-3 rounded-xl border flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2.5 ${
                              act.type === 'entity_blacklisted'
                                ? 'bg-red-50 border-red-200'
                                : act.type === 'attestation_ready'
                                ? 'bg-slate-900 text-white border-slate-800'
                                : act.type === 'watchlist_added'
                                ? 'bg-emerald-50 border-emerald-200'
                                : 'bg-purple-50 border-purple-200'
                            }`}
                          >
                            <div className="flex items-start gap-2.5">
                              {act.type === 'attestation_ready' ? (
                                <FileText className="h-4 w-4 text-emerald-400 mt-0.5 flex-shrink-0" />
                              ) : act.type === 'entity_blacklisted' ? (
                                <Shield className="h-4 w-4 text-red-600 mt-0.5 flex-shrink-0" />
                              ) : (
                                <CheckCircle className="h-4 w-4 text-emerald-600 mt-0.5 flex-shrink-0" />
                              )}
                              <div className="text-xs">
                                <div className="font-bold">{act.title}</div>
                                <div
                                  className={`mt-0.5 ${
                                    act.type === 'attestation_ready' ? 'text-slate-300' : 'text-slate-600'
                                  }`}
                                >
                                  {act.justification || act.reason || act.note_text || act.entity_name}
                                </div>
                              </div>
                            </div>

                            {act.type === 'attestation_ready' &&
                              act.search_history_id &&
                              onDownloadAttestation && (
                                <button
                                  onClick={() =>
                                    onDownloadAttestation(act.search_history_id!, {
                                      decision: act.decision,
                                      justification: act.justification,
                                      entity_identifier: act.entity_identifier,
                                    })
                                  }
                                  className="px-3 py-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold text-xs whitespace-nowrap transition-colors shadow-sm"
                                >
                                  Download LBC/FT PDF
                                </button>
                              )}
                          </div>
                        ))}
                      </div>
                    )}

                    {/* Contextual Suggested Follow-ups */}
                    {isLastAssistant && followups.length > 0 && (
                      <div className="pt-1 flex flex-wrap gap-1.5">
                        {followups.map((q, qi) => (
                          <button
                            key={qi}
                            onClick={() => sendMessage(q)}
                            className="text-left text-xs px-3 py-1.5 rounded-full bg-white hover:bg-indigo-50 text-slate-700 hover:text-indigo-700 border border-slate-200 hover:border-indigo-300 transition-colors shadow-sm"
                          >
                            {q}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              );
            })
          )}

          {/* Live Agent Tool-Calling Progress Indicator */}
          {isStreaming && (
            <div className="flex items-start gap-3 max-w-3xl">
              <div className="h-8 w-8 rounded-lg bg-gradient-to-br from-indigo-600 to-violet-600 text-white flex items-center justify-center flex-shrink-0 animate-pulse shadow-sm">
                <Sparkles className="h-4 w-4" />
              </div>
              <div className="flex-1 rounded-2xl rounded-tl-sm border border-indigo-200 bg-indigo-50/60 p-3.5 space-y-2">
                <div className="flex items-center gap-2 text-xs font-semibold text-indigo-950">
                  <div className="h-2 w-2 rounded-full bg-indigo-600 animate-ping" />
                  <span>{liveStatusText || 'Investigating...'}</span>
                </div>
                {liveSteps.length > 0 && (
                  <div className="space-y-1.5 pt-1">
                    {liveSteps.map((st, idx) => (
                      <div
                        key={idx}
                        className="flex items-center justify-between text-xs bg-white/90 px-2.5 py-1.5 rounded-lg border border-indigo-100"
                      >
                        <div className="flex items-center gap-2 min-w-0">
                          {st.status === 'done' ? (
                            <CheckCircle className="h-3.5 w-3.5 text-emerald-600 flex-shrink-0" />
                          ) : (
                            <Clock className="h-3.5 w-3.5 text-indigo-600 animate-spin flex-shrink-0" />
                          )}
                          <span className="font-medium text-slate-800 truncate">
                            {st.summary || st.label}
                          </span>
                        </div>
                        {st.duration_ms !== undefined && (
                          <span className="text-[10px] font-mono text-slate-400 ml-2">
                            {st.duration_ms}ms
                          </span>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}

          <div ref={messagesEndRef} />
        </div>

        {/* Bottom Chat Composer */}
        <div className="p-3.5 bg-white border-t border-slate-200">
          <div className="max-w-4xl mx-auto">
            {focusedEntity && (
              <div className="mb-2 flex items-center justify-between px-2.5 py-1 rounded-lg bg-slate-50 border border-slate-200 text-xs text-slate-600">
                <div className="flex items-center gap-1.5 truncate">
                  <span className="text-slate-400">Active Subject:</span>
                  <strong className="text-slate-900 truncate">
                    {focusedEntity.caption || focusedEntity.name}
                  </strong>
                  <span className="text-[10px] font-mono text-slate-400">
                    ({focusedEntity.id})
                  </span>
                </div>
                <span className="text-[11px] text-indigo-600 font-medium hidden sm:inline">
                  Ask follow-ups about their background, KYC details, or actions
                </span>
              </div>
            )}

            <div className="flex items-end gap-2 bg-slate-50 border border-slate-300 focus-within:border-indigo-500 focus-within:ring-2 focus-within:ring-indigo-500/20 rounded-xl p-2 transition-all">
              <textarea
                ref={inputRef}
                rows={2}
                value={inputValue}
                onChange={(e) => setInputValue(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault();
                    sendMessage(inputValue);
                  }
                }}
                disabled={isStreaming}
                placeholder="Ask about a person or company, compare client birth year/city, explore associates, or request an LBC/FT attestation..."
                className="flex-1 bg-transparent border-0 focus:ring-0 focus:outline-none text-sm text-slate-900 placeholder-slate-400 resize-none px-2 py-1"
              />
              <button
                onClick={() => sendMessage(inputValue)}
                disabled={isStreaming || !inputValue.trim()}
                className="px-4 py-2.5 rounded-lg bg-indigo-600 hover:bg-indigo-700 disabled:opacity-40 text-white text-xs font-semibold flex items-center gap-1.5 transition-colors shadow-sm flex-shrink-0"
              >
                <Send className="h-3.5 w-3.5" />
                <span>Send</span>
              </button>
            </div>
          </div>
        </div>
      </div>

      {/* RIGHT PANE: Live Person / Entity Dossier Inspector */}
      {dossierOpen && (
        <aside className="w-80 xl:w-96 bg-slate-50/70 border-l border-slate-200 flex flex-col flex-shrink-0 overflow-hidden">
          <div className="px-4 py-3 border-b border-slate-200 bg-white flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Shield className="h-4 w-4 text-indigo-600" />
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-800">
                Subject Dossier Inspector
              </h3>
            </div>
          </div>

          {/* Session Subject Switcher */}
          {sessionEntities.length > 1 && (
            <div className="px-3 py-2 bg-slate-100/80 border-b border-slate-200 flex gap-1.5 overflow-x-auto">
              {sessionEntities.map((ent) => {
                const selected = focusedEntity?.id === ent.id;
                return (
                  <button
                    key={ent.id}
                    onClick={() => switchFocusedEntity(ent)}
                    className={`px-2.5 py-1 rounded-md text-[11px] font-medium whitespace-nowrap transition-colors ${
                      selected
                        ? 'bg-indigo-600 text-white shadow-sm'
                        : 'bg-white text-slate-700 hover:bg-slate-50 border border-slate-200'
                    }`}
                  >
                    {ent.caption || ent.name}
                  </button>
                );
              })}
            </div>
          )}

          <div className="flex-1 overflow-y-auto p-4">
            {!focusedEntity ? (
              <div className="h-full flex flex-col items-center justify-center text-center px-4 py-12 text-slate-400">
                <User className="h-10 w-10 mb-2.5 stroke-[1.5] text-slate-300" />
                <div className="text-xs font-semibold text-slate-600">No Active Subject Selected</div>
                <p className="text-[11px] text-slate-400 mt-1 leading-relaxed">
                  Mention any person or company in chat — their live intelligence dossier, aliases, positions, and 1-click actions will appear here automatically.
                </p>
              </div>
            ) : (
              <div className="space-y-4">
                {/* Identity Header Card */}
                <div className="bg-white rounded-xl p-3.5 border border-slate-200 shadow-sm">
                  <div className="flex items-start gap-2.5">
                    <div
                      className={`h-10 w-10 rounded-xl flex items-center justify-center flex-shrink-0 ${
                        isEntitySanctioned(focusedEntity)
                          ? 'bg-red-100 text-red-700'
                          : isEntityPep(focusedEntity)
                          ? 'bg-amber-100 text-amber-700'
                          : 'bg-indigo-100 text-indigo-700'
                      }`}
                    >
                      {focusedEntity.schema === 'Person' ? (
                        <User className="h-5 w-5" />
                      ) : (
                        <Building className="h-5 w-5" />
                      )}
                    </div>
                    <div className="min-w-0 flex-1">
                      <h4 className="text-sm font-bold text-slate-900 leading-snug">
                        {focusedEntity.caption || focusedEntity.name}
                      </h4>
                      <div className="text-[11px] font-mono text-slate-400 truncate mt-0.5">
                        ID: {focusedEntity.id}
                      </div>
                    </div>
                  </div>

                  <div className="mt-3 flex flex-wrap gap-1.5">
                    <span className="px-2 py-0.5 rounded bg-slate-100 text-slate-700 text-[10px] font-semibold">
                      {focusedEntity.schema || 'Person'}
                    </span>
                    {isEntitySanctioned(focusedEntity) && (
                      <span className="px-2 py-0.5 rounded bg-red-100 text-red-800 text-[10px] font-bold">
                        SANCTIONED
                      </span>
                    )}
                    {isEntityPep(focusedEntity) && (
                      <span className="px-2 py-0.5 rounded bg-amber-100 text-amber-800 text-[10px] font-bold">
                        PEP
                      </span>
                    )}
                    {focusedEntity.risk_level && (
                      <span className="px-2 py-0.5 rounded bg-indigo-50 text-indigo-800 text-[10px] font-semibold">
                        Risk: {focusedEntity.risk_level}
                      </span>
                    )}
                  </div>
                </div>

                {/* 1-Click Agent Investigation Actions */}
                <div className="bg-white rounded-xl p-3 border border-slate-200 shadow-sm space-y-2">
                  <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                    1-Click Agent Actions
                  </div>
                  <div className="grid grid-cols-2 gap-1.5">
                    <button
                      disabled={isStreaming}
                      onClick={() =>
                        sendMessage(
                          `Explore the full network, associates, family relations, and institutional links for ${focusedEntity.caption} (\`${focusedEntity.id}\`).`
                        )
                      }
                      className="px-2.5 py-2 rounded-lg bg-slate-50 hover:bg-indigo-50 text-slate-700 hover:text-indigo-700 border border-slate-200 text-[11px] font-medium flex items-center gap-1.5 transition-colors disabled:opacity-40"
                    >
                      <Network className="h-3.5 w-3.5 text-indigo-600 flex-shrink-0" />
                      <span className="truncate">Explore Network</span>
                    </button>

                    <button
                      disabled={isStreaming}
                      onClick={() => {
                        setInputValue(
                          `Compare my client against ${focusedEntity.caption} (${focusedEntity.id}): my client was born in `
                        );
                        inputRef.current?.focus();
                      }}
                      className="px-2.5 py-2 rounded-lg bg-slate-50 hover:bg-indigo-50 text-slate-700 hover:text-indigo-700 border border-slate-200 text-[11px] font-medium flex items-center gap-1.5 transition-colors disabled:opacity-40"
                    >
                      <CheckCircle className="h-3.5 w-3.5 text-emerald-600 flex-shrink-0" />
                      <span className="truncate">KYC Disambiguate</span>
                    </button>

                    <button
                      disabled={isStreaming}
                      onClick={() =>
                        sendMessage(
                          `Add ${focusedEntity.caption} (\`${focusedEntity.id}\`) to our Continuous Screening Watchlist and log a compliance monitoring note.`
                        )
                      }
                      className="px-2.5 py-2 rounded-lg bg-slate-50 hover:bg-emerald-50 text-slate-700 hover:text-emerald-800 border border-slate-200 text-[11px] font-medium flex items-center gap-1.5 transition-colors disabled:opacity-40"
                    >
                      <Activity className="h-3.5 w-3.5 text-emerald-600 flex-shrink-0" />
                      <span className="truncate">Add Watchlist</span>
                    </button>

                    <button
                      disabled={isStreaming}
                      onClick={() =>
                        sendMessage(
                          `Prepare an official LBC/FT PDF Attestation for ${focusedEntity.caption} (\`${focusedEntity.id}\`) summarizing our screening findings.`
                        )
                      }
                      className="px-2.5 py-2 rounded-lg bg-slate-50 hover:bg-slate-900 text-slate-700 hover:text-white border border-slate-200 text-[11px] font-medium flex items-center gap-1.5 transition-colors disabled:opacity-40"
                    >
                      <FileText className="h-3.5 w-3.5 flex-shrink-0" />
                      <span className="truncate">LBC/FT PDF</span>
                    </button>
                  </div>
                </div>

                {/* Key Biographical / Corporate Attributes */}
                <div className="bg-white rounded-xl p-3.5 border border-slate-200 shadow-sm space-y-2.5 text-xs">
                  <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                    Key Attributes
                  </div>

                  {focusedEntity.properties?.birthDate?.length > 0 && (
                    <div className="flex justify-between gap-2">
                      <span className="text-slate-500">Birth Date</span>
                      <span className="font-medium text-slate-900 text-right">
                        {focusedEntity.properties.birthDate.join(', ')}
                      </span>
                    </div>
                  )}

                  {focusedEntity.properties?.birthPlace?.length > 0 && (
                    <div className="flex justify-between gap-2">
                      <span className="text-slate-500">Birth Place</span>
                      <span className="font-medium text-slate-900 text-right">
                        {focusedEntity.properties.birthPlace.join(', ')}
                      </span>
                    </div>
                  )}

                  {(focusedEntity.properties?.nationality || focusedEntity.properties?.country) && (
                    <div className="flex justify-between gap-2">
                      <span className="text-slate-500">Nationality / Country</span>
                      <span className="font-medium text-slate-900 uppercase text-right">
                        {(
                          focusedEntity.properties.nationality ||
                          focusedEntity.properties.country ||
                          []
                        ).join(', ')}
                      </span>
                    </div>
                  )}

                  {(focusedEntity.properties?.passportNumber ||
                    focusedEntity.properties?.idNumber) && (
                    <div>
                      <div className="text-slate-500 mb-1">Official IDs / Passports</div>
                      <div className="flex flex-wrap gap-1">
                        {[
                          ...(focusedEntity.properties.passportNumber || []),
                          ...(focusedEntity.properties.idNumber || []),
                        ]
                          .slice(0, 5)
                          .map((idVal: string, idx: number) => (
                            <span
                              key={idx}
                              className="px-2 py-0.5 rounded bg-purple-50 text-purple-800 font-mono text-[11px] border border-purple-100"
                            >
                              {idVal}
                            </span>
                          ))}
                      </div>
                    </div>
                  )}

                  {focusedEntity.properties?.wikidataId?.[0] && (
                    <div className="pt-1">
                      <a
                        href={`https://www.wikidata.org/wiki/${focusedEntity.properties.wikidataId[0]}`}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 text-indigo-600 hover:text-indigo-800 text-[11px] font-medium"
                      >
                        <Globe className="h-3 w-3" />
                        Wikidata ({focusedEntity.properties.wikidataId[0]})
                        <ExternalLink className="h-2.5 w-2.5" />
                      </a>
                    </div>
                  )}
                </div>

                {/* Positions & Political Mandates */}
                {focusedEntity.properties?.position?.length > 0 && (
                  <div className="bg-white rounded-xl p-3.5 border border-slate-200 shadow-sm space-y-2">
                    <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                      Positions &amp; Mandates ({focusedEntity.properties.position.length})
                    </div>
                    <div className="space-y-1.5 max-h-44 overflow-y-auto">
                      {focusedEntity.properties.position.slice(0, 8).map((pos: string, i: number) => (
                        <div
                          key={i}
                          className="text-xs text-slate-700 bg-slate-50 px-2.5 py-1.5 rounded-lg border-l-2 border-indigo-400"
                        >
                          {pos}
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* Known Aliases & Transliterations */}
                {(focusedEntity.properties?.alias?.length > 0 ||
                  focusedEntity.properties?.weakAlias?.length > 0) && (
                  <div className="bg-white rounded-xl p-3.5 border border-slate-200 shadow-sm space-y-2">
                    <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                      Known Aliases &amp; Spellings
                    </div>
                    <div className="flex flex-wrap gap-1 max-h-36 overflow-y-auto">
                      {[
                        ...(focusedEntity.properties?.alias || []),
                        ...(focusedEntity.properties?.weakAlias || []),
                      ]
                        .slice(0, 14)
                        .map((al: string, i: number) => (
                          <span
                            key={i}
                            className="px-2 py-0.5 rounded bg-slate-100 text-slate-700 text-[11px]"
                          >
                            {al}
                          </span>
                        ))}
                    </div>
                  </div>
                )}

                {/* Official Notes */}
                {focusedEntity.properties?.notes?.length > 0 && (
                  <div className="bg-white rounded-xl p-3.5 border border-slate-200 shadow-sm space-y-1.5">
                    <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                      Official Source Notes
                    </div>
                    {focusedEntity.properties.notes.slice(0, 3).map((note: string, i: number) => (
                      <p key={i} className="text-xs text-slate-600 leading-relaxed">
                        {note}
                      </p>
                    ))}
                  </div>
                )}

                {/* Source Datasets */}
                {focusedEntity.datasets?.length > 0 && (
                  <div className="bg-white rounded-xl p-3.5 border border-slate-200 shadow-sm space-y-2">
                    <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                      Source Lists ({focusedEntity.datasets.length})
                    </div>
                    <div className="flex flex-wrap gap-1">
                      {focusedEntity.datasets.map((ds: string, i: number) => (
                        <span
                          key={i}
                          className="px-2 py-0.5 rounded bg-emerald-50 text-emerald-800 border border-emerald-100 text-[10px] font-medium"
                        >
                          {ds.replace(/_/g, ' ').toUpperCase()}
                        </span>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
        </aside>
      )}
    </div>
  );
};

export default AIInvestigatorChat;
