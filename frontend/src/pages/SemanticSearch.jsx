import { useState } from 'react';
import { FiSearch, FiFileText, FiCpu, FiAlertCircle } from 'react-icons/fi';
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

  const handleSearch = async (event) => {
    event?.preventDefault?.();

    if (!query.trim()) {
      setError('Please enter a search query');
      return;
    }

    setLoading(true);
    setError(null);
    setSearched(true);

    try {
      const response = await semanticSearch(query, 10, 1, selectedRepositoryId || null);
      setResults(response.items || []);
    } catch (err) {
      setError(err.response?.data?.detail || 'Search failed');
      setResults([]);
    } finally {
      setLoading(false);
    }
  };

  const examples = [
    'functions that validate users',
    'payment processing logic',
    'database connection setup',
  ];

  return (
    <div className="semantic-search-page">
      <header className="page-header">
        <div className="page-heading">
          <span className="eyebrow">
            <FiCpu size={13} />
            Vector retrieval
          </span>
          <h1 className="page-title">Semantic search</h1>
          <p className="page-subtitle">
            Ask for behavior, not filenames. Results are ranked by meaning and linked back to the
            exact entities in your repository.
          </p>
        </div>
        <span className="search-repo-pill">
          <span className="status-dot" aria-hidden="true" />
          {selectedRepositoryId || 'All repositories'}
        </span>
      </header>

      <form className="search-container" onSubmit={handleSearch} role="search">
        <label htmlFor="semantic-query" className="sr-only">
          Search codebase semantically
        </label>
        <div className="search-box glass">
          <FiSearch size={19} className="search-icon" aria-hidden="true" />
          <input
            id="semantic-query"
            type="search"
            className="search-input"
            placeholder="Search code semantically…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            disabled={loading}
            autoComplete="off"
          />
          <button type="submit" className="btn btn-primary" disabled={loading}>
            {loading ? (
              <>
                <span className="spinner" aria-hidden="true" />
                Searching
              </>
            ) : (
              <>
                Search
                <FiSearch size={15} />
              </>
            )}
          </button>
        </div>
      </form>

      {error && (
        <div className="alert alert-error" role="alert">
          <FiAlertCircle size={18} />
          <span>{error}</span>
        </div>
      )}

      {!searched && !loading && (
        <div className="search-hint glass-soft">
          <span className="search-hint-icon" aria-hidden="true">
            <FiCpu size={20} />
          </span>
          <div>
            <strong>Describe what the code does</strong>
            <p>Try one of these starting points, or write your own question.</p>
            <div className="search-examples">
              {examples.map((example) => (
                <button
                  key={example}
                  type="button"
                  className="suggestion-chip"
                  onClick={() => setQuery(example)}
                >
                  {example}
                </button>
              ))}
            </div>
          </div>
        </div>
      )}

      {searched && (
        <div className="search-results">
          <div className="results-header">
            <span className="results-count">
              {loading ? 'Searching…' : `${results.length} result${results.length === 1 ? '' : 's'} found`}
            </span>
            <span className="results-info">Ranked by semantic similarity</span>
          </div>

          {results.length === 0 && !loading && (
            <div className="data-empty">
              <FiSearch size={28} />
              <strong>No matching code found</strong>
              <span>Try a different phrasing, or make sure the repository is indexed.</span>
            </div>
          )}

          {loading && (
            <div className="result-skeletons" aria-label="Searching">
              <div className="result-skeleton" />
              <div className="result-skeleton" />
            </div>
          )}

          {!loading &&
            results.map((result, idx) => {
              const score = Math.max(0, Math.min(1, result.score || 0));
              return (
                <article key={idx} className="result-card glass">
                  <div className="result-header">
                    <div className="result-title">
                      <span className="entity-type-badge">{result.entity_type || 'Entity'}</span>
                      <h3>{result.entity_name || result.entity_id}</h3>
                    </div>
                    <div className="result-score">
                      <span className="score-label">Match</span>
                      <span className="score-value">{score.toFixed(2)}</span>
                    </div>
                  </div>

                  <div className="score-meter" aria-hidden="true">
                    <span style={{ width: `${score * 100}%` }} />
                  </div>

                  <div className="result-file">
                    <FiFileText size={13} />
                    <span>{result.file_path || 'Unknown file'}</span>
                  </div>

                  {result.snippet && <pre className="result-code">{result.snippet}</pre>}
                </article>
              );
            })}
        </div>
      )}
    </div>
  );
};

export default SemanticSearch;
