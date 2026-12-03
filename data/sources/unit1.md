# Unit 1: Introduction, Arrays and Linked Lists (synthetic notes for SYN-CS301)

## Algorithm analysis and asymptotic notation

Algorithm analysis estimates how the running time or memory of an algorithm grows as the input size n grows. We count basic operations (comparisons, assignments) rather than seconds, because seconds depend on the machine.

Asymptotic notation describes this growth while ignoring constant factors and lower-order terms:

- **Big-O, O(g(n))**: an upper bound. f(n) = O(g(n)) if there are constants c > 0 and n0 such that f(n) <= c * g(n) for all n >= n0. It is usually used for the worst case.
- **Big-Omega, Omega(g(n))**: a lower bound. f(n) >= c * g(n) for all n >= n0.
- **Big-Theta, Theta(g(n))**: a tight bound. f(n) is both O(g(n)) and Omega(g(n)).

Common growth rates, from slowest to fastest: O(1) constant, O(log n) logarithmic, O(n) linear, O(n log n), O(n^2) quadratic, O(2^n) exponential.

**Worked example.** f(n) = 3n^2 + 5n + 2. For n >= 1, 3n^2 + 5n + 2 <= 3n^2 + 5n^2 + 2n^2 = 10n^2, so f(n) = O(n^2) with c = 10, n0 = 1. Also f(n) >= 3n^2, so f(n) = Omega(n^2). Therefore f(n) = Theta(n^2).

Best, average and worst case refer to different inputs of the same size n. For linear search, the best case is 1 comparison (key at the first position) and the worst case is n comparisons.

## Arrays as an ADT

An abstract data type (ADT) defines a set of values and operations without fixing the implementation. The array ADT stores a fixed number of elements of the same type, each identified by an index. Its operations are: create(size), get(i), set(i, value), insert(i, value), delete(i), search(value) and traverse.

Arrays are stored in **contiguous memory**. For a one-dimensional array with base address B and element size w bytes, the address of element i (indices starting at 0) is:

address(A[i]) = B + i * w

For a two-dimensional array with R rows and C columns in row-major order: address(A[i][j]) = B + (i * C + j) * w.

Costs of operations:

- get(i) and set(i): **O(1)**, because the address is computed directly.
- insert at position i: **O(n)** worst case, because elements i..n-1 must shift right by one.
- delete at position i: **O(n)** worst case, because later elements shift left.
- search in an unsorted array: O(n); in a sorted array binary search gives O(log n).

**Example.** B = 1000, w = 4 bytes, so A[5] is at 1000 + 5 * 4 = 1020.

The main limitation of a static array is its fixed size: it cannot grow, and inserting in the middle is costly. Linked lists remove these limits at the price of losing O(1) random access.

## Singly linked lists: insert, delete, search

A singly linked list is a chain of nodes. Each node has two fields: **data** and **next** (a pointer to the following node). A **head** pointer refers to the first node; the last node's next is NULL.

**Insert at head** (O(1)): create node N; N.next = head; head = N. No traversal is needed, so it takes constant time.

**Insert at position p** (1-based): if p = 1, insert at head. Otherwise walk to node p-1 (call it prev), then N.next = prev.next; prev.next = N. Cost O(p), worst case O(n).

**Delete by key**: if head holds the key, head = head.next. Otherwise walk with prev and cur until cur.data equals the key; then prev.next = cur.next and free cur. Cost O(n) worst case.

**Search**: walk from head comparing each data field. O(n) worst case; there is no random access.

**Worked example.** List: 10 -> 20 -> 30.
1. Insert 25 at position 3: walk to position 2 (node 20). Set new.next = node 30, then 20.next = new. List: 10 -> 20 -> 25 -> 30.
2. Delete 10: head holds 10, so head = node 20. List: 20 -> 25 -> 30.

Compared with arrays, linked lists grow dynamically and insert/delete at a known position without shifting, but each node uses extra memory for the pointer and access to the i-th element is O(n).

## Doubly and circular linked lists

A **doubly linked list** node has three fields: **prev**, **data** and **next**. The list can be traversed in both directions, and a node can be deleted in O(1) when a pointer to it is known, because its predecessor is reachable through prev. The cost is one extra pointer per node.

**Insert N after node P** (P not the last node): N.prev = P; N.next = P.next; P.next.prev = N; P.next = N.

**Delete node X** (X in the middle): X.prev.next = X.next; X.next.prev = X.prev; free X.

**Worked example.** List 10 <-> 20 <-> 30; insert 15 between 10 and 20. P = node 10.
1. 15.prev = node 10
2. 15.next = node 20
3. node 20.prev = node 15
4. node 10.next = node 15
Result: 10 <-> 15 <-> 20 <-> 30.

A **circular linked list** has the last node's next pointing back to the first node instead of NULL. There is no NULL end, so traversal stops when we return to the start node. A circular list is convenient for round-robin scheduling, and keeping a single pointer to the **last** node gives O(1) access to both the last node and the first node (last.next). A circular doubly linked list also links the first node's prev to the last node.

## Applications: polynomial addition

A polynomial can be stored as a linked list where each node holds a **coefficient**, an **exponent** and a next pointer. Nodes are kept in **decreasing order of exponent**, and zero terms are not stored.

**Addition algorithm.** Let p and q point to the first terms of the two polynomials.
1. If p.exp > q.exp: copy p's term to the result; advance p.
2. If p.exp < q.exp: copy q's term to the result; advance q.
3. If p.exp = q.exp: add the coefficients; if the sum is not zero, append a term with that sum; advance both.
4. When one list ends, copy the remaining terms of the other.

The cost is O(m + n) for polynomials with m and n terms.

**Worked example.** P1 = 5x^3 + 4x^2 + 2, P2 = 3x^3 + 2x + 7.
- P1: (5,3) -> (4,2) -> (2,0); P2: (3,3) -> (2,1) -> (7,0).
- exp 3 = 3: 5 + 3 = 8, append (8,3).
- exp 2 > 1: append (4,2).
- exp 0 < 1: append (2,1).
- exp 0 = 0: 2 + 7 = 9, append (9,0).
- Result: 8x^3 + 4x^2 + 2x + 9.
