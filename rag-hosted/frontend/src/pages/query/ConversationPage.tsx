import { useState, useEffect, useRef } from 'react';
import { useParams, Link, useNavigate } from 'react-router-dom';
import { conversationsApi, queryApi } from '@/lib/api';
import { Conversation, Message } from '@/types';
import { useAuth } from '@/lib/auth-provider';
import {
  ArrowLeft,
  Plus,
  MessageSquare,
  MoreVertical,
  Loader2,
  Send,
  Copy,
  Edit,
  FileText,
  RotateCcw,
} from 'lucide-react';
import { formatDistanceToNow, format } from 'date-fns';
import { marked } from 'marked';

export function ConversationPage() {
  const { conversationId } = useParams<{ conversationId: string }>();
  const navigate = useNavigate();
  const { user } = useAuth();
  const [conversation, setConversation] = useState<any>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [loading, setLoading] = useState(true);
  const [sending, setSending] = useState(false);
  const [query, setQuery] = useState('');
  const [showDeleteConfirm, setShowDeleteConfirm] = useState(false);
  const messagesEndRef = useRef<HTMLDivElement>(null);

  const fetchConversation = async () => {
    try {
      const data = await conversationsApi.get(conversationId!);
      setConversation(data);
    } catch (error) {
      console.error('Failed to fetch conversation:', error);
      navigate('/query');
    }
  };

  const fetchMessages = async () => {
    try {
      const data = await conversationsApi.getMessages(conversationId!);
      setMessages(data);
    } catch (error) {
      console.error('Failed to fetch messages:', error);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchConversation();
    fetchMessages();
  }, [conversationId]);

  const handleSend = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!query.trim() || sending || !conversation) return;

    const userQuery = query;
    setQuery('');
    setSending(true);

    const userMessage: Message = {
      id: crypto.randomUUID(),
      conversation_id: conversationId!,
      role: 'user',
      content: userQuery,
      citations: [],
      tokens_used: 0,
      latency_ms: 0,
      model_used: null,
      created_at: new Date().toISOString(),
    };
    setMessages(prev => [...prev, userMessage]);

    try {
      const result = await queryApi.query({
        query: userQuery,
        project_id: conversation.project_id,
        conversation_id: conversationId,
        mode: conversation.mode,
      });

      const assistantMessage: Message = {
        id: result.message_id,
        conversation_id: conversationId!,
        role: 'assistant',
        content: result.answer,
        citations: result.citations,
        tokens_used: result.tokens_used,
        latency_ms: result.latency_ms,
        model_used: null,
        created_at: new Date().toISOString(),
      };
      setMessages(prev => [...prev, assistantMessage]);
    } catch (error: any) {
      alert(error.response?.data?.error?.message || 'Failed to send message');
    } finally {
      setSending(false);
    }
  };

  const handleDeleteConversation = async () => {
    try {
      await conversationsApi.delete(conversationId!);
      navigate('/query');
    } catch (error) {
      alert('Failed to delete conversation');
    }
  };

  const copyToClipboard = async (text: string) => {
    await navigator.clipboard.writeText(text);
  };

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center">
        <Loader2 className="w-12 h-12 animate-spin text-primary" />
      </div>
    );
  }

  if (!conversation) {
    return <div>Conversation not found</div>;
  }

  return (
    <div className="h-[calc(100vh-8rem)] flex flex-col">
      {/* Header */}
      <div className="flex items-center justify-between mb-6 p-4 bg-white dark:bg-gray-800 rounded-xl border border-gray-200 dark:border-gray-700">
        <div className="flex items-center gap-4">
          <Link to="/query" className="p-2 text-gray-500 hover:text-gray-700 dark:hover:text-gray-300">
            <ArrowLeft className="w-5 h-5" />
          </Link>
          <div className="flex-1 min-w-0">
            <h1 className="text-xl font-bold text-gray-900 dark:text-white truncate">
              {conversation.title}
            </h1>
            <p className="text-sm text-gray-500 dark:text-gray-400">
              {conversation.mode} mode • {conversation.message_count || 0} messages
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button className="btn-ghost btn-sm" title="New Chat">
              <Plus className="w-4 h-4" />
            </button>
            <div className="flex items-center gap-1">
              <button className="p-2 text-gray-400 hover:text-gray-600 dark:hover:text-gray-300 rounded-lg hover:bg-gray-100 dark:hover:bg-gray-800" title="Edit">
                <Edit className="w-4 h-4" />
              </button>
              <div className="relative">
                <button className="p-2 text-gray-400 hover:text-gray-600 dark:hover:text-gray-300 rounded-lg hover:bg-gray-100 dark:hover:bg-gray-800">
                  <MoreVertical className="w-4 h-4" />
                </button>
                <div className="absolute right-0 top-full mt-1 w-40 bg-white dark:bg-gray-800 rounded-lg shadow-lg border border-gray-200 dark:border-gray-700 py-1 z-10">
                  <Link to={`/conversations/${conversationId}`} className="block px-4 py-2 text-sm text-gray-700 dark:text-gray-300 hover:bg-gray-100 dark:hover:bg-gray-700">
                    Rename
                  </Link>
                  <button
                    onClick={() => setShowDeleteConfirm(true)}
                    className="w-full text-left px-4 py-2 text-sm text-red-600 dark:text-red-400 hover:bg-gray-100 dark:hover:bg-gray-700"
                  >
                    Delete Conversation
                  </button>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Messages */}
      <div className="flex-1 overflow-y-auto space-y-6 p-4" ref={messagesEndRef}>
        {messages.length === 0 ? (
          <div className="flex flex-col items-center justify-center h-full text-center text-gray-500 dark:text-gray-400">
            <MessageSquare className="w-16 h-16 text-gray-300 dark:text-gray-600 mb-4" />
            <h3 className="text-lg font-medium text-gray-900 dark:text-white mb-2">
              No messages yet
            </h3>
            <p className="text-gray-500 dark:text-gray-400 max-w-md">
              Start the conversation by sending a message below.
            </p>
          </div>
        ) : (
          <div className="space-y-6">
            {messages.map((message, index) => (
              <div key={`${message.id}-${index}`} className={`flex gap-3 ${message.role === 'user' ? 'flex-row-reverse' : ''}`}>
                <div className={`w-8 h-8 rounded-full flex items-center justify-center flex-shrink-0 ${message.role === 'user' ? 'bg-primary text-white' : 'bg-gray-100 dark:bg-gray-800'}`}>
                  {message.role === 'user' ? (
                    <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M16 7a4 4 0 11-8 0 4 4 0 018 0zM12 14a7 7 0 01-7 7h10a7 7 0 01-7-7z" />
                    </svg>
                  ) : (
                    <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9.75 17L9 20l-1 1h8l-1-1-.75-1.33M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
                    </svg>
                  )}
                </div>
                <div className={`max-w-3xl ${message.role === 'user' ? 'text-right' : ''}`}>
                  <div className={`bg-gray-100 dark:bg-gray-800 rounded-2xl p-4 ${message.role === 'user' ? 'bg-primary text-white' : ''}`}>
                    <div className="prose dark:prose-invert max-w-none">
                      {marked.parse(message.content || '')}
                    </div>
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
              </div>
            ))}
          </div>
        )}
        <div ref={messagesEndRef} />
      </div>

      {/* Input */}
      <div className="border-t border-gray-200 dark:border-gray-700 p-4 bg-white dark:bg-gray-900">
        <form onSubmit={handleSend} className="flex flex-col gap-3">
          <div className="flex items-end gap-2">
            <div className="flex-1 relative">
              <textarea
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault();
                    handleSend(e);
                  }
                }}
                placeholder="Type a message... (Shift+Enter for new line)"
                className="w-full min-h-[50px] max-h-48 px-4 py-3 pr-12 border border-gray-300 dark:border-gray-600 rounded-xl bg-white dark:bg-gray-800 text-gray-900 dark:text-white placeholder-gray-500 focus:outline-none focus:ring-2 focus:ring-primary resize-none"
                disabled={sending}
                rows={1}
              />
              <div className="absolute bottom-2 right-2 flex items-center gap-1">
                <button type="button" className="p-1.5 text-gray-400 hover:text-gray-600 dark:hover:text-gray-300 rounded-lg hover:bg-gray-100 dark:hover:bg-gray-800" title="Attach file">
                  <FileText className="w-5 h-5" />
                </button>
              </div>
            </div>
            <button type="submit" disabled={!query.trim() || sending} className="btn-primary h-12 w-12 rounded-xl flex items-center justify-center disabled:opacity-50">
              <Send className="w-5 h-5" />
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}