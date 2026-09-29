import { createContext, useContext, useState, useEffect } from 'react';
import { listRepositories } from '../services/api';

const RepositoryContext = createContext();

export const useRepository = () => {
  const context = useContext(RepositoryContext);
  if (!context) {
    throw new Error('useRepository must be used within a RepositoryProvider');
  }
  return context;
};

export const RepositoryProvider = ({ children }) => {
  const [selectedRepositoryId, setSelectedRepositoryId] = useState(null);
  const [repositories, setRepositories] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    loadRepositories();
  }, []);

  const loadRepositories = async () => {
    try {
      setLoading(true);
      setError(null);
      const repos = await listRepositories();
      setRepositories(repos);
      
      // Auto-select first repository if none selected
      if (!selectedRepositoryId && repos.length > 0) {
        setSelectedRepositoryId(repos[0].id);
      }
    } catch (err) {
      console.error('Failed to load repositories:', err);
      setError('Failed to load repositories');
    } finally {
      setLoading(false);
    }
  };

  const refreshRepositories = () => {
    loadRepositories();
  };

  const value = {
    selectedRepositoryId,
    setSelectedRepositoryId,
    repositories,
    loading,
    error,
    refreshRepositories,
  };

  return (
    <RepositoryContext.Provider value={value}>
      {children}
    </RepositoryContext.Provider>
  );
};
