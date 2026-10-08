import { useState, useEffect, useRef } from 'react';
import { useParams } from 'react-router-dom';
import { queryApi } from '@/lib/api';
import { SearchMode } from '@/types';
import { useAuth } from '@/lib/auth-provider';
import {
  Send,
  Mic,
  Copy,
  Sparkles,
  RotateCcw,
  ChevronDown,
  MessageSquare,
  Bot,
  Zap,
  Brain,
  FileText,
} from 'lucide-react';
import { marked } from 'marked';

const modeOptions = [
  { value: 'quick', label: 'Quick', icon: Zap, desc: 'Fast vector-only search' },
  { value: 'hybrid', label: 'Hybrid', icon: Sparkles, desc: 'Vector + keyword search, fused with RRF' },
];

export function QueryPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const { user } = useAuth();
  const [query, setQuery] = useState('');
  const [mode, setMode] = useState<SearchMode>('hybrid');
  const [answer, setAnswer] = useState('');
  const [citations, setCitations] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);
  const [streaming, setStreaming] = useState(false);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [messages, setMessages] = useState<Array<{ role: string; content: string; citations?: any[] }>>([]);
  const [showModeSelector, setShowModeSelector] = useState(false);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, answer]);

  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!query.trim() || loading) return;

    const userQuery = query;
    setQuery('');
    setLoading(true);
    setAnswer('');

    // Add user message
    setMessages(prev => [...prev, { role: 'user', content: userQuery }]);

    try {
      const result = await queryApi.query({
        query: userQuery,
        project_id: projectId!,
        mode: mode as any,
        conversation_id: conversationId || undefined,
        top_k: 10,
      });

      setAnswer(result.answer);
      setCitations(result.citations);
      setConversationId(result.conversation_id);

      // Add assistant message
      setMessages(prev => [...prev, {
        role: 'assistant',
        content: result.answer,
        citations: result.citations,
      }]);
    } catch (error: any) {
      console.error('Query failed:', error);
    } finally {
      setLoading(false);
    }
  };

  const handleStreamQuery = async () => {
    if (!query.trim() || streaming) return;

    const userQuery = query;
    setQuery('');
    setStreaming(true);
    setAnswer('');

    // Add user message
    setMessages(prev => [...prev, { role: 'user', content: userQuery }]);

    // Add empty assistant message for streaming
    const assistantIndex = messages.length;
    setMessages(prev => [...prev, { role: 'assistant', content: '' }]);

    try {
      const response = await queryApi.streamQuery({
        query: userQuery,
        project_id: projectId!,
        mode: mode as any,
        conversation_id: conversationId || undefined,
        top_k: 10,
      });

      const reader = response.body?.getReader();
      const decoder = new TextDecoder();
      let fullAnswer = '';

      if (reader) {
        while (true) {
          const { done, value } = await reader.read();
          if (done) break;

          const chunk = decoder.decode(value);
          const lines = chunk.split('\n');

          for (const line of lines) {
            if (line.startsWith('data: ')) {
              try {
                const data = JSON.parse(line.slice(6));
                if (data.type === 'token' && data.data) {
                  fullAnswer += data.data;
                  setMessages(prev => {
                    const newMessages = [...prev];
                    newMessages[assistantIndex] = {
                      ...newMessages[assistantIndex],
                      content: fullAnswer,
                    };
                    return newMessages;
                  });
                } else if (data.type === 'complete') {
                  setCitations(data.citations || []);
                  setConversationId(data.conversation_id);
                }
              } catch (e) {
                // Ignore parse errors
              }
            }
          }
        }
      }
    } catch (error) {
      console.error('Streaming query failed:', error);
    } finally {
      setStreaming(false);
    }
  };

  const handleCopy = async (text: string) => {
    await navigator.clipboard.writeText(text);
    // Could show toast here
  };

  const clearConversation = () => {
    setMessages([]);
    setAnswer('');
    setCitations([]);
    setConversationId(null);
  };

  return (
    <div className="h-[calc(100vh-8rem)] flex flex-col">
      {/* Header */}
      <div className="flex items-center justify-between mb-6 p-4 bg-white dark:bg-gray-800 rounded-xl border border-gray-200 dark:border-gray-700">
        <div className="flex items-center gap-4">
          <div className="w-10 h-10 rounded-lg bg-primary/10 flex items-center justify-center">
            <Brain className="w-5 h-5 text-primary" />
          </div>
          <div>
            <h1 className="text-xl font-bold text-gray-900 dark:text-white">RAG Query</h1>
            <p className="text-sm text-gray-500 dark:text-gray-400">Ask questions about your documents</p>
          </div>
        </div>
        <div className="flex items-center gap-4">
          <div className="relative">
            <button
              onClick={() => setShowModeSelector(!showModeSelector)}
              className="btn-secondary btn-sm flex items-center gap-2"
            >
              <Sparkles className="w-4 h-4" />
              <span>{mode.charAt(0).toUpperCase() + mode.slice(1)}</span>
              <ChevronDown className="w-4 h-4" />
            </button>
            {showModeSelector && (
              <div className="absolute bottom-full left-0 mb-2 w-64 bg-white dark:bg-gray-800 rounded-lg shadow-lg border border-gray-200 dark:border-gray-700 py-2 shadow-lg z-10">
                {modeOptions.map((m) => (
                  <button
                    key={m.value}
                    onClick={() => { setMode(m.value as any); setShowModeSelector(false); }}
                    className={`w-full flex items-center gap-3 px-4 py-3 text-left hover:bg-gray-100 dark:hover:bg-gray-700 ${mode === m.value ? 'bg-primary/10 dark:bg-primary/20' : ''}`}
                  >
                    <m.icon className="w-5 h-5 text-gray-500" />
                    <div className="flex-1 text-left">
                      <p className="font-medium text-gray-900 dark:text-white">{m.label}</p>
                      <p className="text-xs text-gray-500">{m.desc}</p>
                    </div>
                  </button>
                ))}
              </div>
            )}
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={clearConversation}
              className="btn-ghost btn-sm"
              title="New Conversation"
            >
              <MessageSquare className="w-4 h-4" />
            </button>
            <div className="flex items-center gap-2 px-3 py-1.5 bg-gray-100 dark:bg-gray-800 rounded-lg text-sm text-gray-600 dark:text-gray-400">
              <span>Mode:</span>
              <span className="font-medium capitalize">{mode}</span>
            </div>
          </div>
        </div>
      </div>

      {/* Chat Messages */}
      <div className="flex-1 overflow-y-auto space-y-6 p-4" ref={messagesEndRef}>
        {messages.length === 0 && (
          <div className="flex flex-col items-center justify-center h-full text-center text-gray-500 dark:text-gray-400">
            <Bot className="w-16 h-16 text-gray-300 dark:text-gray-600 mb-4" />
            <h3 className="text-lg font-medium text-gray-900 dark:text-white mb-2">
              Start a conversation
            </h3>
            <p className="text-gray-500 dark:text-gray-400 max-w-md">
              Ask questions about your documents. The RAG system will search your knowledge base and provide accurate answers with citations.
            </p>
            <div className="mt-6 flex flex-wrap gap-2 justify-center">
              {['What is this project about?', 'Summarize the key findings', 'Explain the technical details', 'What are the main conclusions?'].map((q, i) => (
                <button
                  key={i}
                  onClick={() => setQuery(q)}
                  className="btn-secondary btn-sm"
                >
                  {q}
                </button>
              ))}
            </div>
          </div>
        )}

        {messages.map((message, index) => (
          <div key={index} className={`flex gap-3 ${message.role === 'user' ? 'flex-row-reverse' : ''}`}>
            <div className={`w-8 h-8 rounded-full flex items-center justify-center flex-shrink-0 ${message.role === 'user' ? 'bg-primary text-white' : 'bg-gray-100 dark:bg-gray-800'}`}>
              {message.role === 'user' ? (
                <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M16 7a4 4 0 11-8 0 4 4 0 018 0zM12 14a7 7 0 01-7 7h10a7 7 0 01-7-7z" />
                </svg>
              ) : (
                <Bot className="w-5 h-5" />
              )}
            </div>
            <div className={`max-w-3xl ${message.role === 'user' ? 'text-right' : ''}`}>
              <div className={`bg-gray-100 dark:bg-gray-800 rounded-2xl p-4 ${message.role === 'user' ? 'bg-primary text-white' : ''}`}>
                <div className="prose dark:prose-invert max-w-none">
                  {marked.parse(message.content || '')}
                </div>
              </div>
              {message.citations && message.citations.length > 0 && (
                <div className="mt-2 space-y-1">
                  {message.citations.map((citation: any, i: number) => (
                    <div
                      key={i}
                      className="text-xs bg-gray-100 dark:bg-gray-800 rounded-lg p-2 flex items-center gap-2"
                    >
                      <span className="text-xs font-medium text-gray-500">[{citation.index}]</span>
                      <span className="flex-1 truncate">{citation.preview}</span>
                      <button
                        onClick={() => navigator.clipboard.writeText(message.content)}
                        className="text-xs text-primary hover:underline"
                      >
                        Copy
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
            <div className="flex items-center justify-center gap-2 mt-2">
              <div className="flex items-center gap-1">
                <button className="p-1 text-gray-400 hover:text-gray-600 dark:hover:text-gray-300" title="Copy">
                  <Copy className="w-4 h-4" />
                </button>
                <button className="p-1 text-gray-400 hover:text-gray-600 dark:hover:text-gray-300" title="Regenerate">
                  <RotateCcw className="w-4 h-4" />
                </button>
              </div>
            </div>
          </div>
        ))}

        {(loading || streaming) && (
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-full bg-gray-100 dark:bg-gray-800 flex items-center justify-center">
              <Bot className="w-5 h-5 text-primary animate-spin" />
            </div>
            <div className="bg-gray-100 dark:bg-gray-800 rounded-2xl p-4 animate-pulse">
              <div className="h-4 bg-gray-200 dark:bg-gray-700 rounded w-3/4 mb-2"></div>
              <div className="h-4 bg-gray-200 dark:bg-gray-700 rounded w-1/2"></div>
            </div>
          </div>
        )}
        <div ref={messagesEndRef} />
      </div>

      {/* Input Area */}
      <div className="border-t border-gray-200 dark:border-gray-700 p-4 bg-white dark:bg-gray-900">
        <form onSubmit={handleSubmit} className="flex flex-col gap-3">
          <div className="flex items-end gap-2">
            <div className="flex-1 relative">
              <textarea
                ref={textareaRef}
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault();
                    handleSubmit(e);
                  }
                }}
                placeholder="Ask a question about your documents... (Shift+Enter for new line)"
                className="w-full min-h-[50px] max-h-48 px-4 py-3 pr-12 border border-gray-300 dark:border-gray-600 rounded-xl bg-white dark:bg-gray-800 text-gray-900 dark:text-white placeholder-gray-500 focus:outline-none focus:ring-2 focus:ring-primary resize-none"
                disabled={loading || streaming}
                rows={1}
              />
              <div className="absolute bottom-2 right-2 flex items-center gap-1">
                <button
                  type="button"
                  className="p-1.5 text-gray-400 hover:text-gray-600 dark:hover:text-gray-300 rounded-lg hover:bg-gray-100 dark:hover:bg-gray-800"
                  title="Attach file"
                >
                  <FileText className="w-5 h-5" />
                </button>
                <button
                  type="button"
                  className="p-1.5 text-gray-400 hover:text-gray-600 dark:hover:text-gray-300 rounded-lg hover:bg-gray-100 dark:hover:bg-gray-800"
                  title="Voice input"
                >
                  <Mic className="w-5 h-5" />
                </button>
              </div>
            </div>
            <button
              type="submit"
              disabled={!query.trim() || loading || streaming}
              className="btn-primary h-12 w-12 rounded-xl flex items-center justify-center disabled:opacity-50"
            >
              <Send className="w-5 h-5" />
            </button>
          </div>

          <div className="flex items-center justify-between text-xs text-gray-500 dark:text-gray-400">
            <span>Mode: <span className="font-medium capitalize">{mode}</span></span>
            <span>Powered by RAG Platform</span>
          </div>
        </form>
      </div>
    </div>
  );
}