import { useState, useEffect, useRef } from 'react';
import * as d3 from 'd3';
import { FiGitBranch, FiMousePointer } from 'react-icons/fi';
import { useRepository } from '../contexts/RepositoryContext';
import apiClient from '../services/api';
import './KnowledgeGraph.css';

const KnowledgeGraph = () => {
  const { selectedRepositoryId, repositories } = useRepository();
  const selectedRepo = repositories.find((r) => r.id === selectedRepositoryId);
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
        params: { repository_id: selectedRepositoryId },
      });

      const entities = response.data.items || [];

      // Build nodes and links. Only include files that belong to the entities we
      // render, otherwise hundreds of unconnected file nodes push the useful
      // cluster off the canvas.
      const nodes = [];
      const links = [];
      const nodeMap = new Map();
      const limitedEntities = entities.slice(0, 50);
      const filesSet = new Set();

      limitedEntities.forEach((e) => {
        if (e.file_path) filesSet.add(e.file_path);
      });

      filesSet.forEach((filePath) => {
        const fileName = filePath.split('/').pop();
        nodes.push({
          id: filePath,
          type: 'file',
          label: fileName,
          fullPath: filePath,
        });
        nodeMap.set(filePath, true);
      });

      // Add entity nodes and CONTAINS links
      limitedEntities.forEach((e) => {
        if (!nodeMap.has(e.id)) {
          nodes.push({
            id: e.id,
            type: e.entity_type,
            label: e.name,
            file: e.file_path,
          });
          nodeMap.set(e.id, true);
        }

        if (e.file_path && nodeMap.has(e.file_path)) {
          links.push({
            source: e.file_path,
            target: e.id,
            type: 'CONTAINS',
          });
        }
      });

      // Add CALLS links only after every entity node exists, so forward
      // references are not silently dropped.
      limitedEntities.forEach((e) => {
        if (e.calls && Array.isArray(e.calls)) {
          e.calls.forEach((calledId) => {
            if (nodeMap.has(calledId)) {
              links.push({
                source: e.id,
                target: calledId,
                type: 'CALLS',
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
    const zoom = d3
      .zoom()
      .scaleExtent([0.1, 4])
      .on('zoom', (event) => {
        g.attr('transform', event.transform);
      });
    svg.call(zoom);

    const simulation = d3
      .forceSimulation(graphData.nodes)
      .force('link', d3.forceLink(graphData.links).id((d) => d.id).distance(120))
      .force('charge', d3.forceManyBody().strength(-340))
      .force('collide', d3.forceCollide().radius(34))
      .force('center', d3.forceCenter(width / 2, height / 2))
      .force('x', d3.forceX(width / 2).strength(0.04))
      .force('y', d3.forceY(height / 2).strength(0.04));

    const link = g
      .append('g')
      .selectAll('line')
      .data(graphData.links)
      .enter()
      .append('line')
      .attr('stroke', 'rgba(255, 255, 255, 0.16)')
      .attr('stroke-width', 1.2);

    const linkLabel = g
      .append('g')
      .selectAll('text')
      .data(graphData.links)
      .enter()
      .append('text')
      .attr('font-size', 9)
      .attr('font-family', "'JetBrains Mono', monospace")
      .attr('letter-spacing', '0.08em')
      .attr('fill', 'rgba(255, 255, 255, 0.34)')
      .text((d) => d.type);

    const node = g
      .append('g')
      .selectAll('g')
      .data(graphData.nodes)
      .enter()
      .append('g')
      .attr('role', 'button')
      .attr('tabindex', 0)
      .attr('aria-label', (d) => `${d.type}: ${d.label}`)
      .style('cursor', 'pointer')
      .call(
        d3
          .drag()
          .on('start', dragstarted)
          .on('drag', dragged)
          .on('end', dragended)
      );

    node
      .append('title')
      .text((d) => `${d.type}: ${d.label}`);

    node
      .append('circle')
      .attr('r', 18)
      .attr('stroke', 'rgba(255, 255, 255, 0.45)')
      .attr('stroke-width', 1.4)
      .attr('fill', (d) => {
        if (d.type === 'file') return '#ff6a3d';
        if (d.type === 'class') return '#ea2804';
        if (d.type === 'method') return '#2b9a66';
        if (d.type === 'function') return '#f4a8a0';
        return '#c58b2a';
      })
      .on('click', (event, d) => {
        setSelectedNode(d);
      });

    node
      .append('text')
      .attr('dy', 32)
      .attr('text-anchor', 'middle')
      .attr('font-size', 10)
      .attr('font-family', "'Inter', sans-serif")
      .attr('font-weight', 500)
      .attr('fill', '#fcfaf7')
      .text((d) => (d.label.length > 20 ? `${d.label.slice(0, 18)}…` : d.label));

    node.on('keydown', (event, d) => {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        setSelectedNode(d);
      }
    });

    simulation.on('tick', () => {
      // Keep the simulation inside the canvas so labels and nodes never clip.
      const padX = 48;
      const padY = 40;
      graphData.nodes.forEach((d) => {
        d.x = Math.max(padX, Math.min(width - padX, d.x));
        d.y = Math.max(padY, Math.min(height - padY, d.y));
      });

      link
        .attr('x1', (d) => d.source.x)
        .attr('y1', (d) => d.source.y)
        .attr('x2', (d) => d.target.x)
        .attr('y2', (d) => d.target.y);

      linkLabel.attr('x', (d) => (d.source.x + d.target.x) / 2).attr('y', (d) => (d.source.y + d.target.y) / 2);

      node.attr('transform', (d) => `translate(${d.x},${d.y})`);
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
      <header className="page-header">
        <div className="page-heading">
          <span className="eyebrow">
            <FiGitBranch size={13} />
            Graph grounded
          </span>
          <h1 className="page-title">Knowledge graph</h1>
          <p className="page-subtitle">
            Explore files, classes, and functions as a connected map. Drag to rearrange, scroll to
            zoom, and select a node to inspect its relationships.
          </p>
        </div>
      </header>

      <div className="graph-workspace">
        <div className="graph-container glass-dark">
          {loading ? (
            <div className="graph-state">
              <div className="loading-message graph-loading">Loading graph data…</div>
            </div>
          ) : graphData.nodes.length === 0 ? (
            <div className="graph-state">
              <FiGitBranch size={30} />
              <p>
                {selectedRepositoryId
                  ? 'No entities found. Index this repository first.'
                  : 'Select a repository to view the knowledge graph.'}
              </p>
            </div>
          ) : (
            <svg ref={svgRef} width="100%" height="100%" role="img" aria-label="Interactive repository knowledge graph" />
          )}

          <div className="graph-legend" aria-hidden="true">
            <span>
              <i style={{ background: '#ff6a3d' }} /> File
            </span>
            <span>
              <i style={{ background: '#ea2804' }} /> Class
            </span>
            <span>
              <i style={{ background: '#2b9a66' }} /> Method
            </span>
            <span>
              <i style={{ background: '#f4a8a0' }} /> Function
            </span>
          </div>
        </div>

        <aside className="graph-info-panel glass" aria-label="Graph details">
          <div className="graph-info-head">
            <span className="panel-kicker">Selection</span>
            <h3>Graph details</h3>
          </div>

          <div className="graph-repo">
            <span className="graph-repo-label">Repository</span>
            <strong>{selectedRepo?.name || selectedRepositoryId || 'None selected'}</strong>
          </div>

          <div className="graph-stats">
            <div className="graph-stat">
              <span className="graph-stat-value">{graphData.nodes.length}</span>
              <span className="graph-stat-label">Nodes</span>
            </div>
            <div className="graph-stat">
              <span className="graph-stat-value">{graphData.links.length}</span>
              <span className="graph-stat-label">Relationships</span>
            </div>
          </div>

          {selectedNode ? (
            <div className="node-details">
              <div className="node-title">
                <span className="node-type-dot" data-type={selectedNode.type} aria-hidden="true" />
                <strong>{selectedNode.label}</strong>
              </div>

              <dl className="node-meta">
                <div>
                  <dt>Type</dt>
                  <dd>{selectedNode.type.toUpperCase()}</dd>
                </div>
                {selectedNode.file && (
                  <div>
                    <dt>File</dt>
                    <dd title={selectedNode.file}>{selectedNode.file.split('/').pop()}</dd>
                  </div>
                )}
                {selectedNode.fullPath && (
                  <div>
                    <dt>Path</dt>
                    <dd className="node-path" title={selectedNode.fullPath}>
                      {selectedNode.fullPath}
                    </dd>
                  </div>
                )}
              </dl>

              <div className="relationships-section">
                <h4>Connections</h4>
                {graphData.links.filter((l) => l.source.id === selectedNode.id || l.target.id === selectedNode.id).length === 0 ? (
                  <div className="no-relationships">No direct relationships</div>
                ) : (
                  graphData.links
                    .filter((l) => l.source.id === selectedNode.id || l.target.id === selectedNode.id)
                    .slice(0, 10)
                    .map((link, idx) => (
                      <div key={idx} className="relationship-item">
                        <span className="relationship-type">{link.type}</span>
                        {link.source.id === selectedNode.id
                          ? `→ ${link.target.label || link.target.id}`
                          : `← ${link.source.label || link.source.id}`}
                      </div>
                    ))
                )}
              </div>
            </div>
          ) : (
            <div className="graph-hint">
              <FiMousePointer size={20} />
              <p>Click any node in the graph to view its type, source file, and direct relationships.</p>
            </div>
          )}
        </aside>
      </div>
    </div>
  );
};

export default KnowledgeGraph;
