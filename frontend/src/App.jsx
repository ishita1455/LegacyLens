import { BrowserRouter as Router, Routes, Route, Navigate } from 'react-router-dom';
import { RepositoryProvider, useRepository } from './contexts/RepositoryContext';
import Layout from './components/Layout';
import HomePage from './pages/HomePage';
import Dashboard from './pages/Dashboard';
import CodeExplorer from './pages/CodeExplorer';
import KnowledgeGraph from './pages/KnowledgeGraph';
import SemanticSearch from './pages/SemanticSearch';
import ImpactAnalysis from './pages/ImpactAnalysis';
import AIChat from './pages/AIChat';
import ComplexityVisualization from './pages/ComplexityVisualization';
import './App.css';

// Protected route that requires a repository to be selected
const ProtectedRoute = ({ children }) => {
  const { selectedRepositoryId } = useRepository();
  
  if (!selectedRepositoryId) {
    return <Navigate to="/" replace />;
  }
  
  return children;
};

function AppRoutes() {
  return (
    <Layout>
      <Routes>
        <Route path="/" element={<HomePage />} />
        <Route 
          path="/dashboard" 
          element={
            <ProtectedRoute>
              <Dashboard />
            </ProtectedRoute>
          } 
        />
        <Route 
          path="/code-explorer" 
          element={
            <ProtectedRoute>
              <CodeExplorer />
            </ProtectedRoute>
          } 
        />
        <Route 
          path="/knowledge-graph" 
          element={
            <ProtectedRoute>
              <KnowledgeGraph />
            </ProtectedRoute>
          } 
        />
        <Route 
          path="/semantic-search" 
          element={
            <ProtectedRoute>
              <SemanticSearch />
            </ProtectedRoute>
          } 
        />
        <Route 
          path="/impact-analysis" 
          element={
            <ProtectedRoute>
              <ImpactAnalysis />
            </ProtectedRoute>
          } 
        />
        <Route 
          path="/complexity" 
          element={
            <ProtectedRoute>
              <ComplexityVisualization />
            </ProtectedRoute>
          } 
        />
        <Route 
          path="/ai-chat" 
          element={
            <ProtectedRoute>
              <AIChat />
            </ProtectedRoute>
          } 
        />
        {/* Redirect old routes */}
        <Route path="/repository-manager" element={<Navigate to="/" replace />} />
      </Routes>
    </Layout>
  );
}

function App() {
  return (
    <Router>
      <RepositoryProvider>
        <AppRoutes />
      </RepositoryProvider>
    </Router>
  );
}

export default App;
