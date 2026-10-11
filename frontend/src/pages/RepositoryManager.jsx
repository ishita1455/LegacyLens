import { useState } from 'react';
import { FiUpload, FiFolder, FiCheckCircle, FiX, FiDownload, FiGithub } from 'react-icons/fi';
import { indexRepository, getIndexingStatus, cloneGitHubRepository } from '../services/api';
import './RepositoryManager.css';

const RepositoryManager = () => {
  // Existing manual upload state
  const [repositoryPath, setRepositoryPath] = useState('');
  const [repositoryId, setRepositoryId] = useState('');
  const [isIndexing, setIsIndexing] = useState(false);
  const [indexingResult, setIndexingResult] = useState(null);
  const [error, setError] = useState(null);

  // GitHub clone state
  const [activeTab, setActiveTab] = useState('manual'); // 'manual' | 'github'
  const [githubUrl, setGithubUrl] = useState('');
  const [cloneDestination, setCloneDestination] = useState('');
  const [cloneBranch, setCloneBranch] = useState('');
  const [isCloning, setIsCloning] = useState(false);
  const [cloneResult, setCloneResult] = useState(null);

  const handleIndex = async () => {
    if (!repositoryPath || !repositoryId) {
      setError('Please provide both repository path and ID');
      return;
    }

    setIsIndexing(true);
    setError(null);
    setIndexingResult(null);

    try {
      const result = await indexRepository(repositoryId, repositoryPath);
      setIndexingResult(result);
    } catch (err) {
      setError(err.response?.data?.detail || 'Failed to index repository');
    } finally {
      setIsIndexing(false);
    }
  };

  const handleCheckStatus = async () => {
    if (!repositoryId) {
      setError('Please provide repository ID');
      return;
    }

    try {
      const status = await getIndexingStatus(repositoryId);
      setIndexingResult(status);
      setError(null);
    } catch (err) {
      setError(err.response?.data?.detail || 'Failed to get status');
    }
  };

  const handleClone = async () => {
    if (!githubUrl || !cloneDestination) {
      setError('Please provide both GitHub URL and destination path');
      return;
    }

    setIsCloning(true);
    setError(null);
    setCloneResult(null);

    try {
      const result = await cloneGitHubRepository(
        githubUrl,
        cloneDestination,
        repositoryId || null,
        cloneBranch || null
      );
      setCloneResult(result);
      
      // Optionally trigger indexing after successful clone
      if (window.confirm('Repository cloned successfully! Would you like to index it now?')) {
        setRepositoryPath(result.local_path);
        setRepositoryId(result.repository_id);
        setActiveTab('manual');
        // Trigger indexing
        setTimeout(() => handleIndex(), 100);
      }
    } catch (err) {
      const errorData = err.response?.data;
      if (errorData && typeof errorData === 'object') {
        let errorMessage = errorData.detail || errorData.error_type || 'Failed to clone repository';
        if (errorData.suggestion) {
          errorMessage += `\n\nSuggestion: ${errorData.suggestion}`;
        }
        setError(errorMessage);
      } else {
        setError('Failed to clone repository');
      }
    } finally {
      setIsCloning(false);
    }
  };

  const downloadCSV = (type) => {
    const url = `http://localhost:8000/export/${type}/csv${repositoryId ? `?repository_id=${repositoryId}` : ''}`;
    window.open(url, '_blank');
  };

  return (
    <div className="repository-manager">
      <h1 className="page-title">Repository Manager</h1>

      {/* Tab selector */}
      <div className="tab-selector">
        <button 
          className={`tab-button ${activeTab === 'manual' ? 'active' : ''}`}
          onClick={() => setActiveTab('manual')}
        >
          <FiFolder size={16} />
          Manual Path
        </button>
        <button 
          className={`tab-button ${activeTab === 'github' ? 'active' : ''}`}
          onClick={() => setActiveTab('github')}
        >
          <FiGithub size={16} />
          Clone from GitHub
        </button>
      </div>

      {/* Manual upload section */}
      {activeTab === 'manual' && (
        <div className="upload-section card">
          <h2 className="section-title">
            <FiFolder className="section-icon" />
            Upload & Index Repository
          </h2>

          <div className="form-group">
            <label>Repository ID</label>
            <input
              type="text"
              className="form-input"
              placeholder="e.g., my_project_repo"
              value={repositoryId}
              onChange={(e) => setRepositoryId(e.target.value)}
            />
            <small>Unique identifier for this repository</small>
          </div>

          <div className="form-group">
            <label>Repository Path (Absolute)</label>
            <input
              type="text"
              className="form-input"
              placeholder="C:\projects\SketchFill or /projects/SketchFill"
              value={repositoryPath}
              onChange={(e) => setRepositoryPath(e.target.value)}
            />
            <small>Use Windows path (C:\projects\YourRepo) or Unix path (/projects/YourRepo)</small>
          </div>

          <div className="button-group">
            <button 
              className="btn btn-success" 
              onClick={handleIndex}
              disabled={isIndexing}
            >
              {isIndexing ? (
                <>
                  <div className="spinner"></div>
                  Indexing...
                </>
              ) : (
                <>
                  <FiUpload size={16} />
                  Index Repository
                </>
              )}
            </button>

            <button 
              className="btn btn-secondary" 
              onClick={handleCheckStatus}
              disabled={!repositoryId}
            >
              Check Status
            </button>
          </div>

          {error && (
            <div className="alert alert-error">
              <FiX size={20} />
              <pre style={{ whiteSpace: 'pre-wrap', margin: 0 }}>{error}</pre>
            </div>
          )}

          {indexingResult && (
            <div className="alert alert-success">
              <FiCheckCircle size={20} />
              <div className="result-details">
                <h3>Indexing Complete!</h3>
                <div className="stats-grid-small">
                  <div className="stat-item">
                    <span className="stat-label">Files Processed</span>
                    <span className="stat-value">{indexingResult.statistics?.files_processed || 0}</span>
                  </div>
                  <div className="stat-item">
                    <span className="stat-label">Chunks Created</span>
                    <span className="stat-value">{indexingResult.statistics?.chunks_created || 0}</span>
                  </div>
                  <div className="stat-item">
                    <span className="stat-label">Chunks Indexed</span>
                    <span className="stat-value">{indexingResult.statistics?.chunks_indexed || 0}</span>
                  </div>
                  <div className="stat-item">
                    <span className="stat-label">Status</span>
                    <span className={`status-badge ${indexingResult.statistics?.status}`}>
                      {indexingResult.statistics?.status}
                    </span>
                  </div>
                </div>
                {indexingResult.statistics?.errors && indexingResult.statistics.errors.length > 0 && (
                  <div className="errors-section">
                    <h4>Errors:</h4>
                    <ul>
                      {indexingResult.statistics.errors.map((err, idx) => (
                        <li key={idx}>{err}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      )}

      {/* GitHub clone section */}
      {activeTab === 'github' && (
        <div className="upload-section card">
          <h2 className="section-title">
            <FiGithub className="section-icon" />
            Clone from GitHub
          </h2>

          <div className="form-group">
            <label>GitHub Repository URL</label>
            <input
              type="text"
              className="form-input"
              placeholder="https://github.com/user/repo or git@github.com:user/repo.git"
              value={githubUrl}
              onChange={(e) => setGithubUrl(e.target.value)}
            />
            <small>Supports both HTTPS and SSH URLs for public repositories</small>
          </div>

          <div className="form-group">
            <label>Destination Path</label>
            <input
              type="text"
              className="form-input"
              placeholder="C:\projects\my-repo"
              value={cloneDestination}
              onChange={(e) => setCloneDestination(e.target.value)}
            />
            <small>Where to clone the repository (must be under C:\projects\)</small>
          </div>

          <div className="form-group">
            <label>Repository ID (Optional)</label>
            <input
              type="text"
              className="form-input"
              placeholder="Auto-generated from URL if not provided"
              value={repositoryId}
              onChange={(e) => setRepositoryId(e.target.value)}
            />
            <small>Unique identifier for this repository</small>
          </div>

          <div className="form-group">
            <label>Branch (Optional)</label>
            <input
              type="text"
              className="form-input"
              placeholder="main"
              value={cloneBranch}
              onChange={(e) => setCloneBranch(e.target.value)}
            />
            <small>Leave empty to use the default branch</small>
          </div>

          <div className="button-group">
            <button 
              className="btn btn-success" 
              onClick={handleClone}
              disabled={isCloning}
            >
              {isCloning ? (
                <>
                  <div className="spinner"></div>
                  Cloning...
                </>
              ) : (
                <>
                  <FiGithub size={16} />
                  Clone Repository
                </>
              )}
            </button>
          </div>

          {error && (
            <div className="alert alert-error">
              <FiX size={20} />
              <pre style={{ whiteSpace: 'pre-wrap', margin: 0 }}>{error}</pre>
            </div>
          )}

          {cloneResult && (
            <div className="alert alert-success">
              <FiCheckCircle size={20} />
              <div className="result-details">
                <h3>Repository Cloned Successfully!</h3>
                <div className="stats-grid-small">
                  <div className="stat-item">
                    <span className="stat-label">Repository ID</span>
                    <span className="stat-value">{cloneResult.repository_id}</span>
                  </div>
                  <div className="stat-item">
                    <span className="stat-label">Local Path</span>
                    <span className="stat-value">{cloneResult.local_path}</span>
                  </div>
                  <div className="stat-item">
                    <span className="stat-label">Files Found</span>
                    <span className="stat-value">{cloneResult.files_found}</span>
                  </div>
                </div>
                <p className="success-message">
                  You can now index this repository using the "Manual Path" tab.
                </p>
              </div>
            </div>
          )}
        </div>
      )}

      <div className="export-section card">
        <h2 className="section-title">
          <FiDownload className="section-icon" />
          Export Data
        </h2>
        
        <p className="section-description">
          Export analyzed data for external processing or reporting
        </p>

        <div className="export-buttons">
          <button 
            className="btn btn-primary"
            onClick={() => downloadCSV('dependencies')}
          >
            <FiDownload size={16} />
            Export Dependencies (CSV)
          </button>

          <button 
            className="btn btn-primary"
            onClick={() => downloadCSV('complexity')}
          >
            <FiDownload size={16} />
            Export Complexity Metrics (CSV)
          </button>
        </div>
      </div>

      <div className="help-section card">
        <h3>ℹ️ How to Use</h3>
        <ol>
          <li><strong>Manual Path:</strong> Index an existing local repository</li>
          <li><strong>Clone from GitHub:</strong> Automatically clone a public GitHub repository</li>
          <li>Enter a unique <strong>Repository ID</strong> and provide the path or URL</li>
          <li>Click <strong>Index Repository</strong> or <strong>Clone Repository</strong></li>
          <li>Wait for the operation to complete</li>
          <li>Use the other pages to explore the indexed code!</li>
        </ol>

        <div className="tip-box">
          <strong>💡 Tip:</strong> GitHub clone automatically detects repository name and suggests an ID
        </div>
      </div>
    </div>
  );
};

export default RepositoryManager;
