import { useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  FiFolder,
  FiPlus,
  FiTrash2,
  FiRefreshCw,
  FiArrowRight,
  FiArrowDown,
  FiGitBranch,
  FiGithub,
  FiLayers,
  FiDatabase,
  FiCpu,
  FiSearch,
  FiShield,
  FiZap,
  FiCode,
  FiCheckCircle,
  FiAlertCircle,
} from 'react-icons/fi';
import { useRepository } from '../contexts/RepositoryContext';
import { reindexRepository, deleteRepository, cloneGitHubRepository, openIndexingStream } from '../services/api';
import IndexingProgressPanel from '../components/IndexingProgressPanel';
import ThemeToggle from '../components/ThemeToggle';
import './HomePage.css';

const HomePage = () => {
  const navigate = useNavigate();
  const {
    repositories,
    loading,
    error,
    refreshRepositories,
    setSelectedRepositoryId,
    selectedRepositoryId,
  } = useRepository();

  const reposSectionRef = useRef(null);
  const addSectionRef = useRef(null);

  // Tab state
  const [activeTab, setActiveTab] = useState('manual');

  // Manual add form
  const [newRepoId, setNewRepoId] = useState('');
  const [newRepoPath, setNewRepoPath] = useState('');
  const [isIndexing, setIsIndexing] = useState(false);
  const [indexError, setIndexError] = useState(null);

  // GitHub clone form
  const [githubUrl, setGithubUrl] = useState('');
  const [cloneDestination, setCloneDestination] = useState('');
  const [cloneBranch, setCloneBranch] = useState('');
  const [cloneRepoId, setCloneRepoId] = useState('');
  const [isCloning, setIsCloning] = useState(false);
  const [cloneError, setCloneError] = useState(null);

  // Progress tracking
  const [progressEvents, setProgressEvents] = useState([]);
  const [isPaused, setIsPaused] = useState(false);
  const [streamRef, setStreamRef] = useState(null);

  // Re-index/delete states
  const [actionLoading, setActionLoading] = useState({});

  const scrollTo = (ref) => {
    ref.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  const handleSelectRepo = (repoId) => {
    setSelectedRepositoryId(repoId);
    navigate('/dashboard');
  };

  const handleAddRepository = () => {
    if (!newRepoId.trim() || !newRepoPath.trim()) {
      setIndexError('Please provide both repository ID and path');
      return;
    }

    setIsIndexing(true);
    setIndexError(null);
    setProgressEvents([]);
    setIsPaused(false);

    const es = openIndexingStream(
      newRepoId,
      newRepoPath,
      (event) => {
        setProgressEvents((prev) => [...prev, event]);
        if (event.stage === 'complete') {
          setIsIndexing(false);
          refreshRepositories();
        }
        if (event.stage === 'error') {
          setIsIndexing(false);
        }
        if (event.is_warning && event.stage === 'scanning') {
          setIsPaused(true);
        }
      },
      (errMsg) => {
        setIndexError(errMsg);
        setIsIndexing(false);
      }
    );
    setStreamRef(es);
  };

  const handleCloneAndIndex = async () => {
    if (!githubUrl.trim() || !cloneDestination.trim()) {
      setCloneError('Please provide both GitHub URL and destination path');
      return;
    }

    setIsCloning(true);
    setCloneError(null);

    try {
      const result = await cloneGitHubRepository(
        githubUrl,
        cloneDestination,
        cloneRepoId || null,
        cloneBranch || null
      );

      // After successful clone, start indexing with progress
      setIsCloning(false);
      setIsIndexing(true);
      setProgressEvents([]);
      setIsPaused(false);

      const es = openIndexingStream(
        result.repository_id,
        result.local_path,
        (event) => {
          setProgressEvents((prev) => [...prev, event]);
          if (event.stage === 'complete') {
            setIsIndexing(false);
            setGithubUrl('');
            setCloneDestination('');
            setCloneBranch('');
            setCloneRepoId('');
            refreshRepositories();
          }
          if (event.stage === 'error') {
            setIsIndexing(false);
          }
          if (event.is_warning && event.stage === 'scanning') {
            setIsPaused(true);
          }
        },
        (errMsg) => {
          setIndexError(errMsg);
          setIsIndexing(false);
        }
      );
      setStreamRef(es);
    } catch (err) {
      const errorData = err.response?.data;
      if (errorData && typeof errorData === 'object') {
        let errorMessage = errorData.detail || errorData.error_type || 'Failed to clone repository';
        if (errorData.suggestion) {
          errorMessage += ` - ${errorData.suggestion}`;
        }
        setCloneError(errorMessage);
      } else {
        setCloneError('Failed to clone repository');
      }
      setIsCloning(false);
    }
  };

  const handleProceed = () => {
    setIsPaused(false);
  };

  const handleCancel = () => {
    streamRef?.close();
    setIsIndexing(false);
    setIsCloning(false);
    setProgressEvents([]);
    setIsPaused(false);
  };

  const handleReindex = async (repoId, repoName) => {
    const path = prompt(
      `Enter the absolute path for "${repoName}":\n\nExamples:\n  Windows: C:\\projects\\${repoName}\n  Unix: /projects/${repoName}`,
      `C:\\projects\\${repoName}`
    );

    if (!path) return;

    setActionLoading((prev) => ({ ...prev, [`reindex_${repoId}`]: true }));

    try {
      const result = await reindexRepository(repoId, path);
      alert(
        `Successfully re-indexed "${repoName}"!\n\nFiles: ${
          result.statistics?.files_processed || 0
        }\nChunks: ${result.statistics?.chunks_created || 0}`
      );
      await refreshRepositories();
    } catch (err) {
      alert(`Re-indexing failed:\n\n${err.response?.data?.detail || err.message}`);
    } finally {
      setActionLoading((prev) => ({ ...prev, [`reindex_${repoId}`]: false }));
    }
  };

  const handleDelete = async (repoId, repoName) => {
    const confirmed = window.confirm(
      `Delete Repository?\n\nThis will permanently delete:\n  - Repository: ${repoName}\n  - All Neo4j graph data\n  - All Qdrant vector embeddings\n\nThis action cannot be undone!\n\nAre you sure?`
    );

    if (!confirmed) return;

    setActionLoading((prev) => ({ ...prev, [`delete_${repoId}`]: true }));

    try {
      await deleteRepository(repoId);
      alert(`Repository "${repoName}" deleted successfully!`);
      await refreshRepositories();
    } catch (err) {
      alert(`Deletion failed:\n\n${err.response?.data?.detail || err.message}`);
    } finally {
      setActionLoading((prev) => ({ ...prev, [`delete_${repoId}`]: false }));
    }
  };

  return (
    <div className="homepage">
      <header className="home-nav glass">
        <Link to="/" className="brand" aria-label="LegacyLens home">
          <span className="brand-mark">
            <FiLayers size={20} />
          </span>
          <span className="brand-copy">
            <span className="brand-name">LegacyLens</span>
            <span className="brand-sub">Code intelligence</span>
          </span>
        </Link>

        <div className="home-nav-right">
          <span className="home-nav-status">
            <span className="status-dot" aria-hidden="true" />
            Grounded workspace
          </span>
          {selectedRepositoryId ? (
            <Link to="/dashboard" className="btn btn-secondary btn-sm">
              Open workspace
              <FiArrowRight size={15} />
            </Link>
          ) : (
            <span className="count-pill" aria-label={`${repositories.length} repositories indexed`}>
              {repositories.length}
            </span>
          )}
          <ThemeToggle />
        </div>
      </header>

      <main className="home-main">
        <section className="hero" aria-labelledby="hero-title">
          <div className="hero-copy">
            <span className="eyebrow reveal">
              <FiZap size={13} />
              AI-powered code intelligence
            </span>
            <h1 id="hero-title" className="hero-title reveal reveal-delay-1">
              See through{' '}
              <br />
              <span className="hero-emphasis">legacy code.</span>
            </h1>
            <p className="hero-lede reveal reveal-delay-2">
              Trace dependencies, understand change impact, and ask questions about any codebase —
              grounded in a live knowledge graph, not guesswork.
            </p>

            <div className="hero-actions reveal reveal-delay-2">
              <button
                type="button"
                className="btn btn-primary btn-lg"
                onClick={() => scrollTo(addSectionRef)}
              >
                <FiPlus size={18} />
                Add repository
              </button>
              <button
                type="button"
                className="btn btn-secondary btn-lg"
                onClick={() => scrollTo(reposSectionRef)}
              >
                Browse repositories
                <FiArrowDown size={17} />
              </button>
            </div>

            <dl className="hero-metrics reveal reveal-delay-3">
              <div className="hero-metric">
                <dt>
                  <FiFolder size={15} />
                  Workspaces
                </dt>
                <dd>{loading ? '—' : repositories.length}</dd>
              </div>
              <div className="hero-metric">
                <dt>
                  <FiCode size={15} />
                  Languages
                </dt>
                <dd>Python &amp; Java</dd>
              </div>
              <div className="hero-metric">
                <dt>
                  <FiShield size={15} />
                  Processing
                </dt>
                <dd>Local-first</dd>
              </div>
            </dl>
          </div>

          <div className="hero-visual glass reveal reveal-delay-2" aria-hidden="true">
            <div className="visual-bar">
              <span className="visual-dots">
                <i />
                <i />
                <i />
              </span>
              <span className="visual-title">knowledge_graph</span>
              <span className="visual-live">
                <span className="status-dot" />
                Live
              </span>
            </div>

            <div className="visual-canvas">
              <svg viewBox="0 0 520 300" fill="none" className="visual-lines">
                <defs>
                  <linearGradient id="lens-line" x1="60" y1="40" x2="470" y2="270" gradientUnits="userSpaceOnUse">
                    <stop stopColor="#ea2804" stopOpacity="0.55" />
                    <stop offset="1" stopColor="#ff6a3d" stopOpacity="0.12" />
                  </linearGradient>
                </defs>
                <path d="M96 74L246 144L408 82" stroke="url(#lens-line)" strokeWidth="1.5" />
                <path d="M96 74L164 226L318 238L408 82" stroke="url(#lens-line)" strokeWidth="1.5" />
                <path d="M246 144L318 238" stroke="url(#lens-line)" strokeWidth="1.5" />
                <path d="M246 144L408 82" stroke="url(#lens-line)" strokeWidth="1.5" strokeDasharray="4 5" />
                <path d="M164 226L96 74" stroke="url(#lens-line)" strokeWidth="1.5" strokeDasharray="4 5" />
                <circle cx="96" cy="74" r="17" fill="#ea2804" fillOpacity="0.16" stroke="#ea2804" strokeOpacity="0.55" />
                <circle cx="246" cy="144" r="22" fill="#ff6a3d" fillOpacity="0.15" stroke="#ff6a3d" strokeOpacity="0.5" />
                <circle cx="408" cy="82" r="15" className="visual-node-neutral" fill="#1e1b18" fillOpacity="0.08" stroke="#1e1b18" strokeOpacity="0.3" />
                <circle cx="164" cy="226" r="14" fill="#2b9a66" fillOpacity="0.14" stroke="#2b9a66" strokeOpacity="0.45" />
                <circle cx="318" cy="238" r="18" fill="#f4a8a0" fillOpacity="0.28" stroke="#e58a7f" strokeOpacity="0.45" />
                <circle cx="96" cy="74" r="5" fill="#ea2804" />
                <circle cx="246" cy="144" r="6" fill="#ff6a3d" />
                <circle cx="408" cy="82" r="4.5" className="visual-node-neutral" fill="#1e1b18" />
                <circle cx="164" cy="226" r="4.5" fill="#2b9a66" />
                <circle cx="318" cy="238" r="5" fill="#e58a7f" />
              </svg>

              <span className="visual-node node-auth">
                <FiCode size={11} />
                auth_service.py
              </span>
              <span className="visual-node node-graph">parse_ast()</span>
              <span className="visual-node node-vector">vector_index</span>
              <span className="visual-node node-api">api/routes.ts</span>
              <span className="visual-node node-query">query</span>
            </div>

            <div className="visual-flow">
              <span>
                <FiDatabase size={14} />
                Index
              </span>
              <FiArrowRight size={13} className="visual-arrow" />
              <span>
                <FiGitBranch size={14} />
                Graph
              </span>
              <FiArrowRight size={13} className="visual-arrow" />
              <span>
                <FiSearch size={14} />
                Ask
              </span>
              <span className="visual-flow-status">
                <FiCheckCircle size={13} />
                Grounded
              </span>
            </div>
          </div>
        </section>

        <div className="workspace" id="workspace">
          <section
            className="workspace-panel glass reveal"
            id="repositories"
            ref={reposSectionRef}
            aria-labelledby="repositories-title"
          >
            <div className="panel-head">
              <div className="panel-head-copy">
                <span className="panel-kicker">Your workspace</span>
                <h2 className="panel-title" id="repositories-title">
                  Repositories
                </h2>
                <p className="panel-subtitle">
                  Choose an indexed codebase to open its overview, graph, and AI tools.
                </p>
              </div>
              <span className="count-pill" aria-label={`${repositories.length} repositories`}>
                {repositories.length}
              </span>
            </div>

            {loading && (
              <div className="repo-skeletons" aria-label="Loading repositories">
                <div className="repo-skeleton" />
                <div className="repo-skeleton" />
              </div>
            )}

            {error && (
              <div className="alert alert-warning" role="status">
                <FiAlertCircle size={18} />
                <span>{error}</span>
              </div>
            )}

            {!loading && !error && repositories.length === 0 && (
              <div className="data-empty">
                <FiFolder size={30} />
                <strong>No repositories yet</strong>
                <span>Add a local path or clone a GitHub repository to get started.</span>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => scrollTo(addSectionRef)}
                >
                  <FiPlus size={15} />
                  Add your first repository
                </button>
              </div>
            )}

            {!loading && repositories.length > 0 && (
              <div className="repo-list">
                {repositories.map((repo) => (
                  <article key={repo.id} className="repo-card">
                    <div className="repo-icon">
                      <FiFolder size={19} />
                    </div>

                    <div className="repo-info">
                      <h3 className="repo-name">{repo.name || repo.id}</h3>
                      <code className="repo-id">{repo.id}</code>
                    </div>

                    <div className="repo-actions">
                      <button
                        type="button"
                        className="btn btn-primary btn-sm repo-open"
                        onClick={() => handleSelectRepo(repo.id)}
                        title="Select this repository"
                      >
                        Open
                        <FiArrowRight size={15} />
                      </button>

                      <button
                        type="button"
                        className="icon-btn"
                        onClick={() => handleReindex(repo.id, repo.name || repo.id)}
                        disabled={actionLoading[`reindex_${repo.id}`]}
                        title="Re-index this repository"
                        aria-label={`Re-index ${repo.name || repo.id}`}
                      >
                        <FiRefreshCw
                          size={16}
                          className={actionLoading[`reindex_${repo.id}`] ? 'spinning' : ''}
                        />
                      </button>

                      <button
                        type="button"
                        className="icon-btn danger"
                        onClick={() => handleDelete(repo.id, repo.name || repo.id)}
                        disabled={actionLoading[`delete_${repo.id}`]}
                        title="Delete this repository"
                        aria-label={`Delete ${repo.name || repo.id}`}
                      >
                        <FiTrash2 size={16} />
                      </button>
                    </div>
                  </article>
                ))}
              </div>
            )}
          </section>

          <section
            className="workspace-panel glass reveal reveal-delay-1"
            id="add-repository"
            ref={addSectionRef}
            aria-labelledby="add-repository-title"
          >
            <div className="panel-head">
              <div className="panel-head-copy">
                <span className="panel-kicker">New workspace</span>
                <h2 className="panel-title" id="add-repository-title">
                  Add repository
                </h2>
                <p className="panel-subtitle">
                  Point LegacyLens at a local codebase or clone one from GitHub.
                </p>
              </div>
              <span className="panel-head-icon">
                <FiCpu size={19} />
              </span>
            </div>

            <div className="tab-selector" role="tablist" aria-label="Repository source">
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === 'manual'}
                className={`tab-button ${activeTab === 'manual' ? 'active' : ''}`}
                onClick={() => setActiveTab('manual')}
                disabled={isIndexing || isCloning}
              >
                <FiFolder size={15} />
                Manual path
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === 'github'}
                className={`tab-button ${activeTab === 'github' ? 'active' : ''}`}
                onClick={() => setActiveTab('github')}
                disabled={isIndexing || isCloning}
              >
                <FiGithub size={15} />
                Clone from GitHub
              </button>
            </div>

            {activeTab === 'manual' && (
              <div className="add-repo-form" role="tabpanel">
                <div className="form-group">
                  <label htmlFor="repoId">Repository ID</label>
                  <input
                    id="repoId"
                    type="text"
                    className="form-input"
                    placeholder="e.g. my_legacy_app"
                    value={newRepoId}
                    onChange={(e) => setNewRepoId(e.target.value)}
                    disabled={isIndexing}
                  />
                  <small>A unique identifier for this repository</small>
                </div>

                <div className="form-group">
                  <label htmlFor="repoPath">Absolute path</label>
                  <input
                    id="repoPath"
                    type="text"
                    className="form-input"
                    placeholder="C:\projects\my_legacy_app or /projects/my_legacy_app"
                    value={newRepoPath}
                    onChange={(e) => setNewRepoPath(e.target.value)}
                    disabled={isIndexing}
                  />
                  <small>Windows: C:\projects\YourRepo · Unix: /projects/YourRepo</small>
                </div>

                {indexError && (
                  <div className="alert alert-error" role="alert">
                    <FiAlertCircle size={18} />
                    <span>{indexError}</span>
                  </div>
                )}

                {progressEvents.length > 0 && (
                  <IndexingProgressPanel
                    events={progressEvents}
                    onProceed={handleProceed}
                    onCancel={handleCancel}
                    isPaused={isPaused}
                  />
                )}

                {!isIndexing && progressEvents.length === 0 && (
                  <button
                    type="button"
                    className="btn btn-primary btn-lg btn-block"
                    onClick={handleAddRepository}
                    disabled={isIndexing || !newRepoId.trim() || !newRepoPath.trim()}
                  >
                    <FiPlus size={18} />
                    Index &amp; add repository
                  </button>
                )}
              </div>
            )}

            {activeTab === 'github' && (
              <div className="add-repo-form" role="tabpanel">
                <div className="form-group">
                  <label htmlFor="githubUrl">GitHub repository URL</label>
                  <input
                    id="githubUrl"
                    type="text"
                    className="form-input"
                    placeholder="https://github.com/user/repo"
                    value={githubUrl}
                    onChange={(e) => setGithubUrl(e.target.value)}
                    disabled={isCloning || isIndexing}
                  />
                  <small>HTTPS and SSH URLs are supported for public repositories</small>
                </div>

                <div className="form-group">
                  <label htmlFor="cloneDestination">Destination path</label>
                  <input
                    id="cloneDestination"
                    type="text"
                    className="form-input"
                    placeholder="C:\projects\my-repo"
                    value={cloneDestination}
                    onChange={(e) => setCloneDestination(e.target.value)}
                    disabled={isCloning || isIndexing}
                  />
                  <small>Where to clone the repository (must be under C:\projects\)</small>
                </div>

                <div className="form-grid">
                  <div className="form-group">
                    <label htmlFor="cloneRepoId">Repository ID</label>
                    <input
                      id="cloneRepoId"
                      type="text"
                      className="form-input"
                      placeholder="Optional"
                      value={cloneRepoId}
                      onChange={(e) => setCloneRepoId(e.target.value)}
                      disabled={isCloning || isIndexing}
                    />
                    <small>Auto-generated from the URL when empty</small>
                  </div>

                  <div className="form-group">
                    <label htmlFor="cloneBranch">Branch</label>
                    <input
                      id="cloneBranch"
                      type="text"
                      className="form-input"
                      placeholder="main"
                      value={cloneBranch}
                      onChange={(e) => setCloneBranch(e.target.value)}
                      disabled={isCloning || isIndexing}
                    />
                    <small>Leave empty for the default branch</small>
                  </div>
                </div>

                {cloneError && (
                  <div className="alert alert-error" role="alert">
                    <FiAlertCircle size={18} />
                    <span>{cloneError}</span>
                  </div>
                )}

                {progressEvents.length > 0 && (
                  <IndexingProgressPanel
                    events={progressEvents}
                    onProceed={handleProceed}
                    onCancel={handleCancel}
                    isPaused={isPaused}
                  />
                )}

                {!isCloning && !isIndexing && progressEvents.length === 0 && (
                  <button
                    type="button"
                    className="btn btn-primary btn-lg btn-block"
                    onClick={handleCloneAndIndex}
                    disabled={isCloning || isIndexing || !githubUrl.trim() || !cloneDestination.trim()}
                  >
                    <FiGithub size={18} />
                    Clone &amp; index repository
                  </button>
                )}

                {isCloning && (
                  <div className="alert alert-info" role="status">
                    <span className="spinner spinner-dark" aria-hidden="true" />
                    <span>Cloning repository from GitHub…</span>
                  </div>
                )}
              </div>
            )}

            <div className="form-footnote">
              <FiShield size={14} />
              <span>Python and Java sources · indexed locally</span>
            </div>
          </section>
        </div>

        <footer className="home-footer">
          <span className="home-footer-brand">
            <FiLayers size={15} />
            LegacyLens
          </span>
          <span>Grounded code intelligence for systems that refuse to retire.</span>
        </footer>
      </main>
    </div>
  );
};

export default HomePage;
