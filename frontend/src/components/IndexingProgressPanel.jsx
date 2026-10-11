import { FiCheckCircle, FiAlertTriangle, FiX } from 'react-icons/fi';
import './IndexingProgressPanel.css';

const STAGE_LABELS = {
  scanning:      'Scanning files',
  parsing:       'Parsing and extracting',
  embedding:     'Chunking and embedding',
  graph_building:'Building knowledge graph',
  complete:      'Complete',
  error:         'Error',
};

const IndexingProgressPanel = ({ events, onProceed, onCancel, isPaused }) => {
  const latest = events[events.length - 1];
  if (!latest) return null;

  const isComplete = latest.stage === 'complete';
  const isError    = latest.stage === 'error';
  const showWarning = latest.is_warning && isPaused;

  return (
    <div className="progress-panel">
      {/* Progress bar */}
      {!isError && (
        <div className="progress-track">
          <div
            className={`progress-fill ${isComplete ? 'complete' : ''}`}
            style={{ width: `${latest.percent}%` }}
          />
        </div>
      )}

      {/* Stage label */}
      <p className="stage-label">
        {latest.percent}% - {latest.message}
      </p>

      {/* Warning banner */}
      {showWarning && (
        <div className="warning-banner">
          <FiAlertTriangle className="warning-icon" />
          <div className="warning-body">
            <strong>Limited language support detected</strong>
            <p>{latest.warning_message}</p>
            {latest.language_breakdown && (
              <ul className="lang-breakdown">
                <li>Python: {latest.language_breakdown.python}</li>
                <li>Java: {latest.language_breakdown.java}</li>
                <li>Other (will be skipped): {latest.language_breakdown.other}</li>
                <li>Total files: {latest.language_breakdown.total}</li>
              </ul>
            )}
            <div className="warning-actions">
              <button className="btn btn-success btn-sm" onClick={onProceed}>
                Proceed with supported files
              </button>
              <button className="btn btn-secondary btn-sm" onClick={onCancel}>
                Cancel
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Error state */}
      {isError && (
        <div className="alert alert-error">
          <FiX size={20} />
          <div>
            <strong>Indexing failed</strong>
            <p>{latest.message}</p>
            {latest.language_breakdown && latest.language_breakdown.supported === 0 && (
              <p>No supported files were found. Only Python and Java are supported.</p>
            )}
          </div>
        </div>
      )}

      {/* Completion summary */}
      {isComplete && (
        <div className="completion-summary alert alert-success">
          <FiCheckCircle size={20} />
          <div className="result-details">
            <h3>Indexing Complete</h3>
            <div className="stats-grid-small">
              <StatItem label="Total files scanned" value={latest.language_breakdown?.total ?? 0} />
              <StatItem label="Python files"  value={latest.language_breakdown?.python ?? 0} />
              <StatItem label="Java files"    value={latest.language_breakdown?.java ?? 0} />
              <StatItem label="Files parsed"  value={latest.files_parsed} />
              <StatItem label="Files failed"  value={latest.files_failed} />
              <StatItem label="Chunks indexed" value={latest.chunks_indexed} />
              <StatItem label="Graph nodes"   value={latest.graph_nodes} />
              <StatItem label="Graph edges"   value={latest.graph_edges} />
            </div>

            {latest.skipped_files?.length > 0 && (
              <SkippedFilesSection files={latest.skipped_files.slice(0, 10)} total={latest.skipped_files.length} />
            )}
            {latest.errors?.length > 0 && (
              <ErrorsSection errors={latest.errors} />
            )}
          </div>
        </div>
      )}
    </div>
  );
};

const StatItem = ({ label, value }) => (
  <div className="stat-item">
    <span className="stat-label">{label}</span>
    <span className="stat-value">{value}</span>
  </div>
);

const SkippedFilesSection = ({ files, total }) => (
  <div className="errors-section">
    <h4>Skipped files ({total})</h4>
    <ul>
      {files.map((f, i) => (
        <li key={i}><code>{f.path}</code> - {f.reason}</li>
      ))}
      {total > 10 && <li>...and {total - 10} more</li>}
    </ul>
  </div>
);

const ErrorsSection = ({ errors }) => (
  <div className="errors-section">
    <h4>Errors</h4>
    <ul>
      {errors.map((e, i) => <li key={i}>{e}</li>)}
    </ul>
  </div>
);

export default IndexingProgressPanel;