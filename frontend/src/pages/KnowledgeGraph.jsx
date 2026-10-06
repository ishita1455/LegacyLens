import { useState, useEffect, useRef } from 'react';
import * as d3 from 'd3';
import { useRepository } from '../contexts/RepositoryContext';
import apiClient from '../services/api';
import './KnowledgeGraph.css';

const KnowledgeGraph = () => {
  const { selectedRepositoryId, repositories } = useRepository();
  const selectedRepo = repositories.find(r => r.id === selectedRepositoryId);
  const svgRef = useRef();
  const [selectedNode, setSelectedNode] = useState(null);
  const [graphData, setGraphData] = useState({ nodes: [], links: [] });
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (selectedRepositoryId) {
      loadGraphData();
    } else {
      setGraphData({ nodes: [], links: [] });
      setSelectedNode(null);
    }
  }, [selectedRepositoryId]);

  const loadGraphData = async () => {
    setLoading(true);
    try {
      const response = await apiClient.get('/graph/entities', {
        params: { repository_id: selectedRepositoryId }
      });
      
      const entities = response.data.items || [];
      
      // Build nodes and links
      const nodes = [];
      const links = [];
      const nodeMap = new Map();
      
      // Add file nodes
      const filesSet = new Set();
      entities.forEach(e => {
        if (e.file_path && !filesSet.has(e.file_path)) {
          filesSet.add(e.file_path);
          const fileName = e.file_path.split('/').pop();
          nodes.push({ 
            id: e.file_path, 
            type: 'file', 
            label: fileName,
            fullPath: e.file_path 
          });
          nodeMap.set(e.file_path, true);
        }
      });
      
      // Add entity nodes and CONTAINS links (limit to top entities)
      entities.slice(0, 50).forEach(e => {
        if (!nodeMap.has(e.id)) {
          nodes.push({
            id: e.id,
            type: e.entity_type,
            label: e.name,
            file: e.file_path
          });
          nodeMap.set(e.id, true);
        }
        
        // Link file to entity
        if (e.file_path && nodeMap.has(e.file_path)) {
          links.push({
            source: e.file_path,
            target: e.id,
            type: 'CONTAINS'
          });
        }
        
        // Add CALLS links
        if (e.calls && Array.isArray(e.calls)) {
          e.calls.forEach(calledId => {
            if (nodeMap.has(calledId)) {
              links.push({
                source: e.id,
                target: calledId,
                type: 'CALLS'
              });
            }
          });
        }
      });
      
      setGraphData({ nodes, links });
    } catch (err) {
      console.error('Failed to load graph data:', err);
      setGraphData({ nodes: [], links: [] });
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!svgRef.current || graphData.nodes.length === 0) return;

    const svg = d3.select(svgRef.current);
    svg.selectAll('*').remove();

    const width = svgRef.current.clientWidth;
    const height = svgRef.current.clientHeight;

    // Step 1: Create container group for all visualization elements
    const g = svg.append('g');

    // Step 2: Create and attach zoom behavior
    const zoom = d3.zoom()
      .scaleExtent([0.1, 4])
      .on('zoom', (event) => {
        g.attr('transform', event.transform);
      });
    svg.call(zoom);

    const simulation = d3.forceSimulation(graphData.nodes)
      .force('link', d3.forceLink(graphData.links).id(d => d.id).distance(150))
      .force('charge', d3.forceManyBody().strength(-500))
      .force('center', d3.forceCenter(width / 2, height / 2));

    const link = g.append('g')
      .selectAll('line')
      .data(graphData.links)
      .enter().append('line')
      .attr('stroke', '#4a5568')
      .attr('stroke-width', 2);

    const linkLabel = g.append('g')
      .selectAll('text')
      .data(graphData.links)
      .enter().append('text')
      .attr('font-size', 10)
      .attr('fill', '#718096')
      .text(d => d.type);

    const node = g.append('g')
      .selectAll('g')
      .data(graphData.nodes)
      .enter().append('g')
      .call(d3.drag()
        .on('start', dragstarted)
        .on('drag', dragged)
        .on('end', dragended));

    node.append('circle')
      .attr('r', 25)
      .attr('fill', d => {
        if (d.type === 'file') return '#4299e1';
        if (d.type === 'class') return '#9f7aea';
        if (d.type === 'method') return '#48bb78';
        if (d.type === 'function') return '#ed8936';
        return '#ed8936';
      })
      .on('click', (event, d) => {
        setSelectedNode(d);
      });

    node.append('text')
      .attr('dy', 40)
      .attr('text-anchor', 'middle')
      .attr('font-size', 12)
      .attr('fill', '#e2e8f0')
      .text(d => d.label);

    simulation.on('tick', () => {
      link
        .attr('x1', d => d.source.x)
        .attr('y1', d => d.source.y)
        .attr('x2', d => d.target.x)
        .attr('y2', d => d.target.y);

      linkLabel
        .attr('x', d => (d.source.x + d.target.x) / 2)
        .attr('y', d => (d.source.y + d.target.y) / 2);

      node.attr('transform', d => `translate(${d.x},${d.y})`);
    });

    function dragstarted(event) {
      if (!event.active) simulation.alphaTarget(0.3).restart();
      event.subject.fx = event.subject.x;
      event.subject.fy = event.subject.y;
    }

    function dragged(event) {
      event.subject.fx = event.x;
      event.subject.fy = event.y;
    }

    function dragended(event) {
      if (!event.active) simulation.alphaTarget(0);
      event.subject.fx = null;
      event.subject.fy = null;
    }
  }, [graphData]);

  return (
    <div className="knowledge-graph-page">
      <div className="graph-container">
        {loading ? (
          <div className="loading-message">Loading graph data...</div>
        ) : graphData.nodes.length === 0 ? (
          <div className="no-data">
            {selectedRepositoryId 
              ? 'No entities found. Please index this repository first.' 
              : 'Select a repository to view the knowledge graph.'}
          </div>
        ) : (
          <svg ref={svgRef} width="100%" height="100%"></svg>
        )}
      </div>

      <div className="graph-info-panel">
        <h3>Knowledge Graph</h3>
        <div className="repo-info">
          <strong>Repository:</strong> {selectedRepo?.name || selectedRepositoryId || 'None selected'}
        </div>
        <div className="graph-stats">
          <div className="stat-item">
            <span className="stat-label">Nodes:</span>
            <span className="stat-value">{graphData.nodes.length}</span>
          </div>
          <div className="stat-item">
            <span className="stat-label">Relationships:</span>
            <span className="stat-value">{graphData.links.length}</span>
          </div>
        </div>
        
        {selectedNode ? (
          <div className="node-details">
            <h4>Selected Node</h4>
            <div className="node-detail-item">
              <strong>{selectedNode.label}</strong>
            </div>
            <div className="node-detail-item">
              <span className="detail-label">Type:</span>
              <span className="detail-value">{selectedNode.type.toUpperCase()}</span>
            </div>
            {selectedNode.file && (
              <div className="node-detail-item">
                <span className="detail-label">File:</span>
                <span className="detail-value">{selectedNode.file}</span>
              </div>
            )}
            {selectedNode.fullPath && (
              <div className="node-detail-item">
                <span className="detail-label">Path:</span>
                <span className="detail-value" style={{ fontSize: '11px' }}>{selectedNode.fullPath}</span>
              </div>
            )}
            <div className="relationships-section">
              <h4>CONNECTIONS</h4>
              {graphData.links.filter(l => l.source.id === selectedNode.id || l.target.id === selectedNode.id).length === 0 ? (
                <div className="no-relationships">No direct relationships</div>
              ) : (
                graphData.links
                  .filter(l => l.source.id === selectedNode.id || l.target.id === selectedNode.id)
                  .slice(0, 10)
                  .map((link, idx) => (
                    <div key={idx} className="relationship-item">
                      {link.source.id === selectedNode.id 
                        ? `• ${link.type} → ${link.target.label || link.target.id}`
                        : `• ${link.type} ← ${link.source.label || link.source.id}`
                      }
                    </div>
                  ))
              )}
            </div>
          </div>
        ) : (
          <p className="no-selection">Click any node in the graph visualization to view its relationships.</p>
        )}
      </div>
    </div>
  );
};

export default KnowledgeGraph;
