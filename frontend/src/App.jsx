import { BrowserRouter as Router, Routes, Route } from 'react-router-dom';
import { RepositoryProvider } from './contexts/RepositoryContext';
import Layout from './components/Layout';
import Dashboard from './pages/Dashboard';
import CodeExplorer from './pages/CodeExplorer';
import KnowledgeGraph from './pages/KnowledgeGraph';
import SemanticSearch from './pages/SemanticSearch';
import ImpactAnalysis from './pages/ImpactAnalysis';
import AIChat from './pages/AIChat';
import RepositoryManager from './pages/RepositoryManager';
import ComplexityVisualization from './pages/ComplexityVisualization';
import './App.css';

function App() {
  return (
    <Router>
      <RepositoryProvider>
        <Layout>
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/repository-manager" element={<RepositoryManager />} />
            <Route path="/code-explorer" element={<CodeExplorer />} />
            <Route path="/knowledge-graph" element={<KnowledgeGraph />} />
            <Route path="/semantic-search" element={<SemanticSearch />} />
            <Route path="/impact-analysis" element={<ImpactAnalysis />} />
            <Route path="/complexity" element={<ComplexityVisualization />} />
            <Route path="/ai-chat" element={<AIChat />} />
          </Routes>
        </Layout>
      </RepositoryProvider>
    </Router>
  );
}

export default App;
