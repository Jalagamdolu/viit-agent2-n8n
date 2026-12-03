# Unit 3: Trees (synthetic notes for SYN-CS301)

## Tree terminology and binary trees

A **tree** is a hierarchical structure of nodes connected by edges, with no cycles. The top node is the **root**. Key terms:

- **Parent / child**: a node directly above / below another.
- **Leaf**: a node with no children. **Internal node**: a node with at least one child.
- **Degree of a node**: its number of children.
- **Level**: the root is at level 0; its children at level 1, and so on.
- **Depth of a node**: number of edges from the root to that node.
- **Height of a tree**: number of edges on the longest path from the root to a leaf. (A single-node tree has height 0.)

A **binary tree** is a tree where every node has at most two children, called left and right.
- **Full binary tree**: every node has 0 or 2 children.
- **Complete binary tree**: every level is completely filled except possibly the last, and the last level is filled from left to right.
- A binary tree of height h has at most 2^(h+1) - 1 nodes.

**Representations.**
- **Linked**: each node has left, data and right fields.
- **Array** (0-based): the root is at index 0; the children of index i are at 2i + 1 and 2i + 2; the parent of i is at floor((i - 1) / 2). This is space-efficient for complete trees but wastes slots for skewed trees.

**Example.** Root A with children B and C; B has children D and E; C has a right child F. Leaves: D, E, F. Height: 2. Degree of C: 1. This tree is not full (C has one child).

## Binary tree traversals

A traversal visits every node exactly once. Each depth-first traversal takes **O(n)** time.

- **Preorder (Root, Left, Right)**: visit the node, then traverse the left subtree, then the right subtree.
- **Inorder (Left, Root, Right)**: traverse left, visit the node, traverse right.
- **Postorder (Left, Right, Root)**: traverse left, traverse right, then visit the node.
- **Level order**: visit nodes level by level from left to right, using a queue.

Recursive inorder:

```
inorder(node):
    if node is NULL: return
    inorder(node.left)
    visit(node)
    inorder(node.right)
```

Preorder and postorder only move the visit(node) line before or after the two recursive calls.

**Worked example.** Root A; A's children B and C; B's children D and E; C's right child F.
- Preorder: **A B D E C F**
- Inorder: **D B E A C F**
- Postorder: **D E B F C A**
- Level order: **A B C D E F**

A binary tree can be rebuilt uniquely from its inorder sequence together with either its preorder or its postorder sequence.

## Binary search tree operations

A **binary search tree (BST)** is a binary tree in which, for every node, all keys in its left subtree are **smaller** and all keys in its right subtree are **larger** than the node's key. Because of this property, an **inorder traversal of a BST visits the keys in sorted (ascending) order**.

- **Search(k)**: start at the root; if k equals the key, stop; if smaller go left, if larger go right; reaching NULL means not found.
- **Insert(k)**: search for k; insert a new leaf where the search reaches NULL.
- **Delete(k)** has three cases:
  1. Leaf: remove it.
  2. One child: replace the node with its child.
  3. Two children: replace the key with its **inorder successor** (the smallest key in the right subtree), then delete that successor node, which has at most one child.

All operations take **O(h)** time, where h is the height. For a balanced tree h = O(log n); for a skewed tree (built from sorted input) h = n - 1, so operations become **O(n)**.

**Worked example.** Insert 50, 30, 70, 20, 40, 60, 80, 35:
- 50 is the root; 30 left of 50; 70 right of 50; 20 left of 30; 40 right of 30; 60 left of 70; 80 right of 70; 35: 35 < 50, 35 > 30, 35 < 40, so 35 is the left child of 40.

Delete 30 (two children, case 3): its inorder successor is the minimum of the right subtree {40, 35}, which is 35. Copy 35 into 30's node and remove the leaf 35. Result: root 50; left child 35 with children 20 and 40; right child 70 with children 60 and 80.

## AVL trees and rotations

An **AVL tree** is a self-balancing BST. For every node, the **balance factor** = height(left subtree) - height(right subtree) must be -1, 0 or +1. (The height of an empty subtree is taken as -1.) Because the height stays O(log n), search, insert and delete are all **O(log n)** in the worst case.

After an insertion, walk up from the new node; at the first node whose balance factor becomes +2 or -2, apply one of four rotations:

- **LL case** (inserted in the left subtree of the left child): single **right rotation**.
- **RR case** (right subtree of the right child): single **left rotation**.
- **LR case** (right subtree of the left child): left rotation on the child, then right rotation on the node.
- **RL case** (left subtree of the right child): right rotation on the child, then left rotation on the node.

**Worked example.** Insert 10, 20, 30, 25, 28.
1. 10, 20: tree 10 -> right 20. BF(10) = -1.
2. 30: BF(10) = -2, RR case. Left rotation at 10. Tree: 20 (10, 30).
3. 25: becomes left child of 30. BF(30) = +1, BF(20) = -1. Balanced.
4. 28: becomes right child of 25. BF(25) = -1, BF(30) = +2: LR case at 30. Left-rotate at 25 (28 moves up), then right-rotate at 30. Subtree becomes 28 (25, 30). Tree: 20 (10, 28 (25, 30)). BF(20) = -1. Balanced.

A plain BST with input 1, 2, 3, 4, 5 becomes a right-leaning chain of height 4, while an AVL tree with the same input has height 2.

## Binary heaps

A **binary heap** is a **complete binary tree** that satisfies the heap property. In a **max-heap** every parent is >= its children, so the maximum is at the root. In a **min-heap** every parent is <= its children.

Because the tree is complete, it is stored in an **array with no pointers**: children of index i are 2i + 1 and 2i + 2, and the parent is floor((i - 1) / 2) (0-based). There are no gaps in the array.

Operations (max-heap, n elements):
- **Insert**: put the new key at the end, then **sift up** (swap with the parent while it is larger). O(log n).
- **Delete max**: take the root, move the last element to the root, then **sift down** (swap with the larger child while smaller than it). O(log n).
- **Peek max**: O(1).
- **Build heap (bottom-up heapify)**: sift down every internal node from index floor(n/2) - 1 down to 0. This takes **O(n)** total, because most nodes are near the bottom and move only a few levels. Inserting n keys one at a time takes O(n log n).

**Worked example.** Build a max-heap from [4, 10, 3, 5, 1, 8] (n = 6, start at index 2).
1. i = 2 (value 3): child index 5 holds 8; swap. [4, 10, 8, 5, 1, 3]
2. i = 1 (value 10): children 5 and 1 are smaller; no change.
3. i = 0 (value 4): larger child is 10; swap. [10, 4, 8, 5, 1, 3]. Continue at index 1 (value 4): larger child is 5; swap. [10, 5, 8, 4, 1, 3].

Final max-heap: **[10, 5, 8, 4, 1, 3]**. Heaps implement priority queues and heap sort.
