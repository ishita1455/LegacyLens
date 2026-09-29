import { useState, useEffect } from 'react';
import { FiPlay } from 'react-icons/fi';
import { useRepository } from '../contexts/RepositoryContext';
import { listEntities, analyzeChangeImpact } from '../services/api';
import './ImpactAnalysis.css';

const ImpactAnalysis = () => {
  const { selectedRepositoryId } = useRepository();
  const [entities, setEntities] = useState([]);
  const [targetEntity, setTargetEntity] = useState('');
  const [analysisResult, setAnalysisResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  // Load entities when repository changes
  useEffect(() => {
    const loadEntities = async () => {
      if (!selectedRepositoryId) {
        setEntities([]);
        setTargetEntity('');
        return;
      }

      setLoading(true);
      setError(null);
      try {
        const response = await listEntities(selectedRepositoryId);
        setEntities(response.entities || []);
        if (response.entities && response.entities.length > 0) {
          setTargetEntity(response.entities[0].id);
        }
      } catch (err) {
        console.error('Failed to load entities:', err);
        setError('Failed to load entities from the selected repository.');
        setEntities([]);
      } finally {
        setLoading(false);
      }
    };

    loadEntities();
  }, [selectedRepositoryId]);

  // Analyze impact when entity changes
  useEffect(() => {
    const analyze = async () => {
      if (!targetEntity || !selectedRepositoryId) {
        setAnalysisResult(null);
        return;
      }

      setLoading(true);
      setError(null);
      try {
        const response = await analyzeChangeImpact(targetEntity, 3, 15, selectedRepositoryId);
        
        // Parse the explanation to extract impact data
        const explanation = response.explanation || '';
        
        // Extract caller/callee info from context
        const directCallers = response.context?.callers?.map(e => ({
          name: e.name,
          file: e.file_path,
          id: e.id,
        })) || [];
        
        const callees = response.context?.callees?.map(e => ({
          name: e.name,
          file: e.file_path,
          id: e.id,
        })) || [];
        
        // Get related entities from context
        const related = response.context?.related?.map(e => ({
          name: e.name,
          file: e.file_path,
          id: e.id,
        })) || [];

        setAnalysisResult({
          explanation,
          directCallers,
          callees,
          related,
          affectedFiles: [...new Set([
            ...directCallers.map(c => c.file),
            ...callees.map(c => c.file),
            ...related.map(r => r.file),
          ].filter(Boolean))],
        });
      } catch (err) {
        console.error('Failed to analyze impact:', err);
        setError('Failed to analyze change impact. ' + (err.response?.data?.detail || err.message));
        setAnalysisResult(null);
      } finally {
        setLoading(false);
      }
    };

    analyze();
  }, [targetEntity, selectedRepositoryId]);

  const getEntityLabel = (entity) => {
    const name = entity.name || 'Unknown';
    const file = entity.file_path ? entity.file_path.split('/').pop() : '';
    return `${file} → ${name}`;
  };

  return (
    <div className="impact-analysis-page">
      <h1 className="page-title">Change Impact Analysis</h1>

      <div className="analysis-controls">
        <div className="control-group">
          <label>Target Entity:</label>
          <select 
            value={targetEntity} 
            onChange={(e) => setTargetEntity(e.target.value)}
            disabled={loading || entities.length === 0}
          >
            {entities.length === 0 && <option value="">No entities available</option>}
            {entities.map((entity) => (
              <option key={entity.id} value={entity.id}>
                {getEntityLabel(entity)}
              </option>
            ))}
          </select>
        </div>
      </div>

      {loading && <div className="loading">Analyzing impact...</div>}
      {error && <div className="error">{error}</div>}

      {loading && <div className="loading">Analyzing impact...</div>}
      {error && <div className="error">{error}</div>}

      {analysisResult && (
        <>
          {analysisResult.explanation && (
            <div className="result-card">
              <div className="result-header">
                <h3>Impact Analysis</h3>
              </div>
              <div className="explanation">
                {analysisResult.explanation}
              </div>
            </div>
          )}

          <div className="analysis-results">
            {analysisResult.directCallers && analysisResult.directCallers.length > 0 && (
              <div className="result-card">
                <div className="result-header">
                  <h3>Direct Callers</h3>
                  <span className="badge badge-danger">DIRECT IMPACT</span>
                </div>
                <div className="result-list">
                  {analysisResult.directCallers.map((item, idx) => (
                    <div key={idx} className="result-item">
                      <div className="item-name">{item.name}</div>
                      <div className="item-file">{item.file}</div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {analysisResult.callees && analysisResult.callees.length > 0 && (
              <div className="result-card">
                <div className="result-header">
                  <h3>Direct Callees</h3>
                  <span className="badge badge-warning">DEPENDENCIES</span>
                </div>
                <div className="result-list">
                  {analysisResult.callees.map((item, idx) => (
                    <div key={idx} className="result-item">
                      <div className="item-name">{item.name}</div>
                      <div className="item-file">{item.file}</div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {analysisResult.related && analysisResult.related.length > 0 && (
              <div className="result-card">
                <div className="result-header">
                  <h3>Related Code</h3>
                  <span className="badge badge-info">INDIRECT IMPACT</span>
                </div>
                <div className="result-list">
                  {analysisResult.related.map((item, idx) => (
                    <div key={idx} className="result-item">
                      <div className="item-name">{item.name}</div>
                      <div className="item-file">{item.file}</div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {analysisResult.affectedFiles && analysisResult.affectedFiles.length > 0 && (
              <div className="result-card">
                <div className="result-header">
                  <h3>Affected Files</h3>
                  <span className="badge badge-info">RELATED COMPONENTS</span>
                </div>
                <div className="result-list">
                  {analysisResult.affectedFiles.map((file, idx) => (
                    <div key={idx} className="result-item">
                      <div className="item-name">{file}</div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        </>
      )}

      {!loading && !error && !analysisResult && selectedRepositoryId && (
        <div className="no-data">Select an entity to analyze its change impact</div>
      )}
    </div>
  );
};

export default ImpactAnalysis;
