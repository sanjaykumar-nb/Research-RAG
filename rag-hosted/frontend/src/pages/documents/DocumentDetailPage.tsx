import { useState, useEffect } from 'react';
import { useParams, Link } from 'react-router-dom';
import { documentsApi } from '@/lib/api';
import { Document, Chunk } from '@/types';
import {
  ArrowLeft,
  FileText,
  Download,
  Trash2,
  Eye,
  Copy,
  Check,
  Loader2,
  ChevronRight,
  Search,
  Filter,
} from 'lucide-react';
import { formatDistanceToNow, format } from 'date-fns';

export function DocumentDetailPage() {
  const { projectId, documentId } = useParams<{ projectId: string; documentId: string }>();
  const [document, setDocument] = useState<any>(null);
  const [chunks, setChunks] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [chunksLoading, setChunksLoading] = useState(false);
  const [activeTab, setActiveTab] = useState<'overview' | 'chunks'>('overview');
  const [copied, setCopied] = useState<string | null>(null);

  const fetchDocument = async () => {
    try {
      const data = await documentsApi.get(documentId!, projectId!);
      setDocument(data);
    } catch (error) {
      console.error('Failed to fetch document:', error);
    }
  };

  const fetchChunks = async () => {
    setChunksLoading(true);
    try {
      const response = await documentsApi.getChunks(documentId!, projectId!);
      setChunks(response.chunks);
    } catch (error) {
      console.error('Failed to fetch chunks:', error);
    } finally {
      setChunksLoading(false);
    }
  };

  useEffect(() => {
    fetchDocument();
  }, [documentId]);

  useEffect(() => {
    if (activeTab === 'chunks') fetchChunks();
  }, [activeTab, documentId]);

  const handleDownload = async () => {
    try {
      const response = await documentsApi.download(documentId!, projectId!);
      window.open(response.download_url, '_blank');
    } catch (error) {
      alert('Failed to generate download URL');
    }
  };

  const handleDelete = async () => {
    if (!confirm('Are you sure you want to delete this document?')) return;
    try {
      await documentsApi.delete(documentId!, projectId!);
      window.location.href = `/projects/${projectId}/documents`;
    } catch (error) {
      alert('Failed to delete document');
    }
  };

  const copyToClipboard = async (text: string) => {
    await navigator.clipboard.writeText(text);
    setCopied('Copied!');
    setTimeout(() => setCopied(null), 2000);
  };

  const formatFileSize = (bytes: number) => {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  };

  const getStatusBadge = (status: string) => {
    const badges: Record<string, string> = {
      pending: 'badge-warning',
      processing: 'badge-primary',
      indexed: 'badge-success',
      failed: 'badge-danger',
    };
    return `badge ${badges[status] || 'badge-gray'}`;
  };

  if (loading && !document) {
    return (
      <div className="min-h-screen flex items-center justify-center">
        <div className="animate-spin rounded-full h-12 w-12 border-4 border-primary border-t-transparent"></div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-4">
        <Link to={`/projects/${projectId}/documents`} className="p-2 text-gray-500 hover:text-gray-700 dark:hover:text-gray-300">
          <ArrowLeft className="w-5 h-5" />
        </Link>
        <div>
          <h1 className="text-2xl font-bold text-gray-900 dark:text-white truncate">{document?.original_filename}</h1>
          <p className="text-gray-600 dark:text-gray-400">
            {formatFileSize(document?.size_bytes)} • {document?.content_type}
          </p>
        </div>
      </div>

      <div className="flex flex-col sm:flex-row gap-4">
        <div className="flex-1 space-y-6">
          <div className="card">
            <div className="p-4 border-b border-gray-200 dark:border-gray-700 flex items-center justify-between">
              <h2 className="text-lg font-semibold text-gray-900 dark:text-white">Document Info</h2>
              <div className="flex items-center gap-2">
                <button
                  onClick={handleDownload}
                  className="btn-secondary btn-sm"
                >
                  <Download className="w-4 h-4 mr-2" />
                  Download
                </button>
                <button
                  onClick={() => { if (confirm('Delete this document?')) { /* handle delete */ } }}
                  className="btn-danger btn-sm"
                >
                  <Trash2 className="w-4 h-4" />
                </button>
              </div>
            </div>

            <dl className="p-4 space-y-4">
              <div className="grid grid-cols-2 gap-4">
                <div>
                  <dt className="text-sm text-gray-500 dark:text-gray-400">Filename</dt>
                  <dd className="font-mono text-sm break-all">{document?.original_filename}</dd>
                </div>
                <div>
                  <dt className="text-sm text-gray-500 dark:text-gray-400">Content Type</dt>
                  <dd className="text-sm font-mono">{document?.content_type}</dd>
                </div>
                <div>
                  <dt className="text-sm text-gray-500 dark:text-gray-400">Size</dt>
                  <dd className="text-sm">{document?.size_bytes ? `${(document.size_bytes / 1024).toFixed(1)} KB` : 'N/A'}</dd>
                </div>
                <div>
                  <dt className="text-sm text-gray-500 dark:text-gray-400">Status</dt>
                  <dd>
                    <span className={getStatusBadge(document?.status)}>
                      {document?.status}
                    </span>
                  </dd>
                </div>
                <div>
                  <dt className="text-sm text-gray-500 dark:text-gray-400">Chunks</dt>
                  <dd className="text-sm">{document?.chunks_count || 0}</dd>
                </div>
                <div>
                  <dt className="text-sm text-gray-500 dark:text-gray-400">Uploaded</dt>
                  <dd className="text-sm">{formatDistanceToNow(new Date(document?.created_at), { addSuffix: true })}</dd>
                </div>
                <div>
                  <dt className="text-sm text-gray-500 dark:text-gray-400">Processed</dt>
                  <dd className="text-sm">
                    {document?.processed_at ? formatDistanceToNow(new Date(document.processed_at), { addSuffix: true }) : 'Not processed'}
                  </dd>
                </div>
              </div>
            </dl>
          </div>

          <div className="card mt-6">
            <div className="p-4 border-b border-gray-200 dark:border-gray-700 flex items-center justify-between">
              <h2 className="text-lg font-semibold text-gray-900 dark:text-white">Chunks</h2>
              <span className="text-sm text-gray-500 dark:text-gray-400">{chunks.length} chunks</span>
            </div>
            <div className="divide-y divide-gray-200 dark:divide-gray-700">
              {chunksLoading ? (
                <div className="p-8 text-center">
                  <div className="animate-spin rounded-full h-8 w-8 border-4 border-primary border-t-transparent mx-auto"></div>
                </div>
              ) : chunks.length === 0 ? (
                <div className="p-12 text-center">
                  <p className="text-gray-500 dark:text-gray-400">No chunks available</p>
                </div>
              ) : (
                <div className="divide-y divide-gray-200 dark:divide-gray-700 max-h-96 overflow-y-auto">
                  {chunks.map((chunk) => (
                    <div
                      key={chunk.id}
                      className="p-4 hover:bg-gray-50 dark:hover:bg-gray-800/50 flex items-start justify-between gap-4"
                    >
                      <div className="flex-1 min-w-0">
                        <div className="flex items-center gap-2 mb-2">
                          <span className="text-xs font-medium text-gray-500 dark:text-gray-400">
                            Chunk #{chunk.chunk_index}
                          </span>
                          <span className="text-xs text-gray-400 dark:text-gray-500">
                            {chunk.token_count} tokens
                          </span>
                          {chunk.qdrant_point_id && (
                            <span className="text-xs badge badge-primary">Vectorized</span>
                          )}
                        </div>
                        <p className="text-sm text-gray-700 dark:text-gray-300 line-clamp-3 font-mono text-xs">
                          {chunk.content}
                        </p>
                        {chunk.chunk_metadata && Object.keys(chunk.chunk_metadata).length > 0 && (
                          <details className="mt-2">
                            <summary className="text-xs text-gray-500 cursor-pointer">Metadata</summary>
                            <pre className="mt-1 text-xs bg-gray-100 dark:bg-gray-800 p-2 rounded overflow-x-auto">
                              {JSON.stringify(chunk.chunk_metadata, null, 2)}
                            </pre>
                          </details>
                        )}
                      </div>
                      <div className="flex items-center gap-2">
                        <button
                          onClick={() => copyToClipboard(chunk.content)}
                          className="p-2 text-gray-400 hover:text-gray-600 dark:hover:text-gray-300 rounded-lg hover:bg-gray-100 dark:hover:bg-gray-800"
                          title="Copy chunk"
                        >
                          {copied === chunk.id ? (
                            <Check className="w-4 h-4 text-green-500" />
                          ) : (
                            <Copy className="w-4 h-4" />
                          )}
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}