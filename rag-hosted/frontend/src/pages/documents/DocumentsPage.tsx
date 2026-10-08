import { useState, useEffect, useRef } from 'react';
import { Link, useParams } from 'react-router-dom';
import { documentsApi, resolveContentType } from '@/lib/api';
import { Document, DocumentStatus } from '@/types';
import { useAuth } from '@/lib/auth-provider';
import {
  Plus,
  FileText,
  Download,
  Trash2,
  MoreVertical,
  Loader2,
  Eye,
  Settings,
  Clock,
  File,
  Filter,
  Search,
} from 'lucide-react';
import { formatDistanceToNow, format } from 'date-fns';

export function DocumentsPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const [documents, setDocuments] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState<DocumentStatus | 'all'>('all');
  const [uploading, setUploading] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const fetchDocuments = async () => {
    try {
      const response = await documentsApi.list(projectId!, {
        page: 1,
        page_size: 100,
        status_filter: statusFilter === 'all' ? undefined : statusFilter,
      });
      setDocuments(response.documents);
    } catch (error) {
      console.error('Failed to fetch documents:', error);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchDocuments();
  }, [projectId, statusFilter]);

  const handleFileUpload = async (file: File) => {
    setUploading(true);
    try {
      const contentType = resolveContentType(file);

      // Get presigned URL
      const presigned = await documentsApi.getPresignedUrl({
        filename: file.name,
        content_type: contentType,
        size_bytes: file.size,
      }, projectId!);

      // Upload directly to object storage
      await fetch(presigned.upload_url, {
        method: 'PUT',
        body: file,
        headers: { 'Content-Type': contentType },
      });

      // Confirm upload
      await documentsApi.confirmUpload({
        object_key: presigned.object_key,
        filename: file.name,
        content_type: contentType,
        size_bytes: file.size,
      }, projectId!);

      // Refresh documents
      fetchDocuments();
    } catch (error: any) {
      alert(error.response?.data?.detail || 'Upload failed');
    } finally {
      setUploading(false);
    }
  };

  const handleFileSelect = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = ''; // allow re-selecting the same file consecutively
    if (file) handleFileUpload(file);
  };

  const handleDeleteDocument = async (documentId: string) => {
    if (!confirm('Are you sure you want to delete this document?')) return;
    try {
      await documentsApi.delete(documentId, projectId!);
      fetchDocuments();
    } catch (error) {
      alert('Failed to delete document');
    }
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

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-gray-900 dark:text-white">Documents</h1>
          <p className="text-gray-600 dark:text-gray-400 mt-1">
            Manage your documents and knowledge base
          </p>
        </div>
        <button
          onClick={() => fileInputRef.current?.click()}
          className="btn-primary"
          disabled={uploading}
        >
          {uploading ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : <Plus className="w-4 h-4 mr-2" />}
          {uploading ? 'Uploading...' : 'Upload Document'}
        </button>
        <input
          ref={fileInputRef}
          type="file"
          className="hidden"
          onChange={handleFileSelect}
        />
      </div>

      <div className="card">
        <div className="p-4 border-b border-gray-200 dark:border-gray-700 flex flex-col sm:flex-row gap-4 items-start sm:flex-row items-center justify-between">
          <div className="relative w-full sm:w-64">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-5 h-5 text-gray-400" />
            <input
              type="text"
              placeholder="Search documents..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="input pl-10"
            />
          </div>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value as DocumentStatus | 'all')}
            className="input w-full sm:w-40"
          >
            <option value="all">All Status</option>
            <option value="pending">Pending</option>
            <option value="processing">Processing</option>
            <option value="indexed">Indexed</option>
            <option value="failed">Failed</option>
          </select>
        </div>

        <div className="divide-y divide-gray-200 dark:divide-gray-700">
          {loading ? (
            <div className="p-8 text-center">
              <div className="animate-spin rounded-full h-8 w-8 border-4 border-primary border-t-transparent mx-auto"></div>
            </div>
          ) : documents.length === 0 ? (
            <div className="p-12 text-center">
              <FileText className="w-12 h-12 mx-auto text-gray-300 dark:text-gray-600 mb-4" />
              <h3 className="text-lg font-medium text-gray-900 dark:text-white mb-2">
                No documents yet
              </h3>
              <p className="text-gray-500 dark:text-gray-400 mb-4">
                Upload your first document to get started
              </p>
              <button
                onClick={() => fileInputRef.current?.click()}
                className="btn-primary"
              >
                <Plus className="w-4 h-4 mr-2" />
                Upload Document
              </button>
            </div>
          ) : (
            <div className="divide-y divide-gray-200 dark:divide-gray-700">
              {documents.map((doc) => (
                <div
                  key={doc.id}
                  className="p-4 hover:bg-gray-50 dark:hover:bg-gray-800/50 flex items-center justify-between"
                >
                  <div className="flex items-center gap-4 flex-1 min-w-0">
                    <div className="w-10 h-10 rounded-lg bg-gray-100 dark:bg-gray-800 flex items-center justify-center">
                      <FileText className="w-5 h-5 text-gray-500" />
                    </div>
                    <div className="min-w-0">
                      <Link
                        to={`/projects/${projectId}/documents/${doc.id}`}
                        className="font-medium text-gray-900 dark:text-white hover:text-primary truncate block"
                      >
                        {doc.original_filename}
                      </Link>
                      <p className="text-sm text-gray-500 dark:text-gray-400 truncate">
                        {formatFileSize(doc.size_bytes)} • {doc.content_type} •
                        {formatDistanceToNow(new Date(doc.created_at), { addSuffix: true })}
                      </p>
                    </div>
                  </div>
                  <div className="flex items-center gap-4 text-sm text-gray-500 dark:text-gray-400">
                    <span className={`${getStatusBadge(doc.status)} text-xs`}>
                      {doc.status}
                    </span>
                    {doc.chunks_count > 0 && (
                      <span className="text-xs text-gray-500 dark:text-gray-400">
                        {doc.chunks_count} chunks
                      </span>
                    )}
                    <div className="flex items-center gap-1">
                      <Link
                        to={`/projects/${projectId}/documents/${doc.id}`}
                        className="p-2 text-gray-400 hover:text-gray-600 dark:hover:text-gray-300 rounded-lg hover:bg-gray-100 dark:hover:bg-gray-800"
                        title="View Details"
                      >
                        <Eye className="w-4 h-4" />
                      </Link>
                      <button
                        onClick={() => handleDeleteDocument(doc.id)}
                        className="p-2 text-gray-400 hover:text-red-600 dark:hover:text-red-400 rounded-lg hover:bg-gray-100 dark:hover:bg-gray-800"
                        title="Delete"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}