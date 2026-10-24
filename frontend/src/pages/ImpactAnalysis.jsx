import { useState, useEffect } from 'react';
import ReactMarkdown from 'react-markdown';
import {
  FiGitMerge,
  FiArrowRight,
  FiFileText,
  FiAlertTriangle,
  FiLink,
  FiCode,
  FiPlay,
  FiAlertCircle,
} from 'react-icons/fi';
import { useRepository } from '../contexts/RepositoryContext';
import { listEntities, analyzeChangeImpact } from '../services/api';
import './ImpactAnalysis.css';

const ImpactAnalysis = () => {
  const { selectedRepositoryId } = useRepository();
  const [entities, setEntities] = useState([]);
  const [selectedType, setSelectedType] = useState('');
  const [filteredEntities, setFilteredEntities] = useState([]);
  const [targetEntity, setTargetEntity] = useState('');
  const [targetEntityName, setTargetEntityName] = useState('');
  const [analysisResult, setAnalysisResult] = useState(null);
  const [loadingEntities, setLoadingEntities] = useState(false);
  const [loadingAnalysis, setLoadingAnalysis] = useState(false);
  const [error, setError] = useState(null);

  // Load all entities when repository changes
  useEffect(() => {
    if (!selectedRepositoryId) {
      setEntities([]);
      setSelectedType('');
      setFilteredEntities([]);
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

        // Auto-select first type if available
        if (items.length > 0) {
          const types = [...new Set(items.map((e) => e.entity_type))].sort();
          if (types.length > 0) {
            setSelectedType(types[0]);
          }
        }
      } catch (err) {
        setError('Failed to load entities from the selected repository.');
      } finally {
        setLoadingEntities(false);
      }
    };
    loadEntities();
  }, [selectedRepositoryId]);

  // Filter entities by selected type
  useEffect(() => {
    if (!selectedType) {
      setFilteredEntities([]);
      setTargetEntity('');
      return;
    }

    const filtered = entities.filter((e) => e.entity_type === selectedType);
    setFilteredEntities(filtered);

    // Auto-select first entity of this type
    if (filtered.length > 0) {
      setTargetEntity(filtered[0].id);
      setTargetEntityName(getEntityLabel(filtered[0]));
    } else {
      setTargetEntity('');
      setTargetEntityName('');
    }
  }, [selectedType, entities]);

  const getEntityLabel = (entity) => {
    const name = entity.name || 'Unknown';
    const file = entity.file_path ? entity.file_path.split('/').pop() : '';
    return file ? `${file} - ${name}` : name;
  };

  const handleTypeChange = (e) => {
    setSelectedType(e.target.value);
    setAnalysisResult(null); // Clear previous results
  };

  const handleEntityChange = (e) => {
    const id = e.target.value;
    setTargetEntity(id);
    const entity = filteredEntities.find((en) => en.id === id);
    if (entity) setTargetEntityName(getEntityLabel(entity));
    setAnalysisResult(null); // Clear previous results
  };

  const handleAnalyze = async () => {
    if (!targetEntity || !selectedRepositoryId) {
      setError('Please select an entity to analyze');
      return;
    }

    setLoadingAnalysis(true);
    setError(null);

    try {
      const response = await analyzeChangeImpact(targetEntity, 3, 15, selectedRepositoryId);
      const explanation = response.explanation || '';
      const directCallers = (response.context?.callers ?? []).map((e) => ({
        name: e.name,
        file: e.file_path,
        id: e.id,
      }));
      const callees = (response.context?.callees ?? []).map((e) => ({
        name: e.name,
        file: e.file_path,
        id: e.id,
      }));
      const related = (response.context?.related ?? []).map((e) => ({
        name: e.name,
        file: e.file_path,
        id: e.id,
      }));
      const affectedFiles = [
        ...new Set(
          [...directCallers.map((c) => c.file), ...callees.map((c) => c.file), ...related.map((r) => r.file)].filter(
            Boolean
          )
        ),
      ];

      setAnalysisResult({ explanation, directCallers, callees, related, affectedFiles });
    } catch (err) {
      setError('Failed to analyze change impact. ' + (err.response?.data?.detail || err.message));
      setAnalysisResult(null);
    } finally {
      setLoadingAnalysis(false);
    }
  };

  const cleanFilePath = (path) => (path ? path.replace(/^\/projects\/[^\/]+\//, '') : path);

  // Get unique entity types for the dropdown
  const entityTypes = [...new Set(entities.map((e) => e.entity_type))].sort();

  const EntityRow = ({ item }) => (
    <div className="entity-row">
      <div className="entity-row-left">
        <FiCode size={13} className="entity-row-icon" />
        <span className="entity-row-name">{item.name}</span>
      </div>
      <span className="entity-row-file" title={cleanFilePath(item.file)}>
        {cleanFilePath(item.file)}
      </span>
    </div>
  );

  const SectionCard = ({ icon: Icon, title, badge, badgeClass, items, emptyMessage }) => (
    <div className="impact-card glass">
      <div className="impact-card-header">
        <div className="impact-card-title">
          <Icon size={17} />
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
      <header className="page-header">
        <div className="page-heading">
          <span className="eyebrow">
            <FiGitMerge size={13} />
            Blast radius
          </span>
          <h1 className="page-title">Change impact analysis</h1>
          <p className="page-subtitle">
            Select a function or class to see what depends on it, what it depends on, and which
            files are affected if it changes.
          </p>
        </div>
        <span className="impact-repo-pill">
          <span className="status-dot" aria-hidden="true" />
          {selectedRepositoryId || 'No repository'}
        </span>
      </header>

      <section className="entity-selector-bar glass" aria-label="Impact analysis filters">
        <div className="selector-group">
          <label className="selector-label" htmlFor="impact-type">
            Entity type
          </label>
          {loadingEntities ? (
            <span className="selector-loading">Loading entities…</span>
          ) : (
            <select
              id="impact-type"
              className="form-input entity-select type-select"
              value={selectedType}
              onChange={handleTypeChange}
              disabled={loadingEntities || entityTypes.length === 0}
            >
              {entityTypes.length === 0 && <option value="">No entities — index repository first</option>}
              {entityTypes.map((type) => (
                <option key={type} value={type}>
                  {type}
                </option>
              ))}
            </select>
          )}
        </div>

        <div className="selector-group">
          <label className="selector-label" htmlFor="impact-entity">
            Entity
          </label>
          <select
            id="impact-entity"
            className="form-input entity-select"
            value={targetEntity}
            onChange={handleEntityChange}
            disabled={loadingEntities || filteredEntities.length === 0 || !selectedType}
          >
            {filteredEntities.length === 0 && selectedType && (
              <option value="">No {selectedType} entities found</option>
            )}
            {filteredEntities.length === 0 && !selectedType && <option value="">Select a type first</option>}
            {filteredEntities.map((entity) => (
              <option key={entity.id} value={entity.id}>
                {getEntityLabel(entity)}
              </option>
            ))}
          </select>
        </div>

        <button
          type="button"
          className="btn btn-primary btn-analyze"
          onClick={handleAnalyze}
          disabled={!targetEntity || loadingAnalysis}
        >
          {loadingAnalysis ? (
            <>
              <span className="spinner" aria-hidden="true" />
              Analyzing
            </>
          ) : (
            <>
              <FiPlay size={15} />
              Analyze impact
            </>
          )}
        </button>
      </section>

      {error && (
        <div className="alert alert-error" role="alert">
          <FiAlertCircle size={18} />
          <span>{error}</span>
        </div>
      )}

      {loadingAnalysis && (
        <div className="impact-loading glass-soft">
          <span className="spinner spinner-dark" aria-hidden="true" />
          <span>
            Analyzing impact of <strong>{targetEntityName}</strong>…
          </span>
        </div>
      )}

      {!loadingAnalysis && analysisResult && (
        <div className="impact-results">
          {/* AI Explanation */}
          {analysisResult.explanation && (
            <div className="impact-explanation-card glass">
              <div className="impact-card-header">
                <div className="impact-card-title">
                  <FiGitMerge size={17} />
                  <h3>AI impact summary</h3>
                </div>
                <span className="impact-badge badge-purple">AI analysis</span>
              </div>
              <div className="impact-markdown">
                <ReactMarkdown>{analysisResult.explanation}</ReactMarkdown>
              </div>
            </div>
          )}

          {/* Stats row */}
          <div className="impact-stats-row">
            <div className="impact-stat glass">
              <span className="impact-stat-num">{analysisResult.directCallers.length}</span>
              <span className="impact-stat-label">Direct callers</span>
            </div>
            <div className="impact-stat glass">
              <span className="impact-stat-num">{analysisResult.callees.length}</span>
              <span className="impact-stat-label">Dependencies</span>
            </div>
            <div className="impact-stat glass">
              <span className="impact-stat-num">{analysisResult.related.length}</span>
              <span className="impact-stat-label">Related</span>
            </div>
            <div className="impact-stat glass">
              <span className="impact-stat-num">{analysisResult.affectedFiles.length}</span>
              <span className="impact-stat-label">Affected files</span>
            </div>
          </div>

          {/* Detail cards */}
          <div className="impact-grid">
            <SectionCard
              icon={FiArrowRight}
              title="Direct callers"
              badge="Direct impact"
              badgeClass="badge-red"
              items={analysisResult.directCallers}
              emptyMessage="No direct callers found — this entity may be a leaf node."
            />
            <SectionCard
              icon={FiLink}
              title="Dependencies"
              badge="Callees"
              badgeClass="badge-yellow"
              items={analysisResult.callees}
              emptyMessage="No dependencies found."
            />
            <SectionCard
              icon={FiAlertTriangle}
              title="Related code"
              badge="Indirect impact"
              badgeClass="badge-blue"
              items={analysisResult.related}
              emptyMessage="No related entities found."
            />
            <div className="impact-card glass">
              <div className="impact-card-header">
                <div className="impact-card-title">
                  <FiFileText size={17} />
                  <h3>Affected files</h3>
                </div>
                <span className="impact-badge badge-blue">Files</span>
              </div>
              <div className="impact-card-body">
                {analysisResult.affectedFiles.length === 0 ? (
                  <p className="impact-empty">No affected files identified.</p>
                ) : (
                  analysisResult.affectedFiles.map((file, idx) => (
                    <div key={idx} className="file-row">
                      <FiFileText size={13} className="entity-row-icon" />
                      <span className="file-row-path" title={cleanFilePath(file)}>
                        {cleanFilePath(file)}
                      </span>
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
          <span className="impact-empty-icon" aria-hidden="true">
            <FiGitMerge size={28} />
          </span>
          <strong>Ready to trace the blast radius</strong>
          <p>Select an entity above and choose “Analyze impact” to map callers, dependencies, and affected files.</p>
        </div>
      )}
    </div>
  );
};

export default ImpactAnalysis;
