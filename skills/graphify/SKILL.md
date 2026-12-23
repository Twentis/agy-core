---
name: graphify
description: "Build, navigate, and maintain a codebase knowledge graph using Graphify. Supports architecture queries (/graphify query), dependency paths (/graphify path), blast-radius analysis (/graphify affected), architectural hubs (/graphify god-nodes), and MCP server tools."
---

# Graphify: Codebase Knowledge Graph & GraphRAG

Graphify turns any directory of code, documentation, diagrams, and specs into a structured knowledge graph. Instead of blind grep across thousands of files, Graphify lets agents query abstractions, trace call paths, compute blast radius before refactoring, and spot central architectural hubs (`god-nodes`).

---

## 1. Quick Start & `/graphify` Commands

```bash
# Build graph for the current directory
/graphify

# Build graph for a specific folder
/graphify ./src

# Build graph from a remote GitHub repository
/graphify https://github.com/owner/repo

# Semantic query against an existing graph (GraphRAG)
/graphify query "Where and how is auth configuration initialized?"

# Shortest dependency path between two components
/graphify path "AuthService" "DatabasePool"

# Detailed node inspection and connections
/graphify explain "UserSessionManager"

# Blast radius (what breaks when a symbol changes)
graphify affected "OrderController"

# Architectural hubs (god-nodes)
graphify god-nodes --top 10

# Incremental update after edits (AST, 0 LLM tokens)
graphify update .
```

---

## 2. Building the Knowledge Graph

### Extraction Modes

1. **Fast Code Mode (Tree-Sitter AST, 0 API tokens):**
   ```bash
   graphify extract . --code-only
   ```
   Ideal for instant indexing of Python, TypeScript, JavaScript, Go, Rust, Java, C++, C#, Kotlin, Ruby, Swift, PHP, and more. Runs locally in seconds.

2. **Standard Mode (AST + semantic docs extraction):**
   ```bash
   graphify .
   ```
   Builds the local AST code graph and extracts relationships from `.md`, `.txt`, `.pdf`, and other documents.

3. **Deep Mode (`--mode deep`):**
   ```bash
   graphify . --mode deep
   ```
   Extracts richer inferred logical links (`INFERRED`) between distant modules.

4. **External GitHub Repositories:**
   ```bash
   graphify clone https://github.com/owner/repo
   graphify https://github.com/owner/repo --branch main
   ```
   Clones the repository into cache and builds a standalone graph.

---

## 3. Graph Navigation & Queries (GraphRAG)

Once `graphify-out/graph.json` exists, prefer graph queries for codebase questions:

### A. Semantic Search (`graphify query`)
```bash
graphify query "<question>" [--dfs] [--budget 2000] [--depth 2] [--seed <node>]
```
- **BFS (default):** broad overview of nearest neighbors (e.g., "Which components participate in payments?").
- **DFS (`--dfs`):** trace long call chains (e.g., "How does a webhook event reach the database?").
- `--budget N`: cap response size in tokens (default `2000`).
- `--seed <node>`: force a specific starting node (file, symbol, or class name).

### B. Shortest Path (`graphify path`)
```bash
graphify path "ClassA" "ClassB" [--directed | --undirected]
```
Finds the shortest chain of calls, imports, or dependencies connecting two entities.

### C. Entity Inspection (`graphify explain`)
```bash
graphify explain "SymbolOrModule" [--all]
```
Prints the node's role, type, source file, and ranked incoming/outgoing relationships.

### D. Blast Radius (`graphify affected`)
```bash
graphify affected "TargetClass" [--depth 2] [--relation calls]
```
**Run before non-trivial refactors.** Performs reverse traversal to list components, controllers, services, and tests affected by changing `TargetClass`.

### E. Architectural Hubs (`graphify god-nodes`)
```bash
graphify god-nodes [--top 10] [--json]
```
Finds central nodes with the highest degree centrality to quickly reveal the backbone of an unfamiliar project.

---

## 4. Graph Lifecycle & Sync

- **Incremental update after edits:**
  ```bash
  graphify update .
  ```
  Re-indexes only changed and new files via local AST in milliseconds (no API calls or tokens).
- **Force update after deletions:**
  ```bash
  graphify update . --force
  ```
  Use after deleting files or major restructures.
- **Background watching:**
  ```bash
  graphify watch .
  ```
  Rebuilds automatically on file save.
- **Git Hooks:**
  ```bash
  graphify hook install
  ```
  Installs `post-commit`, `post-checkout`, and `post-merge` hooks for automatic background sync.

---

## 5. Exports & Visualizations

| Command | Output | Purpose |
| :--- | :--- | :--- |
| `graphify export html` | `graphify-out/graph.html` | Interactive 2D/3D graph (D3 / Cytoscape) |
| `graphify export callflow-html` | `graphify-out/callflow.html` | Mermaid architecture and call-flow diagrams |
| `graphify export wiki` | `graphify-out/wiki/index.md` | Structured Markdown wiki for agents |
| `graphify export obsidian` | Notes folder + Canvas | Visual graph for Obsidian |
| `graphify export svg` | `graphify-out/graph.svg` | Vector diagram for docs and PRs |
| `graphify export neo4j` | `graphify-out/cypher.txt` | Export for Neo4j / FalkorDB |

---

## 6. MCP Server (Model Context Protocol)

`graphifyy[mcp]` provides an MCP server configured in `mcp_config.json`:

```json
{
  "mcpServers": {
    "graphify": {
      "command": "graphify-mcp",
      "args": []
    }
  }
}
```

### Available MCP Tools
1. `query_graph(query, mode, budget, seed, project_path)` — BFS/DFS graph traversal.
2. `shortest_path(source, target, directed, project_path)` — shortest path between two nodes.
3. `get_node(node, project_path)` — detailed node info.
4. `get_neighbors(node, project_path)` — immediate neighbors and edges.
5. `get_community(community_id, project_path)` — all nodes in a community/cluster.
6. `god_nodes(top_n, project_path)` — most connected nodes in the graph.
7. `graph_stats(project_path)` — graph metrics (nodes, edges, clusters, confidence).
8. `list_prs()` / `get_pr_impact(pr_number)` / `triage_prs()` — PR impact analysis.

---

## 7. References

Detailed guides in `references/`:
- [query.md](references/query.md) — query formulation, BFS/DFS algorithms, vocab filtering.
- [update.md](references/update.md) — incremental AST updates and `--force`.
- [exports.md](references/exports.md) — HTML, SVG, Neo4j, and Obsidian export formats.
- [hooks.md](references/hooks.md) — git hook setup and lifecycle.
- [github-and-merge.md](references/github-and-merge.md) — merging graphs across repos and cross-repo analysis.
- [add-watch.md](references/add-watch.md) — `watch` mode and `add` sources.
- [extraction-spec.md](references/extraction-spec.md) — node/edge schema and confidence tags (`EXTRACTED`, `INFERRED`, `AMBIGUOUS`).
