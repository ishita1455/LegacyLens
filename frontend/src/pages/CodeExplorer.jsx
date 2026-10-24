import { useState, useEffect } from 'react';
import { FiFolder, FiFile, FiChevronRight, FiChevronDown, FiCode } from 'react-icons/fi';
import { useRepository } from '../contexts/RepositoryContext';
import apiClient from '../services/api';
import Editor from '@monaco-editor/react';
import './CodeExplorer.css';

// Helper function to clean file paths by removing /projects/{repoName}/ prefix
const cleanFilePath = (filePath) => {
  if (!filePath) return filePath;
  return filePath.replace(/^\/projects\/[^\/]+\//, '');
};

const CodeExplorer = () => {
  const { selectedRepositoryId, repositories } = useRepository();
  const selectedRepo = repositories.find((r) => r.id === selectedRepositoryId);

  const [selectedFile, setSelectedFile] = useState(null);
  const [expandedFolders, setExpandedFolders] = useState([]);
  const [fileTree, setFileTree] = useState({});
  const [codeContent, setCodeContent] = useState('');
  const [codeInfo, setCodeInfo] = useState({ classes: [], functions: [], imports: [], calledFunctions: [] });
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (selectedRepositoryId) {
      loadFileTree();
    } else {
      setFileTree({});
      setSelectedFile(null);
      setCodeContent('');
      setCodeInfo({ classes: [], functions: [], imports: [], calledFunctions: [] });
    }
  }, [selectedRepositoryId]);

  const loadFileTree = async () => {
    setLoading(true);
    try {
      const response = await apiClient.get('/graph/entities', {
        params: { repository_id: selectedRepositoryId },
      });

      const entities = response.data.items || [];

      // Build file tree from entities
      const tree = {};
      const filesSet = new Set();

      entities.forEach((entity) => {
        if (entity.file_path) {
          // Clean the file path before adding to filesSet
          const cleanedPath = cleanFilePath(entity.file_path);
          filesSet.add(cleanedPath);
        }
      });

      // Convert flat file list to tree structure
      const repoName = selectedRepo?.name || selectedRepositoryId || 'repository';
      tree[repoName] = { type: 'folder', children: {} };

      filesSet.forEach((filePath) => {
        const parts = filePath.split('/').filter((p) => p);
        let current = tree[repoName].children;

        parts.forEach((part, idx) => {
          if (idx === parts.length - 1) {
            // File
            current[part] = { type: 'file', path: filePath };
          } else {
            // Folder
            if (!current[part]) {
              current[part] = { type: 'folder', children: {} };
            }
            current = current[part].children;
          }
        });
      });

      setFileTree(tree);

      // Auto-select first file
      if (filesSet.size > 0) {
        const firstFile = Array.from(filesSet)[0];
        setSelectedFile(firstFile);
        loadFileContent(firstFile);
      }
    } catch (err) {
      console.error('Failed to load file tree:', err);
      setFileTree({});
    } finally {
      setLoading(false);
    }
  };

  const loadFileContent = async (filePath) => {
    try {
      const response = await apiClient.get('/graph/entities', {
        params: { repository_id: selectedRepositoryId },
      });

      const entities = response.data.items || [];

      // Get entities for this file - clean the entity paths for comparison
      const fileEntities = entities.filter((e) => cleanFilePath(e.file_path) === filePath);

      // Extract info
      const classes = fileEntities.filter((e) => e.entity_type === 'class');
      const functions = fileEntities.filter((e) => e.entity_type === 'function' || e.entity_type === 'method');

      setCodeInfo({
        classes: classes.map((c) => ({ name: c.name })),
        functions: functions.map((f) => ({ name: f.name, detail: f.name })),
        imports: [],
        calledFunctions: [],
      });

      // Set placeholder content
      setCodeContent(
        `# ${filePath}\n\n# File content not available in current view.\n# Entities found in this file:\n\n` +
          classes
            .map((c) => `class ${c.name}:\n    # ${c.entity_type} at line ${c.start_line}\n    pass\n`)
            .join('\n') +
          functions
            .map(
              (f) => `\ndef ${f.name}():\n    # ${f.entity_type} at line ${f.start_line}-${f.end_line}\n    pass\n`
            )
            .join('\n')
      );
    } catch (err) {
      console.error('Failed to load file content:', err);
      setCodeContent('# Error loading file content');
    }
  };

  const toggleFolder = (path) => {
    setExpandedFolders((prev) =>
      prev.includes(path) ? prev.filter((p) => p !== path) : [...prev, path]
    );
  };

  const handleFileClick = (filePath) => {
    setSelectedFile(filePath);
    loadFileContent(filePath);
  };

  const renderFileTree = (tree, path = '') => {
    return Object.entries(tree).map(([name, node]) => {
      const currentPath = path ? `${path}/${name}` : name;
      const isExpanded = expandedFolders.includes(currentPath);

      if (node.type === 'folder') {
        return (
          <div key={currentPath} className="folder-item">
            <button
              type="button"
              className="folder-header"
              onClick={() => toggleFolder(currentPath)}
              aria-expanded={isExpanded}
            >
              {isExpanded ? <FiChevronDown size={15} /> : <FiChevronRight size={15} />}
              <FiFolder size={15} className="folder-icon" />
              <span className="tree-label">{name}</span>
            </button>
            {isExpanded && node.children && (
              <div className="folder-children">{renderFileTree(node.children, currentPath)}</div>
            )}
          </div>
        );
      }

      return (
        <button
          key={currentPath}
          type="button"
          className={`file-item ${selectedFile === node.path ? 'active' : ''}`}
          onClick={() => handleFileClick(node.path)}
          aria-current={selectedFile === node.path ? 'true' : undefined}
          title={node.path}
        >
          <FiFile size={15} />
          <span className="tree-label">{name}</span>
        </button>
      );
    });
  };

  const getLanguageFromFile = (filePath) => {
    if (!filePath) return 'python';
    if (filePath.endsWith('.py')) return 'python';
    if (filePath.endsWith('.java')) return 'java';
    if (filePath.endsWith('.js') || filePath.endsWith('.jsx')) return 'javascript';
    if (filePath.endsWith('.ts') || filePath.endsWith('.tsx')) return 'typescript';
    return 'python';
  };

  const language = getLanguageFromFile(selectedFile);

  return (
    <div className="code-explorer">
      <aside className="explorer-sidebar glass" aria-label="Repository file tree">
        <div className="explorer-header">
          <span className="panel-kicker">Explorer</span>
          <h3 title={selectedRepo?.name || selectedRepositoryId || 'No repository selected'}>
            {selectedRepo?.name || selectedRepositoryId || 'No repository selected'}
          </h3>
        </div>

        <nav className="file-tree" aria-label="Repository files">
          {loading ? (
            <div className="loading-message">Loading files…</div>
          ) : Object.keys(fileTree).length === 0 ? (
            <div className="explorer-empty">
              <FiFolder size={22} />
              <span>
                {selectedRepositoryId
                  ? 'No files found. Index this repository first.'
                  : 'Select a repository to explore its files.'}
              </span>
            </div>
          ) : (
            renderFileTree(fileTree)
          )}
        </nav>
      </aside>

      <section className="code-viewer glass-dark" aria-label="Code viewer">
        <div className="file-header">
          <FiFile size={15} />
          <span className="file-path">{selectedFile || 'Select a file'}</span>
          {selectedFile && <span className="file-language">{language}</span>}
        </div>

        <div className="editor-container">
          {selectedFile ? (
            <Editor
              height="100%"
              language={language}
              value={codeContent}
              theme="vs-dark"
              loading={<div className="editor-loading">Loading editor…</div>}
              options={{
                readOnly: true,
                minimap: { enabled: false },
                fontSize: 14,
                fontFamily: "'JetBrains Mono', 'Cascadia Code', Consolas, monospace",
                fontLigatures: true,
                lineNumbers: 'on',
                scrollBeyondLastLine: false,
                padding: { top: 18, bottom: 18 },
                smoothScrolling: true,
                renderLineHighlight: 'all',
                overviewRulerBorder: false,
                scrollbar: { verticalScrollbarSize: 8, horizontalScrollbarSize: 8 },
              }}
            />
          ) : (
            <div className="no-file-selected">
              <FiCode size={26} />
              <span>Select a file to view its content</span>
            </div>
          )}
        </div>
      </section>

      <aside className="code-info-panel glass" aria-label="File structure">
        <div className="info-panel-head">
          <span className="panel-kicker">Structure</span>
          <span className="count-pill">{codeInfo.classes.length + codeInfo.functions.length}</span>
        </div>

        <div className="info-section">
          <h4>Classes</h4>
          {codeInfo.classes.length === 0 ? (
            <div className="no-items">No classes found</div>
          ) : (
            codeInfo.classes.map((cls, idx) => (
              <div key={idx} className="info-item">
                <span className="keyword">class</span>
                <span className="entity-name">{cls.name}</span>
              </div>
            ))
          )}
        </div>

        <div className="info-section">
          <h4>Functions</h4>
          {codeInfo.functions.length === 0 ? (
            <div className="no-items">No functions found</div>
          ) : (
            codeInfo.functions.map((func, idx) => (
              <div key={idx} className="info-item">
                <span className="keyword">def</span>
                <span className="entity-name">{func.name}</span>
              </div>
            ))
          )}
        </div>

        {codeInfo.imports.length > 0 && (
          <div className="info-section">
            <h4>Imports</h4>
            {codeInfo.imports.map((imp, idx) => (
              <div key={idx} className="info-item import">
                {imp.module}
              </div>
            ))}
          </div>
        )}

        {codeInfo.calledFunctions.length > 0 && (
          <div className="info-section">
            <h4>Called functions</h4>
            {codeInfo.calledFunctions.map((func, idx) => (
              <div key={idx} className="info-item">
                {func}
              </div>
            ))}
          </div>
        )}
      </aside>
    </div>
  );
};

export default CodeExplorer;
