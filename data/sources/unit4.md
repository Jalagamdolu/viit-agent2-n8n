# Unit 4: Graphs (synthetic notes for SYN-CS301)

## Graph terminology and representations

A **graph** G = (V, E) is a set of vertices V and a set of edges E, where each edge connects two vertices. We write n = |V| and e = |E|.

- **Undirected graph**: an edge (u, v) can be travelled both ways. **Directed graph (digraph)**: each edge u -> v has a direction.
- **Weighted graph**: each edge carries a number (cost, distance).
- **Degree**: number of edges at a vertex. In a digraph, **in-degree** counts incoming edges and **out-degree** outgoing ones.
- **Path**: a sequence of vertices joined by edges. **Cycle**: a path that starts and ends at the same vertex with no other repeated vertex.
- **Connected graph**: an undirected graph with a path between every pair of vertices.
- **Spanning tree**: a subgraph that includes all n vertices, is connected and has no cycles; it has exactly n - 1 edges.

**Representations.**
- **Adjacency matrix**: an n x n array where A[i][j] = 1 (or the weight) if there is an edge from i to j, else 0. Space **O(n^2)**. Checking whether an edge exists is O(1). For an undirected graph the matrix is symmetric.
- **Adjacency list**: for each vertex, a list of its neighbours. Space **O(n + e)**. Listing the neighbours of v takes O(degree(v)).

Use an adjacency list for **sparse** graphs (e much smaller than n^2) and a matrix for **dense** graphs or when fast edge lookup matters.

**Example.** Undirected graph on A, B, C, D, E with edges A-B, A-C, B-D, C-D, D-E. Adjacency list: A: B, C; B: A, D; C: A, D; D: B, C, E; E: D. The matrix has 25 cells with 10 ones (each edge appears twice).

## Breadth-first search

**Breadth-first search (BFS)** visits vertices in order of their distance (number of edges) from the start vertex: first the start, then all its neighbours, then their unvisited neighbours, and so on. BFS uses a **queue** and a **visited** array.

**Algorithm.**
1. Mark the start vertex s visited and enqueue it.
2. While the queue is not empty: dequeue u and output it; for each neighbour v of u, if v is not visited, mark v visited and enqueue v.

Time is **O(n + e)** with an adjacency list and **O(n^2)** with an adjacency matrix. In an unweighted graph, BFS finds the shortest path (fewest edges) from s to every reachable vertex. It is also used to find connected components and to test whether a graph is bipartite.

**Worked example.** Undirected edges A-B, A-C, B-D, C-D, C-E, D-F; start A; neighbours taken in alphabetical order.

| Step | Dequeued | Newly visited | Queue after |
|---|---|---|---|
| 0 | - | A | A |
| 1 | A | B, C | B C |
| 2 | B | D | C D |
| 3 | C | E (D already visited) | D E |
| 4 | D | F | E F |
| 5 | E | - | F |
| 6 | F | - | empty |

BFS order: **A B C D E F**.

## Depth-first search

**Depth-first search (DFS)** goes as deep as possible along one path before backtracking. It uses a **stack**, either explicitly or through **recursion**, and a **visited** array so that no vertex is processed twice.

**Recursive algorithm.**
```
DFS(u):
    mark u visited; output u
    for each neighbour v of u:
        if v is not visited: DFS(v)
```

Time is **O(n + e)** with an adjacency list and **O(n^2)** with a matrix.

**Worked example.** Same graph as the BFS example (edges A-B, A-C, B-D, C-D, C-E, D-F), start A, neighbours in alphabetical order:
- DFS(A) -> B -> D (B's next unvisited neighbour) -> C (D's first unvisited neighbour) -> E (C's only unvisited neighbour). E has no unvisited neighbours; backtrack to C, then D, which still has F -> F.
- DFS order: **A B D C E F**.

**Cycle detection in an undirected graph.** During DFS, if we reach an already visited vertex v from u and v is **not the parent** of u, the graph has a cycle. In the example, C was reached from D, so D is C's parent. When DFS(C) looks at its neighbour A, A is already visited and is not C's parent, so the graph has a cycle (A-B-D-C-A).

Other uses of DFS: topological sorting of a DAG, finding connected components and detecting cycles in directed graphs.

## Minimum spanning trees: Prim and Kruskal

A **minimum spanning tree (MST)** of a connected, weighted, undirected graph is a spanning tree whose total edge weight is as small as possible. It has n - 1 edges. Both algorithms below are **greedy**.

**Kruskal's algorithm.** Sort all edges by weight. Take edges in increasing order; accept an edge if it joins two different components (does not form a cycle), otherwise reject it. Stop after n - 1 edges. A **union-find (disjoint set)** structure checks for cycles. Time **O(e log e)**, dominated by sorting. It suits **sparse** graphs.

**Prim's algorithm.** Start from any vertex. Repeatedly add the cheapest edge that connects a vertex in the tree to a vertex outside it. With a binary heap, time is **O(e log n)**; with an adjacency matrix and simple arrays it is **O(n^2)**, which is good for **dense** graphs.

**Worked example.** Edges: A-B 4, A-C 3, B-C 1, B-D 2, C-D 4, D-E 2, C-E 5.

Kruskal, sorted: B-C 1, B-D 2, D-E 2, A-C 3, A-B 4, C-D 4, C-E 5.
- B-C 1: accept. B-D 2: accept. D-E 2: accept. A-C 3: accept (4 edges = n - 1, done).
- A-B, C-D and C-E would form cycles and are rejected.
- MST weight = 1 + 2 + 2 + 3 = **8**.

Prim from A: A-C 3, then C-B 1, then B-D 2, then D-E 2. Same MST, weight 8.

## Dijkstra shortest path

**Dijkstra's algorithm** finds the shortest distance from one source vertex to every other vertex in a weighted graph with **non-negative** edge weights.

**Algorithm.**
1. Set dist[source] = 0 and dist[v] = infinity for all other v. All vertices are unfinalised.
2. Pick the unfinalised vertex u with the smallest dist and finalise it.
3. **Relax** each edge u -> v with weight w: if dist[u] + w < dist[v], set dist[v] = dist[u] + w and prev[v] = u.
4. Repeat until all vertices are finalised.

Time: **O(n^2)** with an array, **O((n + e) log n)** with a binary heap.

It **fails with negative edge weights** because once a vertex is finalised its distance is never revisited; a negative edge found later could give a shorter path to an already finalised vertex. (Bellman-Ford handles negative weights.)

**Worked example.** Directed edges: S->A 4, S->B 1, B->A 2, A->C 1, B->C 5, C->D 3, B->D 8. Source S.

| Finalised | S | A | B | C | D |
|---|---|---|---|---|---|
| start | 0 | inf | inf | inf | inf |
| S | 0 | 4 | 1 | inf | inf |
| B (1) | 0 | 3 | 1 | 6 | 9 |
| A (3) | 0 | 3 | 1 | 4 | 9 |
| C (4) | 0 | 3 | 1 | 4 | 7 |
| D (7) | 0 | 3 | 1 | 4 | 7 |

Shortest paths: S->B = 1; S->B->A = 3; S->B->A->C = 4; S->B->A->C->D = 7.
