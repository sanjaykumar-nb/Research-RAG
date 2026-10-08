import { useState, useEffect } from 'react';
import { useParams, Link } from 'react-router-dom';
import { projectsApi, documentsApi } from '@/lib/api';
import { Project, Document } from '@/types';
import {
  ArrowLeft,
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
} from 'lucide-react';
import { formatDistanceToNow, format } from 'date-fns';

export function ProjectDetailPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const [project, setProject] = useState<any>(null);
  const [documents, setDocuments] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [docLoading, setDocLoading] = useState(false);
  const [uploading, setUploading] = useState(false);

  const fetchProject = async () => {
    try {
      const data = await projectsApi.get(projectId!);
      setProject(data);
    } catch (error) {
      console.error('Failed to fetch project:', error);
    }
  };

  const fetchDocuments = async () => {
    setDocLoading(true);
    try {
      const response = await documentsApi.list(projectId!);
      setDocuments(response.documents);
    } catch (error) {
      console.error('Failed to fetch documents:', error);
    } finally {
      setDocLoading(false);
    }
  };

  useEffect(() => {
    fetchProject();
    fetchDocuments();
  }, [projectId]);

  const handleFileUpload = async (file: File) => {
    setUploading(true);
    try {
      // Get presigned URL
      const presigned = await documentsApi.getPresignedUrl({
        filename: file.name,
        content_type: file.type,
        size_bytes: file.size,
      }, projectId!);

      // Upload to R2
      await fetch(presigned.upload_url, {
        method: 'PUT',
        body: file,
        headers: { 'Content-Type': file.type },
      });

      // Confirm upload
      await documentsApi.confirmUpload({
        object_key: presigned.object_key,
        filename: file.name,
        content_type: file.type,
        size_bytes: file.size,
      }, projectId!);

      // Refresh documents
      fetchDocuments();
    } catch (error: any) {
      alert(error.response?.data?.detail || 'Upload failed');
    }
  };

  const handleFileSelect = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) handleFileUpload(file);
  };

  const handleDownload = async (documentId: string) => {
    try {
      const response = await documentsApi.download(documentId, projectId!);
      window.open(response.download_url, '_blank');
    } catch (error) {
      alert('Failed to generate download URL');
    }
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
      <div className="flex items-center gap-4">
        <Link to="/projects" className="p-2 text-gray-500 hover:text-gray-700 dark:hover:text-gray-300">
          <ArrowLeft className="w-5 h-5" />
        </Link>
        <div>
          <h1 className="text-2xl font-bold text-gray-900 dark:text-white">{project?.name}</h1>
          <p className="text-gray-600 dark:text-gray-400">{project?.description}</p>
        </div>
      </div>

      <div className="flex flex-col sm:flex-row gap-6">
        <div className="flex-1 space-y-6">
          <div className="card">
            <div className="p-4 border-b border-gray-200 dark:border-gray-700 flex items-center justify-between">
              <h2 className="text-lg font-semibold text-gray-900 dark:text-white">Documents</h2>
              <label className="btn-primary">
                <Plus className="w-4 h-4 mr-2" />
                Upload Document
                <input
                  type="file"
                  className="sr-only"
                  accept=".pdf,.docx,.txt,.md,.json,.py,.js,.ts,.java,.cpp,.cs,.go,.rs"
                  multiple
                  onChange={(e) => Array.from(e.target.files || []).forEach(handleFileUpload)}
                />
              </label>
            </div>

            <div className="divide-y divide-gray-200 dark:divide-gray-700">
              {documents.length === 0 ? (
                <div className="p-12 text-center">
                  <FileText className="w-12 h-12 mx-auto text-gray-300 dark:text-gray-600 mb-4" />
                  <h3 className="text-lg font-medium text-gray-900 dark:text-white mb-2">
                    No documents yet
                  </h3>
                  <p className="text-gray-500 dark:text-gray-400 mb-4">
                    Upload your first document to get started
                  </p>
                  <label className="btn-primary cursor-pointer">
                    <Plus className="w-4 h-4 mr-2" />
                    Upload Document
                    <input
                      type="file"
                      className="sr-only"
                      accept=".pdf,.docx,.txt,.md,.json,.py,.js,.ts,.java,.cpp,.cs,.go,.rs"
                      multiple
                      onChange={(e) => Array.from(e.target.files || []).forEach(handleFileUpload)}
                    />
                  </label>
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
                          <p className="text-sm text-gray-500 dark:text-gray-400">
                            {formatFileSize(doc.size_bytes)} • {doc.content_type} •
                            {formatDistanceToNow(new Date(doc.created_at), { addSuffix: true })}
                          </p>
                        </div>
                      </div>
                      <div className="flex items-center gap-2">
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
                            onClick={() => handleDownload(doc.id)}
                            className="p-2 text-gray-400 hover:text-gray-600 dark:hover:text-gray-300 rounded-lg hover:bg-gray-100 dark:hover:bg-gray-800"
                            title="Download"
                          >
                            <Download className="w-4 h-4" />
                          </button>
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
      </div>
    </div>
  );
}