import { useEffect, useState } from 'react';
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
  FiHome,
  FiMenu,
  FiX,
  FiDatabase,
} from 'react-icons/fi';
import { useRepository } from '../contexts/RepositoryContext';
import ThemeToggle from './ThemeToggle';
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
    refreshRepositories,
  } = useRepository();
  const [reindexing, setReindexing] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);

  const isHome = location.pathname === '/';
  const showSidebar = !!selectedRepositoryId && !isHome;
  const selectedRepo = repositories.find((r) => r.id === selectedRepositoryId);

  useEffect(() => {
    setMenuOpen(false);
  }, [location.pathname]);

  useEffect(() => {
    if (!menuOpen) return undefined;
    const handleKeyDown = (event) => {
      if (event.key === 'Escape') setMenuOpen(false);
    };
    document.addEventListener('keydown', handleKeyDown);
    return () => document.removeEventListener('keydown', handleKeyDown);
  }, [menuOpen]);

  const handleReindex = async () => {
    if (!selectedRepositoryId || reindexing) return;

    const repo = repositories.find((r) => r.id === selectedRepositoryId);
    if (!repo) return;

    const repositoryPath = prompt(
      `Enter the repository path for "${repo.name || repo.id}":\n\n` +
        `Examples:\n` +
        `  Windows: C:\\projects\\SketchFill\n` +
        `  Unix:    /projects/SketchFill`,
      `C:\\projects\\${repo.id}`
    );

    if (!repositoryPath) return;

    setReindexing(true);

    try {
      const result = await reindexRepository(repo.id, repositoryPath);
      alert(
        `✅ Successfully re-indexed ${repo.name || repo.id}!\n\n${result.message}\n\nFiles: ${
          result.statistics?.files_processed || 0
        }\nChunks: ${result.statistics?.chunks_created || 0}`
      );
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

    const repo = repositories.find((r) => r.id === selectedRepositoryId);
    if (!repo) return;

    const confirmed = confirm(
      `⚠️ Delete Repository?\n\n` +
        `This will permanently delete:\n` +
        `  • Repository: ${repo.name || repo.id}\n` +
        `  • All Neo4j graph data\n` +
        `  • All Qdrant vector embeddings\n\n` +
        `This action cannot be undone!\n\n` +
        `Type the repository name to confirm:`
    );

    if (!confirmed) return;

    setDeleting(true);

    try {
      await deleteRepository(repo.id);
      alert(`✅ Repository "${repo.name || repo.id}" deleted successfully!`);
      setSelectedRepositoryId(null);
      refreshRepositories();
    } catch (err) {
      const errorMsg = err.response?.data?.detail || err.message || 'Deletion failed';
      alert(`❌ Deletion failed:\n\n${errorMsg}`);
    } finally {
      setDeleting(false);
    }
  };

  const navItems = selectedRepositoryId
    ? [
        { path: '/dashboard', icon: FiGrid, label: 'Overview' },
        { path: '/code-explorer', icon: FiCode, label: 'Code Explorer' },
        { path: '/knowledge-graph', icon: FiGitBranch, label: 'Knowledge Graph' },
        { path: '/complexity', icon: FiActivity, label: 'Complexity Map' },
        { path: '/semantic-search', icon: FiSearch, label: 'Semantic Search' },
        { path: '/impact-analysis', icon: FiGitMerge, label: 'Impact Analysis' },
        { path: '/ai-chat', icon: FiMessageSquare, label: 'AI Chat' },
      ]
    : [];

  return (
    <div className={`app-container ${showSidebar ? 'with-sidebar' : 'no-sidebar'}`}>
      {showSidebar && (
        <>
          <button
            type="button"
            className={`sidebar-scrim ${menuOpen ? 'is-visible' : ''}`}
            onClick={() => setMenuOpen(false)}
            aria-label="Close navigation"
            tabIndex={menuOpen ? 0 : -1}
          />

          <aside
            id="app-sidebar"
            className={`sidebar glass ${menuOpen ? 'is-open' : ''}`}
            aria-label="Primary navigation"
          >
            <div className="sidebar-header">
              <Link to="/" className="brand" aria-label="LegacyLens home">
                <span className="brand-mark">
                  <FiLayers size={20} />
                </span>
                <span className="brand-copy">
                  <span className="brand-name">LegacyLens</span>
                  <span className="brand-sub">Code intelligence</span>
                </span>
              </Link>
              <button
                type="button"
                className="icon-btn sidebar-close"
                onClick={() => setMenuOpen(false)}
                aria-label="Close navigation"
              >
                <FiX size={18} />
              </button>
            </div>

            <div className="sidebar-section-label">Workspace</div>
            <nav className="sidebar-nav" aria-label="Repository tools">
              <Link to="/" className="nav-item">
                <FiHome className="nav-icon" />
                <span className="nav-label">Repositories</span>
              </Link>

              {navItems.map((item) => {
                const Icon = item.icon;
                const active = location.pathname === item.path;
                return (
                  <Link
                    key={item.path}
                    to={item.path}
                    className={`nav-item ${active ? 'active' : ''}`}
                    aria-current={active ? 'page' : undefined}
                  >
                    <Icon className="nav-icon" />
                    <span className="nav-label">{item.label}</span>
                  </Link>
                );
              })}
            </nav>

            <div className="sidebar-footer">
              <div className="sidebar-repo glass-soft">
                <span className="sidebar-repo-label">Active repository</span>
                <strong className="sidebar-repo-name">
                  {selectedRepo?.name || selectedRepo?.id || selectedRepositoryId}
                </strong>
                <span className="sidebar-status">
                  <span className="status-dot" aria-hidden="true" />
                  Connected
                </span>
              </div>
              <div className="sidebar-repo-actions">
                <button
                  type="button"
                  onClick={handleReindex}
                  disabled={reindexing || deleting}
                  className="reindex-button"
                  title="Re-index this repository (clear and rebuild all data)"
                >
                  <FiRefreshCw className={reindexing ? 'spinning' : ''} size={15} />
                  <span>{reindexing ? 'Re-indexing…' : 'Re-index'}</span>
                </button>
                <button
                  type="button"
                  onClick={handleDelete}
                  disabled={reindexing || deleting}
                  className="delete-button"
                  title="Delete this repository and all its data"
                >
                  <FiTrash2 size={15} />
                  <span>{deleting ? 'Deleting…' : 'Delete'}</span>
                </button>
              </div>
              <Link to="/" className="sidebar-switch">
                <FiDatabase size={15} />
                Switch repository
              </Link>
            </div>
          </aside>

          <div className="mobile-bar glass">
            <button
              type="button"
              className="icon-btn mobile-menu-toggle"
              onClick={() => setMenuOpen(true)}
              aria-label="Open navigation"
              aria-expanded={menuOpen}
              aria-controls="app-sidebar"
            >
              <FiMenu size={20} />
            </button>
            <Link to="/" className="mobile-brand">
              <span className="brand-mark brand-mark-sm">
                <FiLayers size={16} />
              </span>
              LegacyLens
            </Link>
            {selectedRepo && (
              <span className="mobile-repo" title={selectedRepo.name || selectedRepo.id}>
                {selectedRepo.name || selectedRepo.id}
              </span>
            )}
            <ThemeToggle />
          </div>
        </>
      )}

      <main className="main-content">
        {showSidebar && (
          <header className="top-header glass">
            <div className="repository-selector-navbar">
              <label htmlFor="repo-select-navbar" className="repo-label">
                Repository
              </label>
              {loading ? (
                <span className="repo-loading">
                  <span className="spinner spinner-dark" aria-hidden="true" />
                  Loading…
                </span>
              ) : error ? (
                <span className="repo-error">{error}</span>
              ) : (
                <>
                  <select
                    id="repo-select-navbar"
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
                    type="button"
                    onClick={handleReindex}
                    disabled={reindexing || deleting}
                    className="reindex-button"
                    title="Re-index this repository (clear and rebuild all data)"
                  >
                    <FiRefreshCw className={reindexing ? 'spinning' : ''} size={15} />
                    <span>{reindexing ? 'Re-indexing…' : 'Re-index'}</span>
                  </button>
                  <button
                    type="button"
                    onClick={handleDelete}
                    disabled={reindexing || deleting}
                    className="delete-button"
                    title="Delete this repository and all its data"
                  >
                    <FiTrash2 size={15} />
                    <span>{deleting ? 'Deleting…' : 'Delete'}</span>
                  </button>
                </>
              )}
            </div>

            <div className="top-header-actions">
              <div className="grounded-badge">
                <span className="grounded-dot" aria-hidden="true" />
                <span>Grounded code intelligence</span>
              </div>
              <ThemeToggle />
            </div>
          </header>
        )}

        <div className={`content-area ${isHome ? 'is-home' : ''}`}>{children}</div>
      </main>
    </div>
  );
};

export default Layout;
