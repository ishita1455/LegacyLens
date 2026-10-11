import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { FiFolder, FiPlus, FiTrash2, FiRefreshCw, FiArrowRight, FiGitBranch, FiGithub } from 'react-icons/fi';
import { useRepository } from '../contexts/RepositoryContext';
import { reindexRepository, deleteRepository, cloneGitHubRepository, openIndexingStream } from '../services/api';
import IndexingProgressPanel from '../components/IndexingProgressPanel';
import './HomePage.css';

const HomePage = () => {
  const navigate = useNavigate();
  const { 
    repositories, 
    loading, 
    error, 
    refreshRepositories,
    setSelectedRepositoryId 
  } = useRepository();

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
        setProgressEvents(prev => [...prev, event]);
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
          setProgressEvents(prev => [...prev, event]);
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

    setActionLoading(prev => ({ ...prev, [`reindex_${repoId}`]: true }));

    try {
      const result = await reindexRepository(repoId, path);
      alert(`Successfully re-indexed "${repoName}"!\n\nFiles: ${result.statistics?.files_processed || 0}\nChunks: ${result.statistics?.chunks_created || 0}`);
      await refreshRepositories();
    } catch (err) {
      alert(`Re-indexing failed:\n\n${err.response?.data?.detail || err.message}`);
    } finally {
      setActionLoading(prev => ({ ...prev, [`reindex_${repoId}`]: false }));
    }
  };

  const handleDelete = async (repoId, repoName) => {
    const confirmed = window.confirm(
      `Delete Repository?\n\nThis will permanently delete:\n  - Repository: ${repoName}\n  - All Neo4j graph data\n  - All Qdrant vector embeddings\n\nThis action cannot be undone!\n\nAre you sure?`
    );
    
    if (!confirmed) return;

    setActionLoading(prev => ({ ...prev, [`delete_${repoId}`]: true }));

    try {
      await deleteRepository(repoId);
      alert(`Repository "${repoName}" deleted successfully!`);
      await refreshRepositories();
    } catch (err) {
      alert(`Deletion failed:\n\n${err.response?.data?.detail || err.message}`);
    } finally {
      setActionLoading(prev => ({ ...prev, [`delete_${repoId}`]: false }));
    }
  };

  return (
    <div className="homepage">
      <div className="homepage-header">
        <div className="homepage-logo">
          <FiGitBranch className="logo-icon" size={48} />
          <h1 className="homepage-title">LegacyLens</h1>
        </div>
        <p className="homepage-subtitle">AI-Powered Legacy Code Analysis Platform</p>
      </div>

      <div className="homepage-content">
        {/* Left: Existing Repositories */}
        <div className="homepage-section">
          <div className="section-header">
            <FiFolder className="section-icon" size={24} />
            <h2>Select Existing Repository</h2>
          </div>

          {loading && (
            <div className="loading-message">Loading repositories...</div>
          )}

          {error && (
            <div className="error-message">
              <span>Warning: {error}</span>
            </div>
          )}

          {!loading && !error && repositories.length === 0 && (
            <div className="no-repos-message">
              <p>No repositories indexed yet.</p>
              <p>Add your first repository to get started!</p>
            </div>
          )}

          {!loading && repositories.length > 0 && (
            <div className="repos-list">
              {repositories.map((repo) => (
                <div key={repo.id} className="repo-card">
                  <div className="repo-info">
                    <div className="repo-name">{repo.name || repo.id}</div>
                    <div className="repo-id">ID: {repo.id}</div>
                  </div>
                  
                  <div className="repo-actions">
                    <button
                      className="btn btn-primary btn-sm"
                      onClick={() => handleSelectRepo(repo.id)}
                      title="Select this repository"
                    >
                      <FiArrowRight size={16} />
                      Open
                    </button>
                    
                    <button
                      className="btn btn-secondary btn-sm"
                      onClick={() => handleReindex(repo.id, repo.name || repo.id)}
                      disabled={actionLoading[`reindex_${repo.id}`]}
                      title="Re-index this repository"
                    >
                      <FiRefreshCw 
                        size={16} 
                        className={actionLoading[`reindex_${repo.id}`] ? 'spinning' : ''} 
                      />
                      {actionLoading[`reindex_${repo.id}`] ? 'Re-indexing...' : 'Re-index'}
                    </button>
                    
                    <button
                      className="btn btn-danger btn-sm"
                      onClick={() => handleDelete(repo.id, repo.name || repo.id)}
                      disabled={actionLoading[`delete_${repo.id}`]}
                      title="Delete this repository"
                    >
                      <FiTrash2 size={16} />
                      {actionLoading[`delete_${repo.id}`] ? 'Deleting...' : 'Delete'}
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Right: Add New Repository */}
        <div className="homepage-section">
          <div className="section-header">
            <FiPlus className="section-icon" size={24} />
            <h2>Add New Repository</h2>
          </div>

          {/* Tab selector */}
          <div className="tab-selector">
            <button 
              className={`tab-button ${activeTab === 'manual' ? 'active' : ''}`}
              onClick={() => setActiveTab('manual')}
              disabled={isIndexing || isCloning}
            >
              <FiFolder size={16} />
              Manual Path
            </button>
            <button 
              className={`tab-button ${activeTab === 'github' ? 'active' : ''}`}
              onClick={() => setActiveTab('github')}
              disabled={isIndexing || isCloning}
            >
              <FiGithub size={16} />
              Clone from GitHub
            </button>
          </div>

          {/* Manual add form */}
          {activeTab === 'manual' && (
            <div className="add-repo-form">
              <div className="form-group">
                <label htmlFor="repoId">Repository ID</label>
                <input
                  id="repoId"
                  type="text"
                  className="form-input"
                  placeholder="e.g., my_legacy_app"
                  value={newRepoId}
                  onChange={(e) => setNewRepoId(e.target.value)}
                  disabled={isIndexing}
                />
                <small>A unique identifier for this repository</small>
              </div>

              <div className="form-group">
                <label htmlFor="repoPath">Absolute Path</label>
                <input
                  id="repoPath"
                  type="text"
                  className="form-input"
                  placeholder="C:\projects\my_legacy_app or /projects/my_legacy_app"
                  value={newRepoPath}
                  onChange={(e) => setNewRepoPath(e.target.value)}
                  disabled={isIndexing}
                />
                <small>Windows: C:\projects\YourRepo  -  Unix: /projects/YourRepo</small>
              </div>

              {indexError && (
                <div className="alert alert-error">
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
                  className="btn btn-success btn-lg"
                  onClick={handleAddRepository}
                  disabled={isIndexing || !newRepoId.trim() || !newRepoPath.trim()}
                >
                  <FiPlus size={20} />
                  Index & Add Repository
                </button>
              )}
            </div>
          )}

          {/* GitHub clone form */}
          {activeTab === 'github' && (
            <div className="add-repo-form">
              <div className="form-group">
                <label htmlFor="githubUrl">GitHub Repository URL</label>
                <input
                  id="githubUrl"
                  type="text"
                  className="form-input"
                  placeholder="https://github.com/user/repo or git@github.com:user/repo.git"
                  value={githubUrl}
                  onChange={(e) => setGithubUrl(e.target.value)}
                  disabled={isCloning || isIndexing}
                />
                <small>Supports both HTTPS and SSH URLs for public repositories</small>
              </div>

              <div className="form-group">
                <label htmlFor="cloneDestination">Destination Path</label>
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

              <div className="form-group">
                <label htmlFor="cloneRepoId">Repository ID (Optional)</label>
                <input
                  id="cloneRepoId"
                  type="text"
                  className="form-input"
                  placeholder="Auto-generated from URL if not provided"
                  value={cloneRepoId}
                  onChange={(e) => setCloneRepoId(e.target.value)}
                  disabled={isCloning || isIndexing}
                />
                <small>Unique identifier for this repository</small>
              </div>

              <div className="form-group">
                <label htmlFor="cloneBranch">Branch (Optional)</label>
                <input
                  id="cloneBranch"
                  type="text"
                  className="form-input"
                  placeholder="main"
                  value={cloneBranch}
                  onChange={(e) => setCloneBranch(e.target.value)}
                  disabled={isCloning || isIndexing}
                />
                <small>Leave empty to use the default branch</small>
              </div>

              {cloneError && (
                <div className="alert alert-error">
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
                  className="btn btn-success btn-lg"
                  onClick={handleCloneAndIndex}
                  disabled={isCloning || isIndexing || !githubUrl.trim() || !cloneDestination.trim()}
                >
                  <FiGithub size={20} />
                  Clone & Index Repository
                </button>
              )}

              {isCloning && (
                <div className="alert alert-info">
                  <div className="spinner"></div>
                  <span>Cloning repository from GitHub...</span>
                </div>
              )}
            </div>
          )}

          <div className="help-box">
            <h4>How It Works</h4>
            <ol>
              <li>Choose <strong>Manual Path</strong> for existing local repositories</li>
              <li>Choose <strong>Clone from GitHub</strong> to clone public repos</li>
              <li>Fill in the required fields</li>
              <li>Watch real-time progress as files are scanned, parsed, and indexed</li>
              <li>Select the repository to start exploring!</li>
            </ol>
            
            <div className="tip-box">
              <strong>Tip:</strong> The progress bar shows live updates for each stage: scanning, parsing, embedding, and graph building.
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};

export default HomePage;