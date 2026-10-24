import { FiCheckCircle, FiAlertTriangle, FiX } from 'react-icons/fi';
import './IndexingProgressPanel.css';

const STAGE_LABELS = {
  scanning: 'Scanning files',
  parsing: 'Parsing and extracting',
  embedding: 'Chunking and embedding',
  graph_building: 'Building knowledge graph',
  complete: 'Complete',
  error: 'Error',
};

const IndexingProgressPanel = ({ events, onProceed, onCancel, isPaused }) => {
  const latest = events[events.length - 1];
  if (!latest) return null;

  const isComplete = latest.stage === 'complete';
  const isError = latest.stage === 'error';
  const showWarning = latest.is_warning && isPaused;
  const stageLabel = STAGE_LABELS[latest.stage] || 'Indexing';

  return (
    <div className="progress-panel" aria-live="polite">
      {/* Progress bar */}
      {!isError && (
        <>
          <div className="progress-meta">
            <span className="progress-stage">
              <span className={`progress-dot ${isComplete ? 'complete' : ''}`} aria-hidden="true" />
              {stageLabel}
            </span>
            <span className="progress-percent">{latest.percent}%</span>
          </div>
          <div
            className="progress-track"
            role="progressbar"
            aria-label={stageLabel}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={latest.percent}
          >
            <div
              className={`progress-fill ${isComplete ? 'complete' : ''}`}
              style={{ width: `${latest.percent}%` }}
            />
          </div>
          <p className="stage-label">{latest.message}</p>
        </>
      )}

      {/* Warning banner */}
      {showWarning && (
        <div className="warning-banner">
          <FiAlertTriangle className="warning-icon" size={19} />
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
              <button type="button" className="btn btn-success btn-sm" onClick={onProceed}>
                Proceed with supported files
              </button>
              <button type="button" className="btn btn-secondary btn-sm" onClick={onCancel}>
                Cancel
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Error state */}
      {isError && (
        <div className="alert alert-error">
          <FiX size={19} />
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
          <FiCheckCircle size={19} />
          <div className="result-details">
            <h3>Indexing complete</h3>
            <div className="progress-stats">
              <StatItem label="Total files" value={latest.language_breakdown?.total ?? 0} />
              <StatItem label="Python" value={latest.language_breakdown?.python ?? 0} />
              <StatItem label="Java" value={latest.language_breakdown?.java ?? 0} />
              <StatItem label="Parsed" value={latest.files_parsed} />
              <StatItem label="Failed" value={latest.files_failed} />
              <StatItem label="Chunks" value={latest.chunks_indexed} />
              <StatItem label="Nodes" value={latest.graph_nodes} />
              <StatItem label="Edges" value={latest.graph_edges} />
            </div>

            {latest.skipped_files?.length > 0 && (
              <SkippedFilesSection files={latest.skipped_files.slice(0, 10)} total={latest.skipped_files.length} />
            )}
            {latest.errors?.length > 0 && <ErrorsSection errors={latest.errors} />}
          </div>
        </div>
      )}
    </div>
  );
};

const StatItem = ({ label, value }) => (
  <div className="progress-stat">
    <span className="progress-stat-label">{label}</span>
    <span className="progress-stat-value">{value}</span>
  </div>
);

const SkippedFilesSection = ({ files, total }) => (
  <div className="progress-details">
    <h4>Skipped files ({total})</h4>
    <ul>
      {files.map((f, i) => (
        <li key={i}>
          <code>{f.path}</code> — {f.reason}
        </li>
      ))}
      {total > 10 && <li>…and {total - 10} more</li>}
    </ul>
  </div>
);

const ErrorsSection = ({ errors }) => (
  <div className="progress-details">
    <h4>Errors</h4>
    <ul>
      {errors.map((e, i) => (
        <li key={i}>{e}</li>
      ))}
    </ul>
  </div>
);

export default IndexingProgressPanel;
