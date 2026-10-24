import { useState, useEffect } from 'react';
import { Link } from 'react-router-dom';
import {
  FiCode,
  FiGitBranch,
  FiDatabase,
  FiFilter,
  FiCpu,
  FiCheckCircle,
  FiFile,
  FiLayers,
  FiActivity,
  FiArrowRight,
  FiGrid,
} from 'react-icons/fi';
import { useRepository } from '../contexts/RepositoryContext';
import apiClient from '../services/api';
import './Dashboard.css';

const Dashboard = () => {
  const { selectedRepositoryId } = useRepository();
  const [stats, setStats] = useState({
    languages: 'N/A',
    totalFiles: 0,
    classes: 0,
    functions: 0,
    graphEdges: 0,
  });
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    fetchStats();
  }, [selectedRepositoryId]);

  const fetchStats = async () => {
    setLoading(true);
    try {
      // Fetch entities for the selected repository
      const response = await apiClient.get('/graph/entities', {
        params: selectedRepositoryId ? { repository_id: selectedRepositoryId } : {},
      });

      const entities = response.data.items || [];

      // Calculate statistics
      const fileSet = new Set();
      const languageSet = new Set();
      let classCount = 0;
      let functionCount = 0;

      entities.forEach((entity) => {
        if (entity.file_path) {
          fileSet.add(entity.file_path);

          // Detect language from file extension
          if (entity.file_path.endsWith('.py')) languageSet.add('Python');
          else if (entity.file_path.endsWith('.java')) languageSet.add('Java');
          else if (entity.file_path.endsWith('.js') || entity.file_path.endsWith('.jsx')) languageSet.add('JavaScript');
          else if (entity.file_path.endsWith('.ts') || entity.file_path.endsWith('.tsx')) languageSet.add('TypeScript');
          else if (entity.file_path.endsWith('.cpp') || entity.file_path.endsWith('.cc')) languageSet.add('C++');
          else if (entity.file_path.endsWith('.c') || entity.file_path.endsWith('.h')) languageSet.add('C');
        }

        if (entity.entity_type === 'class') classCount++;
        if (entity.entity_type === 'function' || entity.entity_type === 'method') functionCount++;
      });

      setStats({
        languages: languageSet.size > 0 ? Array.from(languageSet).join(', ') : 'N/A',
        totalFiles: fileSet.size,
        classes: classCount,
        functions: functionCount,
        graphEdges: entities.length, // Total entities as a proxy for edges
      });
    } catch (err) {
      console.error('Failed to fetch stats:', err);
      setStats({
        languages: 'N/A',
        totalFiles: 0,
        classes: 0,
        functions: 0,
        graphEdges: 0,
      });
    } finally {
      setLoading(false);
    }
  };

  const statCards = [
    { label: 'Languages', value: stats.languages, icon: FiCode, tone: 'primary' },
    { label: 'Total files', value: stats.totalFiles, icon: FiFile, tone: 'ink' },
    { label: 'Classes', value: stats.classes, icon: FiLayers, tone: 'ink' },
    { label: 'Functions', value: stats.functions, icon: FiActivity, tone: 'ink' },
    { label: 'Entities', value: stats.graphEdges, icon: FiGitBranch, tone: 'success' },
  ];

  const architectureSteps = [
    { icon: FiCode, label: 'Source code', detail: 'Repository', tone: 'ink' },
    { icon: FiGitBranch, label: 'AST analysis', detail: 'Structure', tone: 'primary' },
    { icon: FiDatabase, label: 'Graph + vectors', detail: 'Grounding', tone: 'success' },
    { icon: FiFilter, label: 'Hybrid retrieval', detail: 'Context', tone: 'primary' },
    { icon: FiCpu, label: 'LLM engine', detail: 'Reasoning', tone: 'ink' },
    { icon: FiCheckCircle, label: 'Grounded answer', detail: 'Evidence', tone: 'success' },
  ];

  return (
    <div className="dashboard">
      <header className="page-header">
        <div className="page-heading">
          <span className="eyebrow">
            <FiGrid size={13} />
            Workspace overview
          </span>
          <h1 className="page-title">System overview</h1>
          <p className="page-subtitle">
            A live snapshot of the selected repository, its extracted structure, and the grounding
            pipeline behind every answer.
          </p>
        </div>

        <div className="dashboard-repo-pill">
          <span className="status-dot" aria-hidden="true" />
          <span>{selectedRepositoryId || 'No repository'}</span>
        </div>
      </header>

      {loading && <div className="loading-message">Loading statistics…</div>}

      <section className="stats-grid" aria-label="Repository statistics" aria-busy={loading}>
        {statCards.map((card) => {
          const Icon = card.icon;
          return (
            <article key={card.label} className={`stat-card glass tone-${card.tone}`}>
              <div className="stat-top">
                <span className="stat-label">{card.label}</span>
                <span className="stat-icon" aria-hidden="true">
                  <Icon size={17} />
                </span>
              </div>
              <span className="stat-value">{card.value}</span>
            </article>
          );
        })}
      </section>

      <section className="architecture-section glass">
        <div className="architecture-head">
          <div>
            <span className="panel-kicker">Grounding pipeline</span>
            <h2 className="section-title">Architecture &amp; data flow</h2>
          </div>
          <span className="badge badge-success">
            <span className="status-dot" aria-hidden="true" />
            Grounded
          </span>
        </div>

        <div className="architecture-flow">
          {architectureSteps.map((step, index) => {
            const Icon = step.icon;
            return (
              <div key={step.label} className={`flow-step tone-${step.tone}`}>
                <span className="flow-index">{String(index + 1).padStart(2, '0')}</span>
                <span className="flow-icon-wrapper" aria-hidden="true">
                  <Icon size={21} />
                </span>
                <span className="flow-label">{step.label}</span>
                <span className="flow-detail">{step.detail}</span>
              </div>
            );
          })}
        </div>
      </section>

      {stats.totalFiles === 0 && !loading && (
        <section className="insights-section glass">
          <div className="insights-icon" aria-hidden="true">
            <FiLayers size={24} />
          </div>
          <div className="insights-copy">
            <span className="panel-kicker">Get started</span>
            <h2 className="section-title">Index your first repository</h2>
            <p>
              Add a local path or clone from GitHub, then watch LegacyLens scan, parse, embed, and
              build the knowledge graph that grounds every explanation.
            </p>
            <Link to="/" className="btn btn-primary btn-sm">
              Add a repository
              <FiArrowRight size={15} />
            </Link>
          </div>
        </section>
      )}

      {stats.totalFiles > 0 && (
        <section className="insights-section glass">
          <div className="insights-icon" aria-hidden="true">
            <FiCheckCircle size={24} />
          </div>
          <div className="insights-copy">
            <span className="panel-kicker">Summary</span>
            <h2 className="section-title">Legacy code insights</h2>
            <p>
              Analyzed <strong>{selectedRepositoryId || 'repository'}</strong> and found{' '}
              <strong>{stats.classes} classes</strong> and{' '}
              <strong>{stats.functions} functions/methods</strong> across{' '}
              <strong>{stats.totalFiles} files</strong>. Graph-grounded mappings keep explanations
              tied to the code during maintenance and refactoring.
            </p>
          </div>
        </section>
      )}
    </div>
  );
};

export default Dashboard;
