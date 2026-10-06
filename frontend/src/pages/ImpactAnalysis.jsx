import { useState, useEffect } from 'react';
import ReactMarkdown from 'react-markdown';
import { FiGitMerge, FiArrowRight, FiFileText, FiAlertTriangle, FiLink, FiCode } from 'react-icons/fi';
import { useRepository } from '../contexts/RepositoryContext';
import { listEntities, analyzeChangeImpact } from '../services/api';
import './ImpactAnalysis.css';

const ImpactAnalysis = () => {
  const { selectedRepositoryId } = useRepository();
  const [entities, setEntities] = useState([]);
  const [targetEntity, setTargetEntity] = useState('');
  const [targetEntityName, setTargetEntityName] = useState('');
  const [analysisResult, setAnalysisResult] = useState(null);
  const [loadingEntities, setLoadingEntities] = useState(false);
  const [loadingAnalysis, setLoadingAnalysis] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!selectedRepositoryId) {
      setEntities([]);
      setTargetEntity('');
      setAnalysisResult(null);
      return;
    }
    const loadEntities = async () => {
      setLoadingEntities(true);
      setError(null);
      try {
        const response = await listEntities(selectedRepositoryId);
        const items = response.items || [];
        setEntities(items);
        if (items.length > 0) {
          setTargetEntity(items[0].id);
          setTargetEntityName(getEntityLabel(items[0]));
        }
      } catch (err) {
        setError('Failed to load entities from the selected repository.');
      } finally {
        setLoadingEntities(false);
      }
    };
    loadEntities();
  }, [selectedRepositoryId]);

  useEffect(() => {
    if (!targetEntity || !selectedRepositoryId) {
      setAnalysisResult(null);
      return;
    }
    const analyze = async () => {
      setLoadingAnalysis(true);
      setError(null);
      try {
        const response = await analyzeChangeImpact(targetEntity, 3, 15, selectedRepositoryId);
        const explanation = response.explanation || '';
        const directCallers = response.context?.callers?.map(e => ({
          name: e.name, file: e.file_path, id: e.id,
        })) || [];
        const callees = response.context?.callees?.map(e => ({
          name: e.name, file: e.file_path, id: e.id,
        })) || [];
        const related = response.context?.related?.map(e => ({
          name: e.name, file: e.file_path, id: e.id,
        })) || [];
        const affectedFiles = [...new Set([
          ...directCallers.map(c => c.file),
          ...callees.map(c => c.file),
          ...related.map(r => r.file),
        ].filter(Boolean))];

        setAnalysisResult({ explanation, directCallers, callees, related, affectedFiles });
      } catch (err) {
        setError('Failed to analyze change impact. ' + (err.response?.data?.detail || err.message));
        setAnalysisResult(null);
      } finally {
        setLoadingAnalysis(false);
      }
    };
    analyze();
  }, [targetEntity, selectedRepositoryId]);

  const getEntityLabel = (entity) => {
    const name = entity.name || 'Unknown';
    const file = entity.file_path ? entity.file_path.split('/').pop() : '';
    return file ? `${file} ? ${name}` : name;
  };

  const handleEntityChange = (e) => {
    const id = e.target.value;
    setTargetEntity(id);
    const entity = entities.find(en => en.id === id);
    if (entity) setTargetEntityName(getEntityLabel(entity));
  };

  const cleanFilePath = (path) => path ? path.replace(/^\/projects\/[^\/]+\//, '') : path;

  const EntityRow = ({ item }) => (
    <div className="entity-row">
      <div className="entity-row-left">
        <FiCode size={14} className="entity-row-icon" />
        <span className="entity-row-name">{item.name}</span>
      </div>
      <span className="entity-row-file">{cleanFilePath(item.file)}</span>
    </div>
  );

  const SectionCard = ({ icon: Icon, title, badge, badgeClass, items, emptyMessage }) => (
    <div className="impact-card">
      <div className="impact-card-header">
        <div className="impact-card-title">
          <Icon size={18} />
          <h3>{title}</h3>
        </div>
        {badge && <span className={`impact-badge ${badgeClass}`}>{badge}</span>}
      </div>
      <div className="impact-card-body">
        {items.length === 0 ? (
          <p className="impact-empty">{emptyMessage}</p>
        ) : (
          items.map((item, idx) => <EntityRow key={idx} item={item} />)
        )}
      </div>
    </div>
  );

  return (
    <div className="impact-analysis-page">
      <div className="impact-header">
        <h1 className="page-title">Change Impact Analysis</h1>
        <p className="page-subtitle">Select a function or class to see what breaks if it changes</p>
      </div>

      <div className="entity-selector-bar">
        <label className="selector-label">Analyze entity:</label>
        {loadingEntities ? (
          <span className="selector-loading">Loading entities...</span>
        ) : (
          <select
            className="entity-select"
            value={targetEntity}
            onChange={handleEntityChange}
            disabled={loadingEntities || entities.length === 0}
          >
            {entities.length === 0 && <option value="">No entities available — index the repository first</option>}
            {entities.map(entity => (
              <option key={entity.id} value={entity.id}>{getEntityLabel(entity)}</option>
            ))}
          </select>
        )}
      </div>

      {error && <div className="impact-error">{error}</div>}

      {loadingAnalysis && (
        <div className="impact-loading">
          <div className="impact-spinner" />
          <span>Analyzing impact of <strong>{targetEntityName}</strong>...</span>
        </div>
      )}

      {!loadingAnalysis && analysisResult && (
        <div className="impact-results">

          {/* AI Explanation */}
          {analysisResult.explanation && (
            <div className="impact-explanation-card">
              <div className="impact-card-header">
                <div className="impact-card-title">
                  <FiGitMerge size={18} />
                  <h3>AI Impact Summary</h3>
                </div>
                <span className="impact-badge badge-purple">AI ANALYSIS</span>
              </div>
              <div className="impact-markdown">
                <ReactMarkdown>{analysisResult.explanation}</ReactMarkdown>
              </div>
            </div>
          )}

          {/* Stats row */}
          <div className="impact-stats-row">
            <div className="impact-stat">
              <span className="impact-stat-num">{analysisResult.directCallers.length}</span>
              <span className="impact-stat-label">Direct callers</span>
            </div>
            <div className="impact-stat">
              <span className="impact-stat-num">{analysisResult.callees.length}</span>
              <span className="impact-stat-label">Dependencies</span>
            </div>
            <div className="impact-stat">
              <span className="impact-stat-num">{analysisResult.related.length}</span>
              <span className="impact-stat-label">Related</span>
            </div>
            <div className="impact-stat">
              <span className="impact-stat-num">{analysisResult.affectedFiles.length}</span>
              <span className="impact-stat-label">Affected files</span>
            </div>
          </div>

          {/* Detail cards */}
          <div className="impact-grid">
            <SectionCard
              icon={FiArrowRight}
              title="Direct Callers"
              badge="DIRECT IMPACT"
              badgeClass="badge-red"
              items={analysisResult.directCallers}
              emptyMessage="No direct callers found — this entity may be a leaf node."
            />
            <SectionCard
              icon={FiLink}
              title="Dependencies (Callees)"
              badge="DEPENDENCIES"
              badgeClass="badge-yellow"
              items={analysisResult.callees}
              emptyMessage="No dependencies found."
            />
            <SectionCard
              icon={FiAlertTriangle}
              title="Related Code"
              badge="INDIRECT IMPACT"
              badgeClass="badge-blue"
              items={analysisResult.related}
              emptyMessage="No related entities found."
            />
            <div className="impact-card">
              <div className="impact-card-header">
                <div className="impact-card-title">
                  <FiFileText size={18} />
                  <h3>Affected Files</h3>
                </div>
                <span className="impact-badge badge-blue">FILES</span>
              </div>
              <div className="impact-card-body">
                {analysisResult.affectedFiles.length === 0 ? (
                  <p className="impact-empty">No affected files identified.</p>
                ) : (
                  analysisResult.affectedFiles.map((file, idx) => (
                    <div key={idx} className="file-row">
                      <FiFileText size={14} className="entity-row-icon" />
                      <span className="file-row-path">{cleanFilePath(file)}</span>
                    </div>
                  ))
                )}
              </div>
            </div>
          </div>
        </div>
      )}

      {!loadingAnalysis && !loadingEntities && !analysisResult && !error && selectedRepositoryId && (
        <div className="impact-empty-state">
          <FiGitMerge size={48} opacity={0.3} />
          <p>Select an entity above to analyze its change impact</p>
        </div>
      )}
    </div>
  );
};

export default ImpactAnalysis;