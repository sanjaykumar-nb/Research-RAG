import { useState, useEffect } from 'react';
import { adminApi } from '@/lib/api';
import { Search, Filter, ChevronDown, Download, Eye, Calendar, Clock } from 'lucide-react';
import { formatDistanceToNow, format } from 'date-fns';

export function AdminAuditLogsPage() {
  const [logs, setLogs] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(50);
  const [search, setSearch] = useState('');
  const [userId, setUserId] = useState('');
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');

  const fetchLogs = async () => {
    setLoading(true);
    try {
      const response = await adminApi.getAuditLogs({
        limit: pageSize,
        offset: (page - 1) * pageSize,
        user_id: userId || undefined,
        start_date: startDate || undefined,
        end_date: endDate || undefined,
      });
      setLogs(response.logs);
      setTotal(response.total);
    } catch (error) {
      console.error('Failed to fetch audit logs:', error);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchLogs();
  }, [page, pageSize, search, userId, startDate, endDate]);

  const exportLogs = () => {
    // In a real app, this would trigger a CSV/JSON download
    alert('Export functionality would be implemented here');
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-gray-900 dark:text-white">Audit Logs</h1>
          <p className="text-gray-600 dark:text-gray-400 mt-1">
            Monitor system activity and user actions
          </p>
        </div>
        <button onClick={exportLogs} className="btn-secondary">
          <Download className="w-4 h-4 mr-2" />
          Export Logs
        </button>
      </div>

      <div className="card">
        <div className="p-4 border-b border-gray-200 dark:border-gray-700 flex flex-col sm:flex-row gap-4 items-start sm:items-center justify-between">
          <div className="relative w-full sm:w-64">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-5 h-5 text-gray-400" />
            <input
              type="text"
              placeholder="Search logs..."
              value={search}
              onChange={(e) => { setSearch(e.target.value); setPage(1); }}
              className="input pl-10"
            />
          </div>
          <div className="flex flex-col sm:flex-row gap-2">
            <select
              value={userId}
              onChange={(e) => { setUserId(e.target.value); setPage(1); }}
              className="input w-full sm:w-48"
            >
              <option value="">All Users</option>
            </select>
            <div className="flex gap-2">
              <input
                type="date"
                value={startDate}
                onChange={(e) => { setStartDate(e.target.value); setPage(1); }}
                className="input w-full sm:w-40"
                placeholder="Start Date"
              />
              <input
                type="date"
                value={endDate}
                onChange={(e) => { setEndDate(e.target.value); setPage(1); }}
                className="input w-full sm:w-40"
                placeholder="End Date"
              />
            </div>
          </div>
          <Filter className="w-5 h-5 text-gray-400" />
        </div>

        <div className="overflow-x-auto">
          <table className="w-full">
            <thead>
              <tr className="text-left text-sm text-gray-500 dark:text-gray-400 border-b border-gray-200 dark:border-gray-700">
                <th className="pb-3 px-4 font-medium">Timestamp</th>
                <th className="pb-3 px-4 font-medium">User</th>
                <th className="pb-3 px-4 font-medium">Event</th>
                <th className="pb-3 px-4 font-medium">Resource</th>
                <th className="pb-3 px-4 font-medium">Status</th>
                <th className="pb-3 px-4 font-medium">IP Address</th>
                <th className="pb-3 px-4 font-medium">Details</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-200 dark:divide-gray-700">
              {loading ? (
                <tr>
                  <td colSpan={7} className="text-center py-8">
                    <div className="animate-spin rounded-full h-8 w-8 border-4 border-primary border-t-transparent mx-auto"></div>
                  </td>
                </tr>
              ) : logs.length === 0 ? (
                <tr>
                  <td colSpan={7} className="text-center py-8 text-gray-500 dark:text-gray-400">
                    No audit logs found
                  </td>
                </tr>
              ) : (
                logs.map((log) => (
                  <tr key={log.id} className="hover:bg-gray-50 dark:hover:bg-gray-800/50">
                    <td className="py-3 px-4 text-sm text-gray-500 dark:text-gray-400 whitespace-nowrap">
                      {formatDistanceToNow(new Date(log.created_at), { addSuffix: true })}
                    </td>
                    <td className="py-3 px-4 text-sm text-gray-900 dark:text-white">
                      {log.user_id}
                    </td>
                    <td className="py-3 px-4 text-sm">
                      <span className="badge badge-primary">{log.endpoint || log.action}</span>
                    </td>
                    <td className="py-3 px-4 text-sm text-gray-500 dark:text-gray-400">
                      {log.project_id || '-'}
                    </td>
                    <td className="py-3 px-4">
                      <span className={`badge ${log.status_code >= 400 ? 'badge-danger' : 'badge-success'}`}>
                        {log.status_code}
                      </span>
                    </td>
                    <td className="py-3 px-4 text-sm text-gray-500 dark:text-gray-400">
                      {log.ip_address || '-'}
                    </td>
                    <td className="py-3 px-4">
                      <button className="text-primary hover:underline text-sm">View</button>
                    </td>
                  </tr>
                )))}
              </tbody>
            </table>
          </div>

          <div className="flex items-center justify-between px-4 py-4">
            <p className="text-sm text-gray-500 dark:text-gray-400">
              Showing {(page - 1) * pageSize + 1} to {Math.min(page * pageSize, total)} of {total} logs
            </p>
            <div className="flex items-center gap-2">
              <button
                onClick={() => setPage(page - 1)}
                disabled={page === 1}
                className="btn-secondary btn-sm"
              >
                Previous
              </button>
              <button
                onClick={() => setPage(page + 1)}
                disabled={page * pageSize >= total}
                className="btn-secondary btn-sm"
              >
                Next
              </button>
            </div>
          </div>
        </div>
      </div>
  );
}
