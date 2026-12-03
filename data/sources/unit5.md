# Unit 5: Searching, Sorting and Hashing (synthetic notes for SYN-CS301)

## Linear and binary search

**Linear search** checks the elements one by one from the start until it finds the key or reaches the end. It works on **any** array, sorted or not, and on linked lists.
- Best case: **O(1)** (key at the first position).
- Average case: about n/2 comparisons, **O(n)**.
- Worst case: **O(n)** (key at the end or absent).

**Binary search** works only on a **sorted** array with random access; being sorted is its precondition. It compares the key with the middle element and discards half of the remaining range each step.

```
low = 0; high = n - 1
while low <= high:
    mid = (low + high) // 2
    if A[mid] == key: return mid
    if A[mid] < key: low = mid + 1
    else: high = mid - 1
return not found
```

- Best case: **O(1)** (key at the first middle).
- Average and worst case: **O(log n)**; at most about log2(n) + 1 comparisons.

**Worked example.** A = [3, 8, 15, 21, 30, 42, 57], key 42.
1. low 0, high 6, mid 3: A[3] = 21 < 42, so low = 4.
2. low 4, high 6, mid 5: A[5] = 42. Found at index 5 after 2 comparisons.

Linear search on the same array would need 6 comparisons. Binary search is not suitable for linked lists, because finding the middle element takes O(n).

## Elementary sorts: bubble, selection, insertion

All three are simple, sort **in place** with O(1) extra space, and take **O(n^2)** time in the worst case. A sort is **stable** if equal keys keep their original relative order.

- **Bubble sort**: repeatedly compare adjacent pairs and swap them if out of order; after pass k the k largest elements are in their final places at the end. With an early-exit flag (stop when a pass makes no swaps), the best case on a sorted array is O(n). Stable.
- **Selection sort**: in pass i, find the minimum of the unsorted part and swap it into position i. Always O(n^2) comparisons, but at most **n - 1 swaps**. Not stable.
- **Insertion sort**: take each element in turn and shift larger elements of the sorted prefix right until its place is found. Best case **O(n)** on an already sorted array, because each element needs only one comparison and no shifts. Stable. Good for small or nearly sorted inputs.

**Worked example.** [29, 10, 14, 37, 13]

Selection sort:
1. min 10, swap with 29: [10, 29, 14, 37, 13]
2. min 13, swap with 29: [10, 13, 14, 37, 29]
3. min 14 already in place: [10, 13, 14, 37, 29]
4. min 29, swap with 37: [10, 13, 14, 29, 37]
Swaps: **3**.

Insertion sort:
1. insert 10: [10, 29, 14, 37, 13] (1 shift)
2. insert 14: [10, 14, 29, 37, 13] (1 shift)
3. insert 37: no change (0 shifts)
4. insert 13: [10, 13, 14, 29, 37] (3 shifts)
Shifts: **5** (equal to the number of inversions).

## Merge sort and quick sort

Both are **divide and conquer** sorts.

**Merge sort** splits the array into two halves, sorts each half recursively, then **merges** the two sorted halves by repeatedly taking the smaller front element. Time is **O(n log n)** in the best, average and worst cases. It needs **O(n)** extra space for merging. It is **stable**, and it suits linked lists and external sorting.

**Worked example.** [38, 27, 43, 3, 9, 82, 10]
- Divide: [38, 27, 43, 3] and [9, 82, 10]; then [38, 27], [43, 3], [9, 82], [10]; then single elements.
- Merge: [27, 38], [3, 43], [9, 82], [10]; then [3, 27, 38, 43] and [9, 10, 82]; finally **[3, 9, 10, 27, 38, 43, 82]**.

**Quick sort** picks a **pivot**, **partitions** the array so smaller elements are left of the pivot and larger ones right of it, then sorts both sides recursively. It is in place (O(log n) stack space on average) and **not stable**.
- Best and average case: **O(n log n)** (pivot splits the array roughly in half).
- Worst case: **O(n^2)**, when the pivot is always the smallest or largest element, for example choosing the first element as pivot on an already sorted array; each partition then removes only one element.
- Choosing a random pivot or the median of three makes the worst case very unlikely.

**Partition example** (Lomuto, last element as pivot): [7, 2, 9, 4, 5], pivot 5. Elements <= 5 (2, 4) are moved to the front: [2, 4, 9, 7, 5]; then the pivot is swapped into index 2: **[2, 4, 5, 7, 9]**. The pivot is now in its final position.

## Heap sort

**Heap sort** uses a binary max-heap stored in the array itself.

1. **Build a max-heap** from the array with bottom-up heapify: **O(n)**.
2. Repeat n - 1 times: swap the root (the current maximum) with the last element of the heap, shrink the heap size by one, and **sift down** the new root: O(log n) each.

Total time is **O(n log n)** in the best, average and worst cases. Extra space is **O(1)**, because it sorts in place. It is **not stable**. Heap sort is a good choice when guaranteed O(n log n) is needed with limited memory; merge sort also guarantees O(n log n) but needs O(n) extra space, and quick sort can degrade to O(n^2).

**Worked example.** [4, 10, 3, 5, 1, 8]
- Build max-heap: [10, 5, 8, 4, 1, 3].
- Swap 10 to the end, sift down 3: [8, 5, 3, 4, 1 | 10]
- Swap 8 to the end, sift down 1: [5, 4, 3, 1 | 8, 10]
- Swap 5 to the end, sift down 1: [4, 1, 3 | 5, 8, 10]
- Swap 4 to the end, sift down 3: [3, 1 | 4, 5, 8, 10]
- Swap 3 to the end: [1 | 3, 4, 5, 8, 10]
- Sorted: **[1, 3, 4, 5, 8, 10]**.

## Hashing and collision resolution

**Hashing** stores keys in a table of size m at the index given by a **hash function** h(k), a function that maps a key to a table index. A common choice is the division method h(k) = k mod m, often with m prime. With a good hash function, search, insert and delete take **O(1)** on average.

A **collision** happens when two keys hash to the same index. The **load factor** is alpha = n / m (keys stored / table size).

**Open addressing** stores every key in the table itself, so alpha must stay **at most 1** (in practice below about 0.7).
- **Linear probing**: try h(k), h(k)+1, h(k)+2, ... (mod m). Simple, but causes **primary clustering**: long runs of filled slots that slow down searches.
- **Quadratic probing**: try h(k) + 1^2, h(k) + 2^2, ... (mod m). Reduces primary clustering but has **secondary clustering** (keys with the same home slot follow the same probe sequence).
- Deletion in open addressing needs a **"deleted" marker** (tombstone); simply emptying the slot would break later searches.

**Separate chaining** keeps a linked list at each slot; colliding keys are appended to that list. The load factor **can exceed 1**, there is no clustering, and deletion is a simple list removal. Average search cost is O(1 + alpha).

**Worked example.** m = 10, h(k) = k mod 10, keys 23, 43, 13, 27, 33, 18.

Linear probing:
- 23 -> 3. 43 -> 3 taken, 4. 13 -> 3, 4 taken, 5. 27 -> 7. 33 -> 3, 4, 5 taken, 6. 18 -> 8.
- Table: [3] 23, [4] 43, [5] 13, [6] 33, [7] 27, [8] 18; others empty.

Separate chaining:
- [3]: 23 -> 43 -> 13 -> 33; [7]: 27; [8]: 18; others empty.
