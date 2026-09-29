import { useState, useEffect } from 'react';
import { listRepositories } from '../services/api';
import './RepositorySelector.css';

const RepositorySelector = ({ value, onChange, label = "Select Repository" }) => {
  const [repositories, setRepositories] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    loadRepositories();
  }, []);

  const loadRepositories = async () => {
    try {
      setLoading(true);
      const repos = await listRepositories();
      setRepositories(repos);
      
      // Auto-select first repository if none selected
      if (!value && repos.length > 0) {
        onChange(repos[0].id);
      }
    } catch (err) {
      setError('Failed to load repositories');
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  if (loading) {
    return <div className="repo-selector loading">Loading repositories...</div>;
  }

  if (error) {
    return <div className="repo-selector error">{error}</div>;
  }

  if (repositories.length === 0) {
    return (
      <div className="repo-selector empty">
        No repositories indexed yet. Go to Repository Manager to add one.
      </div>
    );
  }

  return (
    <div className="repo-selector">
      <label>{label}</label>
      <select 
        value={value || ''} 
        onChange={(e) => onChange(e.target.value)}
        className="repo-select"
      >
        <option value="">All Repositories</option>
        {repositories.map((repo) => (
          <option key={repo.id} value={repo.id}>
            {repo.name || repo.id}
          </option>
        ))}
      </select>
    </div>
  );
};

export default RepositorySelector;
