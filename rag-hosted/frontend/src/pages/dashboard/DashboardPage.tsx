import { useState, useEffect } from 'react';
import { Link } from 'react-router-dom';
import { useAuth } from '@/lib/auth-provider';
import { projectsApi, adminApi } from '@/lib/api';
import { Project, User } from '@/types';
import {
  FolderKanban,
  Users,
  FileText,
  Search,
  Plus,
  Settings,
  TrendingUp,
  Clock,
  FolderOpen,
  ExternalLink,
  MoreVertical,
  Edit,
  Trash2,
  Eye,
} from 'lucide-react';
import { formatDistanceToNow } from 'date-fns';

export function DashboardPage() {
  const { user } = useAuth();
  const [projects, setProjects] = useState<any[]>([]);
  const [stats, setStats] = useState<any>({});
  const [loading, setLoading] = useState(true);
  const [recentActivity, setRecentActivity] = useState<any[]>([]);

  const fetchData = async () => {
    try {
      const projectsRes = await projectsApi.list();
      setProjects(projectsRes);
    } catch (error) {
      console.error('Failed to fetch dashboard data:', error);
    } finally {
      setLoading(false);
    }

    // /admin/stats is admin-only; a regular user 403ing here must not
    // break the project list fetched above, so it's kept out of the
    // same Promise.all and failures here are silent for non-admins.
    if (user?.role === 'admin') {
      try {
        const statsRes = await adminApi.getStats();
        setStats(statsRes);
      } catch (error) {
        console.error('Failed to fetch admin stats:', error);
      }
    }
  };

  useEffect(() => {
    fetchData();
  }, [user?.role]);

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center">
        <div className="animate-spin rounded-full h-12 w-12 border-4 border-primary border-t-transparent"></div>
      </div>
    );
  }

  const recentProjects = projects.slice(0, 5);

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-gray-900 dark:text-white">
            Welcome back, {user?.full_name || user?.email?.split('@')[0]}
          </h1>
          <p className="text-gray-600 dark:text-gray-400 mt-1">
            Here's what's happening with your projects
          </p>
        </div>
        <Link to="/projects" className="btn-primary">
          <Plus className="w-4 h-4 mr-2" />
          New Project
        </Link>
      </div>

      {/* Stats Cards */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6">
        <div className="card p-6">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm text-gray-500 dark:text-gray-400">Total Projects</p>
              <p className="text-3xl font-bold text-gray-900 dark:text-white mt-1">
                {stats.projects?.total || 0}
              </p>
            </div>
            <div className="w-12 h-12 rounded-lg bg-primary/10 flex items-center justify-center">
              <FolderKanban className="w-6 h-6 text-primary" />
            </div>
          </div>
        </div>
        <div className="card p-6">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm text-gray-500 dark:text-gray-400">Documents</p>
              <p className="text-3xl font-bold text-gray-900 dark:text-white mt-1">
                {stats.documents?.total || 0}
              </p>
            </div>
            <div className="w-12 h-12 rounded-lg bg-green-100 dark:bg-green-900/30 flex items-center justify-center">
              <FileText className="w-6 h-6 text-green-600 dark:text-green-400" />
            </div>
          </div>
        </div>
        <div className="card p-6">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm text-gray-500 dark:text-gray-400">Queries Today</p>
              <p className="text-3xl font-bold text-gray-900 dark:text-white mt-1">
                {stats.usage_24h?.queries || 0}
              </p>
            </div>
            <div className="w-12 h-12 rounded-lg bg-blue-100 dark:bg-blue-900/30 flex items-center justify-center">
              <Search className="w-6 h-6 text-blue-600 dark:text-blue-400" />
            </div>
          </div>
        </div>
        <div className="card p-6">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm text-gray-500 dark:text-gray-400">Storage Used</p>
              <p className="text-3xl font-bold text-gray-900 dark:text-white mt-1">
                {(stats.documents?.total_size_bytes ? (stats.documents.total_size_bytes / (1024 * 1024)).toFixed(1) : 0)} MB
              </p>
            </div>
            <div className="w-12 h-12 rounded-lg bg-purple-100 dark:bg-purple-900/30 flex items-center justify-center">
              <FileText className="w-6 h-6 text-purple-600 dark:text-purple-400" />
            </div>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Recent Projects */}
        <div className="card">
          <div className="p-4 border-b border-gray-200 dark:border-gray-700 flex items-center justify-between">
            <h2 className="text-lg font-semibold text-gray-900 dark:text-white">Recent Projects</h2>
            <Link to="/projects" className="text-sm text-primary hover:underline">View All</Link>
          </div>
          <div className="divide-y divide-gray-200 dark:divide-gray-700">
            {recentProjects.length === 0 ? (
              <div className="p-8 text-center">
                <p className="text-gray-500 dark:text-gray-400 mb-4">No projects yet</p>
                <Link to="/projects" className="btn-primary">
                  Create your first project
                </Link>
              </div>
            ) : (
              <div className="divide-y divide-gray-200 dark:divide-gray-700">
                {recentProjects.map((project: any) => (
                  <Link
                    key={project.id}
                    to={`/projects/${project.id}`}
                    className="p-4 hover:bg-gray-50 dark:hover:bg-gray-800/50 flex items-center justify-between transition-colors"
                  >
                    <div className="flex items-center gap-4">
                      <div className="w-10 h-10 rounded-lg bg-primary/10 flex items-center justify-center">
                        <FolderKanban className="w-5 h-5 text-primary" />
                      </div>
                      <div className="min-w-0">
                        <p className="font-medium text-gray-900 dark:text-white truncate">{project.name}</p>
                        <p className="text-sm text-gray-500 dark:text-gray-400 truncate">{project.description || 'No description'}</p>
                      </div>
                    </div>
                    <div className="text-sm text-gray-500 dark:text-gray-400">
                      {formatDistanceToNow(new Date(project.updated_at), { addSuffix: true })}
                    </div>
                  </Link>
                ))}
              </div>
            )}

          </div>
        </div>

        {/* Quick Actions */}
        <div className="card">
          <div className="p-4 border-b border-gray-200 dark:border-gray-700">
            <h2 className="text-lg font-semibold text-gray-900 dark:text-white">Quick Actions</h2>
          </div>
          <div className="p-4 grid grid-cols-2 md:grid-cols-4 gap-4">
            <Link to="/projects" className="card p-4 hover:bg-gray-50 dark:hover:bg-gray-800/50 transition-colors text-center group">
              <FolderKanban className="w-8 h-8 mx-auto text-primary group-hover:text-primary-hover transition-colors mb-2" />
              <p className="text-sm font-medium text-gray-700 dark:text-gray-300">New Project</p>
            </Link>
            <Link to="/query" className="card p-4 hover:bg-gray-50 dark:hover:bg-gray-800/50 transition-colors text-center group">
              <Search className="w-8 h-8 mx-auto text-primary group-hover:text-primary-hover transition-colors mb-2" />
              <p className="text-sm font-medium text-gray-700 dark:text-gray-300">Ask a Question</p>
            </Link>
            <Link to="/documents" className="card p-4 hover:bg-gray-50 dark:hover:bg-gray-800/50 transition-colors text-center group">
              <FileText className="w-8 h-8 mx-auto text-primary group-hover:text-primary-hover transition-colors mb-2" />
              <p className="text-sm font-medium text-gray-700 dark:text-gray-300">Upload Document</p>
            </Link>
            <Link to="/settings" className="card p-4 hover:bg-gray-50 dark:hover:bg-gray-800/50 transition-colors text-center group">
              <Settings className="w-8 h-8 mx-auto text-primary group-hover:text-primary-hover transition-colors mb-2" />
              <p className="text-sm font-medium text-gray-700 dark:text-gray-300">Settings</p>
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
}