import { useState } from 'react';
import { FiSearch } from 'react-icons/fi';
import { useRepository } from '../contexts/RepositoryContext';
import { semanticSearch } from '../services/api';
import './SemanticSearch.css';

const SemanticSearch = () => {
  const { selectedRepositoryId } = useRepository();
  const [query, setQuery] = useState('');
  const [results, setResults] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [searched, setSearched] = useState(false);

  const handleSearch = async () => {
    if (!query.trim()) {
      setError('Please enter a search query');
      return;
    }

    setLoading(true);
    setError(null);
    setSearched(true);

    try {
      const response = await semanticSearch(query, 10, 1, selectedRepositoryId || null);
      setResults(response.results || []);
    } catch (err) {
      setError(err.response?.data?.detail || 'Search failed');
      setResults([]);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="semantic-search-page">
      <h1 className="page-title">Semantic Search</h1>

      <div className="search-container">
        <div className="search-box">
          <FiSearch size={20} className="search-icon" />
          <input
            type="text"
            className="search-input"
            placeholder="Search code semantically: 'functions that validate users', 'payment processing logic'..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyPress={(e) => e.key === 'Enter' && handleSearch()}
          />
          <button 
            className="btn btn-primary" 
            onClick={handleSearch}
            disabled={loading}
          >
            {loading ? 'Searching...' : 'Search'}
          </button>
        </div>
      </div>

      {error && (
        <div className="error-message">
          {error}
        </div>
      )}

      {searched && (
        <div className="search-results">
          <div className="results-header">
            <span className="results-count">{results.length} results found</span>
            <span className="results-info">Ranked by semantic similarity</span>
          </div>

          {results.length === 0 && !loading && (
            <div className="no-results">
              No results found. Try a different query or make sure you have indexed repositories.
            </div>
          )}

          {results.map((result, idx) => (
            <div key={idx} className="result-card">
              <div className="result-header">
                <div className="result-title">
                  <span className="entity-type-badge">{result.entity_type || 'Entity'}</span>
                  <h3>{result.entity_name || result.entity_id}</h3>
                </div>
                <div className="result-score">
                  <span className="score-label">Score:</span>
                  <span className="score-value">{(result.score || 0).toFixed(2)}</span>
                </div>
              </div>
              <div className="result-file">{result.file_path || 'Unknown file'}</div>
              {result.snippet && (
                <pre className="result-code">{result.snippet}</pre>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
};

export default SemanticSearch;
