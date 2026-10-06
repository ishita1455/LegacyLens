import { useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { 
  FiGrid, 
  FiCode, 
  FiGitBranch, 
  FiSearch, 
  FiGitMerge, 
  FiMessageSquare,
  FiLayers,
  FiActivity,
  FiRefreshCw,
  FiTrash2,
  FiHome
} from 'react-icons/fi';
import { useRepository } from '../contexts/RepositoryContext';
import { reindexRepository, deleteRepository } from '../services/api';
import './Layout.css';

const Layout = ({ children }) => {
  const location = useLocation();
  const { 
    selectedRepositoryId, 
    setSelectedRepositoryId, 
    repositories, 
    loading, 
    error,
    refreshRepositories
  } = useRepository();
  const [reindexing, setReindexing] = useState(false);
  const [deleting, setDeleting] = useState(false);

  const handleReindex = async () => {
    if (!selectedRepositoryId || reindexing) return;
    
    const selectedRepo = repositories.find(r => r.id === selectedRepositoryId);
    if (!selectedRepo) return;

    const repositoryPath = prompt(
      `Enter the repository path for "${selectedRepo.name || selectedRepo.id}":\n\n` +
      `Examples:\n` +
      `  Windows: C:\\projects\\SketchFill\n` +
      `  Unix:    /projects/SketchFill`,
      `C:\\projects\\${selectedRepo.id}`
    );
    
    if (!repositoryPath) return;

    setReindexing(true);

    try {
      const result = await reindexRepository(selectedRepo.id, repositoryPath);
      alert(`✅ Successfully re-indexed ${selectedRepo.name || selectedRepo.id}!\n\n${result.message}\n\nFiles: ${result.statistics?.files_processed || 0}\nChunks: ${result.statistics?.chunks_created || 0}`);
      refreshRepositories();
    } catch (err) {
      const errorMsg = err.response?.data?.detail || err.message || 'Re-indexing failed';
      alert(`❌ Re-indexing failed:\n\n${errorMsg}`);
    } finally {
      setReindexing(false);
    }
  };

  const handleDelete = async () => {
    if (!selectedRepositoryId || deleting) return;
    
    const selectedRepo = repositories.find(r => r.id === selectedRepositoryId);
    if (!selectedRepo) return;

    const confirmed = confirm(
      `⚠️ Delete Repository?\n\n` +
      `This will permanently delete:\n` +
      `  • Repository: ${selectedRepo.name || selectedRepo.id}\n` +
      `  • All Neo4j graph data\n` +
      `  • All Qdrant vector embeddings\n\n` +
      `This action cannot be undone!\n\n` +
      `Type the repository name to confirm:`
    );
    
    if (!confirmed) return;

    setDeleting(true);

    try {
      await deleteRepository(selectedRepo.id);
      alert(`✅ Repository "${selectedRepo.name || selectedRepo.id}" deleted successfully!`);
      setSelectedRepositoryId(null);
      refreshRepositories();
    } catch (err) {
      const errorMsg = err.response?.data?.detail || err.message || 'Deletion failed';
      alert(`❌ Deletion failed:\n\n${errorMsg}`);
    } finally {
      setDeleting(false);
    }
  };

  const navItems = selectedRepositoryId ? [
    { path: '/dashboard', icon: FiGrid, label: 'Dashboard' },
    { path: '/code-explorer', icon: FiCode, label: 'Code Explorer' },
    { path: '/knowledge-graph', icon: FiGitBranch, label: 'Knowledge Graph' },
    { path: '/complexity', icon: FiActivity, label: 'Complexity Heat Map' },
    { path: '/semantic-search', icon: FiSearch, label: 'Semantic Search' },
    { path: '/impact-analysis', icon: FiGitMerge, label: 'Impact Analysis' },
    { path: '/ai-chat', icon: FiMessageSquare, label: 'AI Chat' },
  ] : [];

  const selectedRepo = repositories.find(r => r.id === selectedRepositoryId);

  return (
    <div className="app-container">
      <aside className="sidebar">
        <div className="sidebar-header">
          <FiLayers className="logo-icon" />
          <h1 className="logo-text">LegacyLens</h1>
        </div>

        <nav className="sidebar-nav">
          {selectedRepositoryId && (
            <Link
              to="/"
              className={`nav-item ${location.pathname === '/' ? 'active' : ''}`}
              title="Back to repository selection"
            >
              <FiHome className="nav-icon" />
              <span className="nav-label">Home</span>
            </Link>
          )}
          
          {navItems.map((item) => (
            <Link
              key={item.path}
              to={item.path}
              className={`nav-item ${location.pathname === item.path ? 'active' : ''}`}
            >
              <item.icon className="nav-icon" />
              <span className="nav-label">{item.label}</span>
            </Link>
          ))}
          
          {!selectedRepositoryId && navItems.length === 0 && (
            <div className="sidebar-empty">
              <p style={{ color: '#718096', padding: '1rem', textAlign: 'center', fontSize: '0.9rem' }}>
                Select a repository from the homepage to access features
              </p>
            </div>
          )}
        </nav>
      </aside>

      <main className="main-content">
        {selectedRepositoryId && (
          <header className="top-header">
            <div className="repository-selector-navbar">
              <span className="repo-label">Repository:</span>
              {loading ? (
                <span className="repo-loading">Loading...</span>
              ) : error ? (
                <span className="repo-error">{error}</span>
              ) : (
                <>
                  <select 
                    value={selectedRepositoryId || ''} 
                    onChange={(e) => setSelectedRepositoryId(e.target.value)}
                    className="repo-select-navbar"
                  >
                    <option value="">All Repositories</option>
                    {repositories.map((repo) => (
                      <option key={repo.id} value={repo.id}>
                        {repo.name || repo.id}
                      </option>
                    ))}
                  </select>
                  <button
                    onClick={handleReindex}
                    disabled={reindexing || deleting}
                    className="reindex-button"
                    title="Re-index this repository (clear and rebuild all data)"
                  >
                    <FiRefreshCw className={reindexing ? 'spinning' : ''} size={16} />
                    {reindexing ? 'Re-indexing...' : 'Re-index'}
                  </button>
                  <button
                    onClick={handleDelete}
                    disabled={reindexing || deleting}
                    className="delete-button"
                    title="Delete this repository and all its data"
                  >
                    <FiTrash2 size={16} />
                    {deleting ? 'Deleting...' : 'Delete'}
                  </button>
                </>
              )}
            </div>
            <div className="grounded-badge">
              <svg width="16" height="16" viewBox="0 0 16 16" fill="none">
                <path d="M13.5 5.5L6.5 12.5L2.5 8.5" stroke="#48bb78" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"/>
              </svg>
              <span>Grounded Code Intelligence</span>
            </div>
          </header>
        )}

        <div className="content-area">
          {children}
        </div>
      </main>
    </div>
  );
};

export default Layout;
