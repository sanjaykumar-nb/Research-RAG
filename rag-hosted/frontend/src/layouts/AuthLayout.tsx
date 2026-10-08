import { Outlet } from 'react-router-dom';

export function AuthLayout() {
  return (
    <div className="min-h-screen flex items-center justify-center bg-gray-50 dark:bg-gray-950 px-4">
      <div className="w-full max-w-md">
        <div className="text-center mb-8">
          <h1 className="text-3xl font-bold text-gray-900 dark:text-white">
            RAG Platform
          </h1>
          <p className="text-gray-600 dark:text-gray-400 mt-2">
            Sign in to access your knowledge base
          </p>
        </div>
        <div className="card p-8">
          <Outlet />
        </div>
        <p className="text-center text-sm text-gray-500 dark:text-gray-400 mt-6">
          RAG Platform v0.1.0
        </p>
      </div>
    </div>
  );
}