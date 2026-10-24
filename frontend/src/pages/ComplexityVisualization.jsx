import { useState, useEffect } from 'react';
import { FiAlertCircle, FiDownload, FiActivity } from 'react-icons/fi';
import { useRepository } from '../contexts/RepositoryContext';
import apiClient from '../services/api';
import './ComplexityVisualization.css';

const ComplexityVisualization = () => {
  const { selectedRepositoryId } = useRepository();
  const [complexityData, setComplexityData] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (selectedRepositoryId) {
      fetchComplexityData();
    }
  }, [selectedRepositoryId]);

  const fetchComplexityData = async () => {
    setLoading(true);
    setError(null);

    try {
      // Get all entities for the repository
      const response = await apiClient.get('/graph/entities', {
        params: selectedRepositoryId ? { repository_id: selectedRepositoryId } : {},
      });

      const entities = response.data.items || [];

      // Calculate complexity for functions and methods
      const complexItems = entities
        .filter((e) => e.entity_type === 'function' || e.entity_type === 'method')
        .map((entity) => {
          // Simple complexity based on available data
          const callsCount = entity.calls?.length || 0;
          const paramsCount = entity.parameters?.length || 0;
          const linesCount = entity.end_line - entity.start_line + 1 || 0;

          // Weighted complexity score
          const complexity = callsCount * 2 + paramsCount + Math.floor(linesCount / 10);

          return {
            name: entity.name,
            file_path: entity.file_path,
            type: entity.entity_type,
            loc: linesCount,
            calls: callsCount,
            params: paramsCount,
            complexity,
          };
        })
        .sort((a, b) => b.complexity - a.complexity)
        .slice(0, 50);

      setComplexityData(complexItems);
    } catch (err) {
      console.error('Complexity fetch error:', err);
      setError(err.response?.data?.detail || 'Failed to load complexity data. Make sure you have indexed repositories.');
    } finally {
      setLoading(false);
    }
  };

  const getComplexityColor = (complexity) => {
    if (complexity >= 20) return 'var(--level-very-high)'; // Very high
    if (complexity >= 10) return 'var(--level-high)'; // High
    if (complexity >= 5) return 'var(--level-medium)'; // Medium
    return 'var(--level-low)'; // Low
  };

  const getComplexityLabel = (complexity) => {
    if (complexity >= 20) return 'Very high';
    if (complexity >= 10) return 'High';
    if (complexity >= 5) return 'Medium';
    return 'Low';
  };

  const downloadCSV = (type) => {
    const url = `http://localhost:8000/export/${type}/csv${selectedRepositoryId ? `?repository_id=${selectedRepositoryId}` : ''}`;
    window.open(url, '_blank');
  };

  const legend = [
    { color: 'var(--level-low)', label: 'Low', range: '0–4' },
    { color: 'var(--level-medium)', label: 'Medium', range: '5–9' },
    { color: 'var(--level-high)', label: 'High', range: '10–19' },
    { color: 'var(--level-very-high)', label: 'Very high', range: '20+' },
  ];

  return (
    <div className="complexity-visualization">
      <header className="page-header">
        <div className="page-heading">
          <span className="eyebrow">
            <FiActivity size={13} />
            Maintainability
          </span>
          <h1 className="page-title">Complexity heat map</h1>
          <p className="page-subtitle">
            The functions and methods most likely to resist change, ranked by a weighted score of
            calls, parameters, and length.
          </p>
        </div>

        <div className="export-buttons">
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => downloadCSV('dependencies')}>
            <FiDownload size={15} />
            Dependencies CSV
          </button>
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => downloadCSV('complexity')}>
            <FiDownload size={15} />
            Complexity CSV
          </button>
        </div>
      </header>

      {loading && <div className="loading-message">Loading complexity data…</div>}

      {error && (
        <div className="alert alert-error" role="alert">
          <FiAlertCircle size={18} />
          <span>{error}</span>
        </div>
      )}

      {!loading && !error && complexityData.length === 0 && (
        <div className="data-empty">
          <FiActivity size={28} />
          <strong>No complexity data</strong>
          <span>
            {selectedRepositoryId
              ? 'No functions or methods found in this repository.'
              : 'Please select a repository to view complexity data.'}
          </span>
        </div>
      )}

      {!loading && !error && complexityData.length > 0 && (
        <>
          <div className="complexity-toolbar">
            <div className="legend glass-soft">
              <span className="legend-label">Complexity</span>
              {legend.map((item) => (
                <span key={item.label} className="legend-item">
                  <span className="legend-color" style={{ background: item.color }} />
                  {item.label} <span className="legend-range">{item.range}</span>
                </span>
              ))}
            </div>
            <span className="count-pill">{complexityData.length} functions</span>
          </div>

          <div className="heat-map-grid">
            {complexityData.map((item, idx) => {
              const color = getComplexityColor(item.complexity);
              return (
                <article
                  key={idx}
                  className="heat-map-cell glass"
                  title={item.file_path}
                  style={{
                    '--level-color': color,
                    '--level-tint': `color-mix(in srgb, ${color} 9%, transparent)`,
                    '--level-tint-strong': `color-mix(in srgb, ${color} 19%, transparent)`,
                  }}
                >
                  <div className="cell-header">
                    <span className="cell-name" title={item.name}>
                      {item.name}
                    </span>
                    <span className="cell-complexity">{item.complexity}</span>
                  </div>

                  <span className="cell-type">{item.type}</span>
                  <div className="cell-file">{item.file_path}</div>

                  <div className="cell-metrics">
                    <span className="metric">
                      <span className="metric-label">LOC</span>
                      <span className="metric-value">{item.loc}</span>
                    </span>
                    <span className="metric">
                      <span className="metric-label">Calls</span>
                      <span className="metric-value">{item.calls}</span>
                    </span>
                    <span className="metric">
                      <span className="metric-label">Params</span>
                      <span className="metric-value">{item.params}</span>
                    </span>
                  </div>

                  <span className="complexity-badge">{getComplexityLabel(item.complexity)} complexity</span>
                </article>
              );
            })}
          </div>
        </>
      )}
    </div>
  );
};

export default ComplexityVisualization;
