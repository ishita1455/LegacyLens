import { useState } from 'react';
import { FiUpload, FiFolder, FiCheckCircle, FiX, FiDownload } from 'react-icons/fi';
import { indexRepository, getIndexingStatus } from '../services/api';
import './RepositoryManager.css';

const RepositoryManager = () => {
  const [repositoryPath, setRepositoryPath] = useState('');
  const [repositoryId, setRepositoryId] = useState('');
  const [isIndexing, setIsIndexing] = useState(false);
  const [indexingResult, setIndexingResult] = useState(null);
  const [error, setError] = useState(null);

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

  const downloadCSV = (type) => {
    const url = `http://localhost:8000/export/${type}/csv${repositoryId ? `?repository_id=${repositoryId}` : ''}`;
    window.open(url, '_blank');
  };

  return (
    <div className="repository-manager">
      <h1 className="page-title">Repository Manager</h1>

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
          <small>Use Windows path (C:\projects\YourRepo) or Unix path (/projects/YourRepo) - backend handles conversion</small>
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
            <span>{error}</span>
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
          <li>Enter a unique <strong>Repository ID</strong> (e.g., "my_legacy_app")</li>
          <li>Provide the <strong>absolute path</strong> to your repository (e.g., "C:/projects/legacy-app")</li>
          <li>Click <strong>Index Repository</strong> to start the analysis</li>
          <li>Wait for indexing to complete (may take 1-5 minutes depending on size)</li>
          <li>Use the other pages to explore the indexed code!</li>
        </ol>

        <div className="tip-box">
          <strong>💡 Tip:</strong> For testing, create a small sample repository with 5-10 files first
        </div>
      </div>
    </div>
  );
};

export default RepositoryManager;
