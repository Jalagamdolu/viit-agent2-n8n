# Unit 2: Stacks and Queues (synthetic notes for SYN-CS301)

## Stack ADT: array and linked implementations

A **stack** is a linear list where insertion and deletion happen at one end, called the **top**. It follows **LIFO** (last in, first out). The two primary operations are **push** (add at the top) and **pop** (remove from the top). Helper operations are peek (read the top without removing), isEmpty and isFull. All of them take **O(1)** time.

**Array implementation.** Use an array S of size MAX and an integer top, initially -1.
- push(x): if top = MAX - 1, report **overflow**; else top = top + 1; S[top] = x.
- pop(): if top = -1, report **underflow**; else return S[top] and set top = top - 1.

**Linked implementation.** The top of the stack is the head of a singly linked list.
- push(x): create node N; N.next = top; top = N.
- pop(): if top is NULL, report underflow; else save top.data, set top = top.next, free the old node.
- Overflow happens only when memory allocation fails, so the stack has no fixed limit.

**Example.** Starting empty: push 5, push 8, pop, push 3. The pop returns 8; the stack (bottom to top) is 5, 3.

Applications of stacks include function calls and recursion, undo, balanced-parenthesis checking, infix-to-postfix conversion and postfix evaluation.

## Infix to postfix conversion

In **infix** form the operator sits between operands (A + B). In **postfix** form (reverse Polish) it follows them (A B +). Postfix needs **no parentheses**, because the order of operators in the expression already fixes the order of evaluation.

Precedence used here: ^ highest (right associative), then * and /, then + and - (left associative).

**Algorithm.** Scan the infix expression left to right, using an operator stack:
1. Operand: append it to the output.
2. '(': push it.
3. ')': pop to the output until '(' is found; discard both parentheses.
4. Operator op: while the stack top is an operator with higher precedence, or equal precedence and op is left associative, pop it to the output. Then push op.
5. At the end, pop all remaining operators to the output.

**Worked example.** A + B * (C - D) / E

| Symbol | Stack | Output |
|---|---|---|
| A | | A |
| + | + | A |
| B | + | A B |
| * | + * | A B |
| ( | + * ( | A B |
| C | + * ( | A B C |
| - | + * ( - | A B C |
| D | + * ( - | A B C D |
| ) | + * | A B C D - |
| / | + / | A B C D - * |
| E | + / | A B C D - * E |
| end | | A B C D - * E / + |

At '/', the top '*' has equal precedence and '/' is left associative, so '*' is popped first. Result: **A B C D - * E / +**. The conversion is O(n).

## Postfix evaluation

A postfix expression is evaluated with an **operand stack** in one left-to-right scan, in O(n) time.

**Algorithm.**
1. Operand: push it.
2. Operator: pop the top value as the **right** operand (op2), pop the next as the **left** operand (op1), compute op1 operator op2, and push the result.
3. At the end, the single value on the stack is the answer.

The order matters for - and /: in "8 4 /" the result is 8 / 4 = 2, not 4 / 8.

**Worked example.** 6 2 3 + * 8 4 / -

| Token | Action | Stack (bottom to top) |
|---|---|---|
| 6 | push | 6 |
| 2 | push | 6 2 |
| 3 | push | 6 2 3 |
| + | 2 + 3 = 5 | 6 5 |
| * | 6 * 5 = 30 | 30 |
| 8 | push | 30 8 |
| 4 | push | 30 8 4 |
| / | 8 / 4 = 2 | 30 2 |
| - | 30 - 2 = 28 | 28 |

Result: **28**. If the stack has fewer than two values when an operator arrives, or more than one value at the end, the expression is invalid.

## Queue ADT and circular queue

A **queue** is a linear list where insertion (**enqueue**) happens at the **rear** and deletion (**dequeue**) at the **front**. It follows **FIFO** (first in, first out). Both operations are O(1).

In a simple array queue, front and rear only move forward. After some dequeues, slots at the start of the array are empty but cannot be reused, so the queue can report full while space is free. A **circular queue** fixes this by wrapping indices with modulo arithmetic, so freed slots are reused.

**Circular queue of size n** (one convention: front = rear = -1 when empty):
- enqueue(x): if (rear + 1) mod n = front, the queue is **full**. If empty, set front = rear = 0; else rear = (rear + 1) mod n. Store Q[rear] = x.
- dequeue(): if front = -1, the queue is **empty**. Read Q[front]. If front = rear, set front = rear = -1 (now empty); else front = (front + 1) mod n.

**Full condition: (rear + 1) mod n = front.**

**Worked example.** n = 5, indices 0..4.
- enqueue 10, 20, 30: front 0, rear 2: [10, 20, 30, _, _]
- dequeue (returns 10): front 1, rear 2
- enqueue 40, 50: front 1, rear 4: [_, 20, 30, 40, 50]
- enqueue 60: rear = (4 + 1) mod 5 = 0, slot 0 is free: front 1, rear 0: [60, 20, 30, 40, 50]. Now full, since (0 + 1) mod 5 = 1 = front.
- dequeue (returns 20): front 2, rear 0
- enqueue 70: rear = 1: [60, 70, 30, 40, 50], front 2, rear 1. Queue order: 30, 40, 50, 60, 70.

## Deque and priority queue

A **deque** (double-ended queue) allows insertion and deletion at **both** ends. Its four operations are insertFront, insertRear, deleteFront and deleteRear, each O(1) with a circular array or a doubly linked list. A deque can act as a **stack** (use only one end) or as a **queue** (insert at the rear, delete at the front).
- **Input-restricted deque**: insertion at one end only, deletion at both ends.
- **Output-restricted deque**: deletion at one end only, insertion at both ends.

A **priority queue** stores elements with priorities; delete always removes the element with the **highest priority**, not the oldest one. (In a plain queue the order is FIFO; in a priority queue it is by priority. Equal priorities are often served FIFO.)

Implementation costs for n elements:

| Implementation | Insert | Delete highest |
|---|---|---|
| Unsorted array / list | O(1) | O(n) |
| Sorted array | O(n) | O(1) (keep highest at the end) |
| Sorted linked list | O(n) | O(1) |
| Binary heap | O(log n) | O(log n) |

The binary heap is the usual choice when both operations are frequent, for example a CPU scheduler.

**Example.** Max-priority queue, sorted list. Insert priorities 4, 1, 3, 5: list becomes 5, 4, 3, 1. Two deletes return 5 and then 4.
