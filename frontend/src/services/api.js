import axios from 'axios';

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000';

const apiClient = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    'Content-Type': 'application/json',
  },
});

// Health checks
export const checkHealth = async () => {
  const response = await apiClient.get('/health');
  return response.data;
};

export const checkNeo4jHealth = async () => {
  const response = await apiClient.get('/health/neo4j');
  return response.data;
};

// Repository endpoints
export const listRepositories = async () => {
  const response = await apiClient.get('/repositories/');
  return response.data;
};

export const createRepository = async (repositoryId, name, description = '') => {
  const response = await apiClient.post('/repositories/', {
    repository_id: repositoryId,
    name: name || repositoryId,
    description,
  });
  return response.data;
};

export const getRepository = async (repositoryId) => {
  const response = await apiClient.get(`/repositories/${repositoryId}`);
  return response.data;
};

export const getRepositoryFiles = async (repositoryId) => {
  const response = await apiClient.get(`/repositories/${repositoryId}/files`);
  return response.data;
};

export const cloneGitHubRepository = async (githubUrl, destinationPath, repositoryId = null, branch = null) => {
  const response = await apiClient.post('/repositories/clone', {
    github_url: githubUrl,
    destination_path: destinationPath,
    repository_id: repositoryId,
    branch: branch,
  });
  return response.data;
};
export const indexRepository = async (repositoryId, repositoryPath, name = '', description = '') => {
  // First, try to create the repository (ignore error if it already exists)
  try {
    await createRepository(repositoryId, name, description);
  } catch (error) {
    // 409 Conflict means it already exists, which is fine
    if (error.response?.status !== 409) {
      throw error;
    }
  }

  // Now index the repository (backend handles path translation)
  const response = await apiClient.post(`/repositories/${repositoryId}/index`, {
    repository_path: repositoryPath,
  });
  return response.data;
};

export const reindexRepository = async (repositoryId, repositoryPath) => {
  // Backend handles path translation automatically
  const response = await apiClient.post(`/repositories/${repositoryId}/reindex`, {
    repository_path: repositoryPath,
  });
  return response.data;
};

export const deleteRepository = async (repositoryId) => {
  const response = await apiClient.delete(`/repositories/${repositoryId}`);
  return response.data;
};

export const getIndexingStatus = async (repositoryId) => {
  const response = await apiClient.get(`/repositories/${repositoryId}/index/status`);
  return response.data;
};

// Graph endpoints
export const listEntities = async (repositoryId = null) => {
  const params = {};
  if (repositoryId) {
    params.repository_id = repositoryId;
  }
  const response = await apiClient.get('/graph/entities', { params });
  return response.data;
};

export const getEntity = async (entityId) => {
  const response = await apiClient.get(`/graph/entity/${entityId}`);
  return response.data;
};

export const getEntityContext = async (entityId, depth = 2) => {
  const response = await apiClient.get(`/graph/entity/${entityId}/context`, {
    params: { depth },
  });
  return response.data;
};

export const getCallers = async (entityId) => {
  const response = await apiClient.get(`/graph/entity/${entityId}/callers`);
  return response.data;
};

export const getCallees = async (entityId) => {
  const response = await apiClient.get(`/graph/entity/${entityId}/callees`);
  return response.data;
};

export const getDependencies = async (entityId) => {
  const response = await apiClient.get(`/graph/entity/${entityId}/dependencies`);
  return response.data;
};

export const getDependents = async (entityId) => {
  const response = await apiClient.get(`/graph/entity/${entityId}/dependents`);
  return response.data;
};

// Search endpoints
export const searchByName = async (name) => {
  const response = await apiClient.get(`/search/name/${name}`);
  return response.data;
};

export const searchEntities = async (query) => {
  const response = await apiClient.get('/search/entities', {
    params: { q: query },
  });
  return response.data;
};

export const semanticSearch = async (query, limit = 10, depth = 1, repositoryId = null) => {
  const params = { q: query, limit, depth };
  if (repositoryId) {
    params.repository_id = repositoryId;
  }
  const response = await apiClient.get('/search/semantic', { params });
  return response.data;
};

// Explanation endpoints
export const explainEntity = async (entityId, query = '', depth = 2, limit = 5, repositoryId = null) => {
  const response = await apiClient.post(`/explain/${entityId}`, {
    query,
    depth,
    limit,
    repository_id: repositoryId,
  });
  return response.data;
};

export const extractBusinessRules = async (entityId, depth = 2, limit = 10, repositoryId = null) => {
  const response = await apiClient.post(`/explain/${entityId}/business-rules`, {
    depth,
    limit,
    repository_id: repositoryId,
  });
  return response.data;
};

export const analyzeChangeImpact = async (entityId, depth = 3, limit = 15, repositoryId = null) => {
  const response = await apiClient.post(`/explain/${entityId}/change-impact`, {
    depth,
    limit,
    repository_id: repositoryId,
  });
  return response.data;
};

export default apiClient;



/**
 * Open an SSE stream for live indexing progress.
 * @param {string} repositoryId
 * @param {string} repositoryPath
 * @param {function} onEvent - called for each stage update
 * @param {function} onError - called on stream error
 * @returns {EventSource}
 */
export const openIndexingStream = (repositoryId, repositoryPath, onEvent, onError) => {
  const url = `${API_BASE_URL}/repositories/${repositoryId}/index/progress?repository_path=${encodeURIComponent(repositoryPath)}`;

  const es = new EventSource(url);

  es.onmessage = (e) => {
    try {
      const event = JSON.parse(e.data);
      onEvent(event);
      if (event.stage === 'complete' || event.stage === 'error') {
        es.close();
      }
    } catch (parseErr) {
      onError('Failed to parse progress event');
      es.close();
    }
  };

  es.onerror = () => {
    onError('Connection to server was lost');
    es.close();
  };

  return es;
};