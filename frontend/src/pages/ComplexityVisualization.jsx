import { useState, useEffect } from 'react';
import { FiAlertCircle, FiDownload } from 'react-icons/fi';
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
        params: selectedRepositoryId ? { repository_id: selectedRepositoryId } : {}
      });
      
      const entities = response.data.entities || [];
      
      // Calculate complexity for functions and methods
      const complexItems = entities
        .filter(e => e.entity_type === 'function' || e.entity_type === 'method')
        .map(entity => {
          // Simple complexity based on available data
          const callsCount = entity.calls?.length || 0;
          const paramsCount = entity.parameters?.length || 0;
          const linesCount = entity.end_line - entity.start_line + 1 || 0;
          
          // Weighted complexity score
          const complexity = (callsCount * 2) + paramsCount + Math.floor(linesCount / 10);
          
          return {
            name: entity.name,
            file_path: entity.file_path,
            type: entity.entity_type,
            loc: linesCount,
            calls: callsCount,
            params: paramsCount,
            complexity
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
    if (complexity >= 20) return '#f56565'; // High - Red
    if (complexity >= 10) return '#ed8936'; // Medium - Orange
    if (complexity >= 5) return '#f7c948';  // Low-Medium - Yellow
    return '#48bb78'; // Low - Green
  };

  const getComplexityLabel = (complexity) => {
    if (complexity >= 20) return 'Very High';
    if (complexity >= 10) return 'High';
    if (complexity >= 5) return 'Medium';
    return 'Low';
  };

  const downloadCSV = (type) => {
    const url = `http://localhost:8000/export/${type}/csv${selectedRepositoryId ? `?repository_id=${selectedRepositoryId}` : ''}`;
    window.open(url, '_blank');
  };

  return (
    <div className="complexity-visualization">
      <div className="page-header">
        <h1 className="page-title">Complexity Heat Map</h1>
        <div className="export-buttons">
          <button className="btn btn-secondary" onClick={() => downloadCSV('dependencies')}>
            <FiDownload size={16} />
            Export Dependencies CSV
          </button>
          <button className="btn btn-secondary" onClick={() => downloadCSV('complexity')}>
            <FiDownload size={16} />
            Export Complexity CSV
          </button>
        </div>
      </div>

      {loading && <div className="loading">Loading complexity data...</div>}
      
      {error && (
        <div className="error-message">
          <FiAlertCircle size={24} />
          <span>{error}</span>
        </div>
      )}

      {!loading && !error && complexityData.length === 0 && (
        <div className="no-data">
          {selectedRepositoryId 
            ? 'No functions or methods found in this repository.'
            : 'Please select a repository to view complexity data.'}
        </div>
      )}

      {!loading && !error && complexityData.length > 0 && (
        <>
          <div className="legend">
            <span className="legend-label">Complexity:</span>
            <div className="legend-item">
              <div className="legend-color" style={{ background: '#48bb78' }}></div>
              <span>Low (0-4)</span>
            </div>
            <div className="legend-item">
              <div className="legend-color" style={{ background: '#f7c948' }}></div>
              <span>Medium (5-9)</span>
            </div>
            <div className="legend-item">
              <div className="legend-color" style={{ background: '#ed8936' }}></div>
              <span>High (10-19)</span>
            </div>
            <div className="legend-item">
              <div className="legend-color" style={{ background: '#f56565' }}></div>
              <span>Very High (20+)</span>
            </div>
          </div>

          <div className="heat-map-grid">
            {complexityData.map((item, idx) => (
              <div
                key={idx}
                className="heat-map-cell"
                style={{
                  background: `linear-gradient(135deg, ${getComplexityColor(item.complexity)}33, ${getComplexityColor(item.complexity)}66)`,
                  borderColor: getComplexityColor(item.complexity),
                }}
              >
                <div className="cell-header">
                  <span className="cell-name">{item.name}</span>
                  <span 
                    className="cell-complexity"
                    style={{ color: getComplexityColor(item.complexity) }}
                  >
                    {item.complexity}
                  </span>
                </div>
                <div className="cell-type">{item.type}</div>
                <div className="cell-file">{item.file_path}</div>
                <div className="cell-metrics">
                  <span className="metric">
                    <span className="metric-label">LOC:</span>
                    <span className="metric-value">{item.loc}</span>
                  </span>
                  <span className="metric">
                    <span className="metric-label">Calls:</span>
                    <span className="metric-value">{item.calls}</span>
                  </span>
                  <span className="metric">
                    <span className="metric-label">Params:</span>
                    <span className="metric-value">{item.params}</span>
                  </span>
                </div>
                <div 
                  className="complexity-badge"
                  style={{ background: getComplexityColor(item.complexity) }}
                >
                  {getComplexityLabel(item.complexity)} Complexity
                </div>
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  );
};

export default ComplexityVisualization;
