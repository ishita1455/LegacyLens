import { useState, useEffect } from 'react';
import { FiCode, FiGitBranch, FiDatabase, FiFilter, FiCpu, FiCheckCircle } from 'react-icons/fi';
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
        params: selectedRepositoryId ? { repository_id: selectedRepositoryId } : {}
      });
      
      const entities = response.data.items || [];
      
      // Calculate statistics
      const fileSet = new Set();
      const languageSet = new Set();
      let classCount = 0;
      let functionCount = 0;
      
      entities.forEach(entity => {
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

  const architectureSteps = [
    { icon: FiCode, label: 'Source Code', color: '#4299e1' },
    { icon: FiGitBranch, label: 'AST Analysis', color: '#9f7aea' },
    { icon: FiDatabase, label: 'Graph + VectorDB', color: '#48bb78' },
    { icon: FiFilter, label: 'Hybrid Retrieval', color: '#4299e1' },
    { icon: FiCpu, label: 'LLM Engine', color: '#9f7aea' },
    { icon: FiCheckCircle, label: 'Grounded Explanation', color: '#48bb78' },
  ];

  return (
    <div className="dashboard">
      <h1 className="dashboard-title">System Overview</h1>

      {loading && <div className="loading-message">Loading statistics...</div>}

      <div className="stats-grid">
        <div className="stat-card">
          <div className="stat-label">LANGUAGES</div>
          <div className="stat-value">{stats.languages}</div>
        </div>

        <div className="stat-card">
          <div className="stat-label">TOTAL FILES</div>
          <div className="stat-value">{stats.totalFiles}</div>
        </div>

        <div className="stat-card">
          <div className="stat-label">CLASSES</div>
          <div className="stat-value">{stats.classes}</div>
        </div>

        <div className="stat-card">
          <div className="stat-label">FUNCTIONS</div>
          <div className="stat-value">{stats.functions}</div>
        </div>

        <div className="stat-card">
          <div className="stat-label">ENTITIES</div>
          <div className="stat-value">{stats.graphEdges}</div>
        </div>
      </div>

      <div className="architecture-section">
        <h2 className="section-title">Architecture & Data Grounding Flow</h2>
        <div className="architecture-flow">
          {architectureSteps.map((step, index) => (
            <div key={index} className="flow-step">
              <div className="flow-icon-wrapper" style={{ backgroundColor: `${step.color}20`, border: `2px solid ${step.color}` }}>
                <step.icon style={{ color: step.color }} size={32} />
              </div>
              <div className="flow-label">{step.label}</div>
              {index < architectureSteps.length - 1 && <div className="flow-arrow">→</div>}
            </div>
          ))}
        </div>
      </div>

      {stats.totalFiles === 0 && !loading && (
        <div className="insights-section">
          <h2 className="section-title">Get Started</h2>
          <div className="insights-card">
            <p>
              👋 Welcome to <strong>LegacyLens</strong>! To get started:
            </p>
            <ol style={{ marginTop: '1rem', marginLeft: '1.5rem' }}>
              <li>Go to <strong>Repository Manager</strong> in the sidebar</li>
              <li>Enter a repository ID (e.g., "SketchFill")</li>
              <li>Enter the path: <code>C:\projects\SketchFill</code></li>
              <li>Click <strong>Index Repository</strong> to analyze your code</li>
              <li>Return here to see statistics and explore your codebase!</li>
            </ol>
          </div>
        </div>
      )}

      {stats.totalFiles > 0 && (
        <div className="insights-section">
          <h2 className="section-title">Legacy Code Insights Summary</h2>
          <div className="insights-card">
            <p>
              Analyzed <strong>{selectedRepositoryId || 'repository'}</strong> codebase structure. 
              Found <strong>{stats.classes} classes</strong> and <strong>{stats.functions} functions/methods</strong> across{' '}
              <strong>{stats.totalFiles} files</strong>. 
              {' '}Grounded graph mappings prevent hallucinated explanations during code maintenance and refactoring workflows.
            </p>
          </div>
        </div>
      )}
    </div>
  );
};

export default Dashboard;
