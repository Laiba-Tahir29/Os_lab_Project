# Complete Zero-to-Viva Study Guide — Thread Pool Library (OS Project #18)

> **Who this guide is for:** You know **0%** right now — and that is completely okay. By the end of this document, you will understand every single word, concept, function, screenshot, chart, and command in this project, with special deep focus on **your part (Laiba Tahir: Dynamic Pool Resizing, Live Stats, `demo_dynamic`, and Testing/Docs)**.

---

## Table of Contents
1. [The Project in 60 Seconds (Restaurant Analogy)](#1-the-project-in-60-seconds-restaurant-analogy)
2. [Every OS & C Concept From Zero (With "What If" Tables)](#2-every-os--c-concept-from-zero)
3. [Design Alternatives: Why This Way & Not Something Else?](#3-design-alternatives-why-this-way--not-something-else)
4. [How the Whole Project Works Step-by-Step](#4-how-the-whole-project-works-step-by-step)
5. [Deep Focus: YOUR Part (Laiba Tahir — Dynamic Pool & Live Stats)](#5-deep-focus-your-part-laiba-tahir)
6. [All 10 Unit Tests Explained](#6-all-10-unit-tests-explained)
7. [Your 4 Screenshots Explained Line by Line](#7-your-4-screenshots-explained-line-by-line)
8. [The 8 Benchmark Charts Explained](#8-the-8-benchmark-charts-explained)
9. [How to Run Everything Step-by-Step](#9-how-to-run-everything-step-by-step)
10. [20 Viva Questions With Ready-to-Speak Answers](#10-20-viva-questions-with-ready-to-speak-answers)

---

## 1. The Project in 60 Seconds (Restaurant Analogy)

Imagine a busy restaurant:
- **Orders (customers arriving)** = **Tasks** (e.g., compute a square, count prime numbers, handle a web request, wait for disk I/O).
- **Hiring a brand-new chef for every single order, then firing the chef after cooking 1 dish** = **Thread-Per-Request (TPR)**. Slow and wasteful! Hiring/firing paperwork (`pthread_create` + `pthread_join`) takes ~60–70 microseconds *per order*.
- **Hiring a small team of chefs once and keeping them ready** = **Thread Pool**!
- **The order ticket rail** between the waiter and the kitchen = **Bounded Circular Task Queue** (holds up to `queue_capacity` waiting tasks).
- **The chefs** = **Worker Threads** (they sleep when there are no tickets, wake up when a ticket arrives, cook it, and loop back).
- **Your Extra Feature (Laiba's part):** A **Kitchen Manager** who peeks at the ticket rail every **100 ms**:
  - Rail piling up & every chef is busy? **Call in an extra chef** (up to `max_threads`).
  - Rail empty for ~500 ms & extra chefs are standing around doing nothing? **Send extra chefs home** (down to `min_threads`) so you don't waste salary/memory.
- **The live clipboard showing how many chefs are working right now** = `threadpool_get_stats()` + `demo_dynamic` dashboard.

---

## 2. Every OS & C Concept From Zero

### 2.1 Process vs. Thread
- **Process:** A running program with its own private memory (like its own separate house). Heavy to create.
- **Thread:** A "mini-worker" living **inside** a process (like multiple people working in the **same** kitchen). All threads share the same heap memory and global variables (same fridge, same ticket rail), while each thread has its own **private stack** (its own hands/notepad for local variables) and CPU registers.
- **POSIX Threads (`pthread`):** The standard C library on Linux for creating and controlling threads (`#include <pthread.h>`).
  - `pthread_create(&tid, NULL, func, arg)` → starts a new thread running `func(arg)`.
  - `pthread_join(tid, NULL)` → waits until thread `tid` finishes and cleans up its OS resources.
  - **What if you forget `pthread_join()`?** The finished thread becomes a **zombie thread**, leaking its stack/resources until the process exits.

### 2.2 Race Condition
- **What it is:** Two or more threads read and modify the **same variable** at the same time, and the final answer depends on lucky/unlucky CPU timing.
- **Simple example:** Suppose `queue_count = 5`. Thread A and Thread B both do `queue_count++`:
  - Both read `5`.
  - Both calculate `5 + 1 = 6`.
  - Both write `6`.
  - **Bug!** Answer should be `7`, but one increment got **lost**!
- **In our project:** Shared variables like `queue_head`, `queue_tail`, `queue_count`, `active_workers`, `tasks_completed`, `shutdown`, and `slots[i].state` would all get corrupted without protection.

### 2.3 Mutex (`pthread_mutex_t`) — "Bathroom Key"
- **What it is:** **Mut**ual **Ex**clusion lock. Only **one** thread can hold the key at a time.
  - `pthread_mutex_lock(&pool->mutex)` → grab the key (if someone else has it, wait until they unlock).
  - `pthread_mutex_unlock(&pool->mutex)` → put the key back.
- **Critical section:** The short block of code between `lock` and `unlock`.
- **Why used here:** Protects **all** shared data inside `struct threadpool` (one mutex = `pool->mutex`).
- **What if we did NOT use a mutex?** Data races! Two workers could grab the **same** task twice, skip a task, crash on a corrupted queue index, or lose count of `tasks_completed` (failing the 100,000 exact-once test).
- **Important rule in our code:** Workers **unlock the mutex BEFORE running `task.function(task.arg)`**.
  - *Why?* If a worker kept the lock while running a 120 ms task, **no other worker** could pick up a task — your 8-thread pool would act like a slow 1-thread pool! Also, if a task submitted a child task (`test_nested_submissions`), it would try to lock the mutex it already holds → **self-deadlock (freeze forever)**.

### 2.4 Condition Variable (`pthread_cond_t`) — "Doorbell"
- **What it is:** A way for a thread to **go to sleep using 0% CPU** until another thread rings the bell to wake it up.
- **Always paired with a mutex!**
  - `pthread_cond_wait(&cond, &mutex)`:
    1. **Atomically** unlocks `mutex` and puts the thread to sleep.
    2. When signaled/woken up, it automatically **re-locks `mutex`** before returning.
  - `pthread_cond_signal(&cond)` → wakes **one** sleeping thread.
  - `pthread_cond_broadcast(&cond)` → wakes **all** sleeping threads.
  - `pthread_cond_timedwait(&cond, &mutex, &deadline)` → sleeps until signaled **OR** the clock reaches `deadline` (returns `ETIMEDOUT`).
- **Our 4 condition variables (4 different doorbells):**

| Doorbell (`pthread_cond_t`) | Who sleeps on it? | Waiting for what? | Who rings it? |
|---|---|---|---|
| `not_empty` | Workers | A task in the queue (or shutdown / shrink) | `enqueue_task()` (signal), `manager_loop` (signal on shrink), `destroy` (broadcast) |
| `not_full` | Blocking submitters (`threadpool_submit`) | A free slot in the queue (or shutdown) | `worker_loop` after popping a task (signal), `destroy` (broadcast) |
| `all_done` | `threadpool_wait()` (and `destroy` waiting for submitters) | `queue_count == 0 && active_workers == 0` | `worker_loop` when last task finishes (broadcast), `submit` when last blocked submitter exits (broadcast), `destroy` (broadcast) |
| `manager_cond` | Dynamic `manager_loop` thread | Shutdown signal (otherwise times out every 100 ms) | `threadpool_destroy()` (broadcast) |

- **What if we did NOT use condition variables?**
  - You would have to do **busy-waiting** (`while (queue_count == 0) {}`), which burns **100% of every CPU core** doing nothing while idle!
- **Why `while (...) { pthread_cond_wait(...); }` instead of `if (...)`?**
  - **Spurious wakeup:** POSIX explicitly allows the OS kernel to wake a sleeping thread even when nobody called `signal()`.
  - **Stolen wakeup:** Worker A wakes up because 1 task arrived, but Worker B grabs the mutex first and pops that 1 task. When Worker A finally runs, `queue_count` is `0` again!
  - Because we use `while`, Worker A **re-checks the condition** and safely goes back to sleep instead of reading garbage from an empty queue!

### 2.5 Producer–Consumer Problem & Bounded Circular Queue
- **Producer:** Code that calls `threadpool_submit()` or `threadpool_try_submit()` to put tasks in.
- **Consumer:** Worker threads that take tasks out and run them.
- **Bounded Circular Queue:** A fixed-size array `task_t queue[queue_capacity]` that wraps around like a clock face:
  - `queue_head` = index of the **oldest** task (next to pop).
  - `queue_tail` = index of the **next empty slot** (next to push).
  - `queue_count` = how many tasks are currently waiting (`0` to `queue_capacity`).
  - Push: `queue_tail = (queue_tail + 1) % queue_capacity; queue_count++;`
  - Pop: `queue_head = (queue_head + 1) % queue_capacity; queue_count--;`
- **What if we did NOT bound the queue?** If producers submit tasks faster than workers finish them, RAM could grow endlessly until the OS kills the program (Out-Of-Memory). Bounding it applies **backpressure**: `threadpool_submit()` waits until space opens, and `threadpool_try_submit()` returns `-1`.

### 2.6 Deadlock (Freeze Forever)
- **What it is:** Thread A waits for something Thread B holds, while Thread B waits for something Thread A holds. Neither can ever move again.
- **How our project guarantees zero deadlocks:**
  1. **Single mutex** → impossible to acquire Lock 1 then Lock 2 in opposite order.
  2. **Unlock before `task.function(task.arg)`** → tasks can submit nested tasks without self-deadlock.
  3. **Unlock before `pthread_join()`** → if a worker needs `pool->mutex` to exit while the manager/destroyer holds `pool->mutex` waiting inside `pthread_join()`, they would deadlock! So we always unlock first.
  4. **Broadcast all 4 condition variables in `threadpool_destroy()`** → no thread stays stuck sleeping forever during shutdown.

### 2.7 Function Pointers & `void *` (Quick C Refresh)
- `void (*function)(void *)` — a variable that stores the **address of a C function** taking a `void *` argument and returning nothing. That's how our pool can run *any* task (`compute_square`, `simulated_work`, `count_primes_up_to`, etc.).
- `void *arg` — a generic pointer that can point to **any data type** (an `int`, a `struct`, or `NULL`). Inside the task function, you cast it back (e.g., `square_task_t *t = (square_task_t *)arg;`).
- **Opaque handle** (`typedef struct threadpool threadpool_t;` in `threadpool.h`) — users only see a pointer, not the inside fields. They can't accidentally mess up `queue_count` or forget to lock the mutex!

### 2.8 Sanitizers & Valgrind (Your Quality-Check Tools)
- **`-Wall -Wextra -Werror`:** Turns on strict compiler warnings and treats any warning as a compile error.
- **ThreadSanitizer (`make tsan`, `-fsanitize=thread`):** Watches every memory read/write at runtime and screams if two threads touch the same memory without proper locking (**data race**).
- **AddressSanitizer + UBSan (`make asan`, `-fsanitize=address,undefined`):** Catches buffer overflows, use-after-free, memory leaks, and undefined behavior.
- **Valgrind Memcheck:** Runs the binary in a virtual monitor and counts every `malloc`/`calloc` vs `free`. Yours: **`71 allocs, 71 frees, 0 bytes in use at exit`** (0 leaks!).
- **Valgrind Helgrind:** Another thread-error detector checking data races and lock-order mistakes. Yours: **`0 errors from 0 contexts`** (the `suppressed: 1296263` line is just normal glibc/libpthread internal noise).

---

## 3. Design Alternatives: Why This Way & Not Something Else?

Your professor **loves** "Why didn't you use X instead?" questions. Here are all the ready answers:

| We Used | Alternative | Why Our Choice Is Better (Trade-off) |
|---|---|---|
| **One mutex** (`pool->mutex`) | Multiple mutexes (separate queue lock, stats lock, slot lock) | One mutex is much simpler and **impossible to lock-order deadlock**. Trade-off: slight contention at 16 threads with tiny sub-µs tasks (which we actually proved in `cpu_tiny`!). |
| **Condition variables** | Busy-waiting (`while (empty) {}`) | Condition variables sleep with **0% CPU**; busy-waiting wastes 100% CPU and heats up the machine. |
| **Mutex + Cond vars** | POSIX Semaphores (`sem_t`) | Semaphores work for simple counting, but mutex + cond vars let us wait on **compound conditions** (`queue_count == 0 && shutdown == SHUTDOWN_NONE && shrink_count == 0`) cleanly and broadcast shutdown to everyone at once. |
| **Circular array (`task_t[]`)** | Linked list queue | Circular array is **one `calloc` at startup** (cache-friendly, O(1), zero per-task `malloc`/`free`, guaranteed memory bound). Linked list allocates/frees memory on every single task. |
| **`while` loop around `cond_wait`** | `if` statement | `if` breaks on **spurious wakeups** and **stolen wakeups**. `while` always re-verifies the predicate. |
| **Unlock before running task** | Hold mutex while running task | Holding the mutex serializes all workers (kills parallelism) and deadlocks on nested `threadpool_submit()`. |
| **`pthread_join()` on workers** | `pthread_detach()` | `pthread_join()` lets `threadpool_destroy()` **guarantee** every thread has completely stopped before calling `free(pool)`. Detached threads could still touch freed memory! |
| **Dynamic resizing (`manager_loop`)** | Fixed-size pool only | Fixed pools waste memory when idle or build backlogs on bursts. Dynamic pools adapt between `min_threads` and `max_threads` automatically. |
| **`CLOCK_REALTIME`** (POSIX default) | `CLOCK_MONOTONIC` | Simple POSIX default works fine here. *Honest trade-off:* `CLOCK_MONOTONIC` (via `pthread_condattr_setclock`) is even better in production because NTP system-clock jumps can't affect the 100 ms interval. |
| **Single shared queue** | Work-stealing per-worker deques | Single queue is clean, fair (FIFO), and realistic for an OS lab project. Work-stealing deques would fix `cpu_tiny` Pool-16 contention (mentioned as **Future Work** in your report!). |

---

## 4. How the Whole Project Works Step-by-Step

Here is the exact lifecycle of a thread pool in [threadpool.c](../src/threadpool.c):

```text
1. CREATE:  threadpool_create(n, cap)  OR  threadpool_create_dynamic(min, max, cap)
            └─ Validates arguments (returns NULL if <= 0 or max < min)
            └─ calloc() for threadpool_t, queue[cap], and slots[max]
            └─ Initializes 1 mutex + 4 condition variables
            └─ Spawns min worker threads (each runs worker_loop)
            └─ (Dynamic only) Spawns 1 manager thread (runs manager_loop)

2. SUBMIT:  threadpool_submit(pool, fn, arg)       [blocks if queue full]
        OR  threadpool_try_submit(pool, fn, arg)   [returns -1 if queue full]
            └─ Locks mutex
            └─ (Blocking only) Increments waiting_submitters, waits in while-loop on not_full
            └─ If shutting down -> unlocks & returns -1
            └─ enqueue_task(): writes task at queue[tail], wraps tail, increments queue_count
               & tasks_submitted, updates peak_queue_length, signals not_empty
            └─ Unlocks mutex, returns 0

3. EXECUTE: worker_loop(slot)  [runs continuously in each worker thread]
            └─ Locks mutex
            └─ Loops forever:
                 ├─ while (queue_count == 0 && shutdown == 0 && shrink_count == 0)
                 │      cond_wait(not_empty, mutex)
                 ├─ Exit check 1: SHUTDOWN_IMMEDIATE -> break
                 ├─ Exit check 2: SHUTDOWN_GRACEFUL && queue_count == 0 -> break
                 ├─ Exit check 3: shrink_count > 0 && queue_count == 0 -> shrink_count--; break
                 ├─ Pop task from queue[head], wrap head, queue_count--, active_workers++
                 ├─ Signal not_full (in case a submitter is blocked)
                 ├─ UNLOCK mutex
                 ├─ task.function(task.arg)   <-- actual work runs in parallel!
                 ├─ LOCK mutex
                 └─ active_workers--, tasks_completed++
                    if (queue_count == 0 && active_workers == 0) broadcast all_done
            └─ On exit: current_threads--, slot->state = SLOT_EXITED,
               if idle broadcast all_done, unlock mutex, return NULL

4. WAIT:    threadpool_wait(pool)
            └─ Locks mutex
            └─ while ((queue_count > 0 || active_workers > 0) && shutdown != SHUTDOWN_IMMEDIATE)
                   cond_wait(all_done, mutex)
            └─ Unlocks mutex (can be called multiple times safely!)

5. DESTROY: threadpool_destroy(pool, finish_pending)
            └─ Locks mutex (if already shutting down, unlock & return)
            └─ finish_pending == 1 -> SHUTDOWN_GRACEFUL (finish queued tasks)
               finish_pending == 0 -> SHUTDOWN_IMMEDIATE (reset head/tail/count = 0, drop queued)
            └─ Broadcasts ALL 4 cond vars: not_empty, not_full, all_done, manager_cond
            └─ Waits while waiting_submitters > 0 (ensures blocked submitters finish safely)
            └─ Unlocks mutex
            └─ Joins manager_thread FIRST (prevents new spawns or concurrent joins)
            └─ Joins every slot in SLOT_RUNNING or SLOT_EXITED (unlocks around pthread_join)
            └─ Destroys mutex & 4 cond vars, frees slots, queue, and pool
```

### Bonus subtle safety trick to impress your examiner!
Look at `threadpool_destroy()` lines 536–539:
```c
while (pool->waiting_submitters > 0) {
    pthread_cond_wait(&pool->all_done, &pool->mutex);
}
```
*Why?* Suppose a producer thread is stuck sleeping inside `threadpool_submit()` waiting for queue space when someone calls `threadpool_destroy()`. If `destroy` immediately freed `pool`, the producer would wake up and access **freed memory (use-after-free crash)**. By tracking `waiting_submitters` and waiting until it reaches `0`, `destroy` guarantees every blocked submitter has exited cleanly before memory is freed!

---

## 5. Deep Focus: YOUR Part (Laiba Tahir)

From the contribution table, you own the **Extra Feature** that makes this project stand out:
1. `threadpool_create_dynamic(min_threads, max_threads, queue_capacity)`
2. `manager_loop()` + `reap_exited_workers()` + `deadline_after_ms()` + worker `SLOT_*` lifecycle
3. `threadpool_get_stats(pool, &stats)`
4. `demos/demo_dynamic.c` (live dashboard)
5. `test_dynamic_resizing()` in `tests/tests.c`
6. Documentation & viva guide

### 5.1 The 3 Tuning Constants ([threadpool.c:23–25](../src/threadpool.c#L23-L25))
| Constant | Value | Meaning in Plain English |
|---|---|---|
| `MANAGER_INTERVAL_MS` | `100` | Manager wakes up every **100 ms** to check if the pool should grow or shrink. |
| `SCALE_UP_THRESHOLD` | `2` | Don't panic if only 1 task waits briefly — grow only when **≥ 2 tasks** are waiting AND **all** workers are busy. |
| `IDLE_TICKS_TO_SHRINK` | `5` | Wait **5 empty checks (~500 ms)** before shrinking the first idle worker (prevents thrashing: rapidly growing and shrinking on short pauses). |

### 5.2 The 4 Worker Slot States ([threadpool.c:17–20](../src/threadpool.c#L17-L20))
Why do we pre-allocate `slots[max_threads]` instead of resizing an array with `realloc()`?
- Because each worker thread receives a pointer `worker_slot_t *slot` when it starts. If `realloc()` moved the array in memory, every worker would have a **dangling pointer → crash**!

Each slot moves through 4 states:
```text
SLOT_EMPTY   --spawn_worker_in_slot()-->  SLOT_RUNNING
SLOT_RUNNING --worker exits loop------->  SLOT_EXITED
SLOT_EXITED  --manager/destroy claims-->  SLOT_JOINING
SLOT_JOINING --after pthread_join()---->  SLOT_EMPTY (ready to reuse!)
```
- **Why do we need `SLOT_JOINING`?** To mark that someone is currently calling `pthread_join()` on this thread (outside the mutex) so nobody tries to double-join or spawn a new worker into that slot prematurely.

### 5.3 Exactly What `manager_loop()` Does ([threadpool.c:292–344](../src/threadpool.c#L292-L344))
1. Computes an absolute deadline `100 ms` in the future using `deadline_after_ms(100)`.
2. Calls `pthread_cond_timedwait(&pool->manager_cond, &pool->mutex, &ts)`:
   - Sleeps quietly with **0% CPU** for 100 ms.
   - **Why `timedwait` instead of `sleep()`/`nanosleep()`?** Because if `threadpool_destroy()` is called at millisecond 2, `destroy` broadcasts `manager_cond` and the manager wakes up **instantly** instead of hanging for 98 ms!
3. Calls `reap_exited_workers(pool)`:
   - Scans `0..max_threads-1` for any slot in `SLOT_EXITED` (workers that shrank).
   - Sets `state = SLOT_JOINING`, **unlocks `pool->mutex`**, calls `pthread_join()`, **re-locks `pool->mutex`**, sets `state = SLOT_EMPTY`.
   - **No zombie threads!**
4. If `pool->shutdown != SHUTDOWN_NONE`, breaks out and exits cleanly.
5. **Decision A — Scale UP:**
   ```c
   if (pool->queue_count >= SCALE_UP_THRESHOLD &&
       pool->active_workers == pool->current_threads &&
       pool->current_threads < pool->max_threads)
   ```
   - Resets `idle_ticks = 0`.
   - Finds the first `SLOT_EMPTY` slot and calls `spawn_worker_in_slot(pool, i)` (adds **1** worker per tick → up to 10 workers/sec).
6. **Decision B — Scale DOWN:**
   ```c
   else if (pool->queue_count == 0 &&
            pool->current_threads - pool->shrink_count > pool->min_threads &&
            pool->active_workers < pool->current_threads)
   ```
   - Notice `current_threads - shrink_count > min_threads`! That prevents asking **too many** workers to exit and accidentally dropping below `min_threads`!
   - Increments `idle_ticks`.
   - When `idle_ticks >= 5` (~500 ms idle):
     - Increments `pool->shrink_count++` (a "polite resignation ticket").
     - Calls `pthread_cond_signal(&pool->not_empty)` to wake 1 sleeping worker so it notices `shrink_count > 0` and exits cleanly.
     - Sets `idle_ticks = IDLE_TICKS_TO_SHRINK - 2` (i.e., `3`), so after the first shrink (~500 ms), each additional idle worker shrinks every **2 ticks (~200 ms)** instead of waiting 500 ms each!
   - **How do we guarantee ZERO tasks are lost during shrinking?**
     Look at [worker_loop:230–233](../src/threadpool.c#L230-L233):
     ```c
     if (pool->shrink_count > 0 && pool->queue_count == 0) {
         pool->shrink_count--;
         break;
     }
     ```
     A worker **only** accepts a shrink ticket if the queue is **empty** (`queue_count == 0`). If a new task suddenly arrives while a worker is waking up, the worker runs the task instead of quitting!
7. **Decision C — Stay put:** Resets `idle_ticks = 0`.

### 5.4 `threadpool_get_stats()` ([threadpool.c:483–503](../src/threadpool.c#L483-L503))
- Checks `pool == NULL || stats == NULL` → returns `-1`.
- Locks `pool->mutex` so all 7 numbers come from the **exact same instant** (a consistent snapshot — e.g., you won't read `busy` from before a task finished and `completed` from after!).
- Computes: `idle_workers = current_threads - active_workers` (clamped to `>= 0` just in case a worker is exiting).
- Unlocks and returns `0`.

### 5.5 `demo_dynamic.c` Flow
- Config: `min_threads = 2`, `max_threads = 8`, `queue_capacity = 64`, `BURST_TASKS = 50` (each sleeps **120 ms** to simulate real work).
- Phase 1 (0–200 ms): Prints 2 idle baseline rows (`Threads = 2`).
- Phase 2 (~400 ms): Submits all 50 tasks instantly.
- Phase 3: Polls `threadpool_get_stats()` every **200 ms** until all 50 tasks are done AND threads return to `2` for 2 consecutive samples (`idle_samples >= 2`).
- Calls `threadpool_wait()` and `threadpool_destroy(pool, 1)`.

---

## 6. All 10 Unit Tests Explained ([tests.c](../tests/tests.c))

1. **`test_invalid_inputs`** — Checks invalid args (`0`, negative threads/cap, `max < min`, `NULL` pointers) return `NULL`/`-1` safely without crashing.
2. **`test_immediate_destroy`** — Creates fixed (graceful/immediate) and dynamic pools and destroys them with 0 tasks (catches shutdown hangs).
3. **`test_all_tasks_exactly_once`** — Submits **100,000** tasks with 8 threads and queue cap 256. Each task increments its own `seen[index]` slot and a mutex-protected total counter. Asserts every `seen[i] == 1` (none skipped, none run twice!).
4. **`test_single_and_many_threads`** — Tests extreme pool sizes: `1` worker (200 tasks) and `16` workers (2,000 tasks).
5. **`test_queue_capacity_one`** — Tiny queue of size `1`: submits 500 tasks (heavy blocking/waking on `not_full`/`not_empty`) and checks `try_submit()` accepts the 1st queued task and returns `-1` on the 2nd.
6. **`test_submit_after_shutdown`** — Spawns a helper thread that gets blocked inside `threadpool_submit()` on a full 1-slot queue, then calls `threadpool_destroy(pool, 0)`. Verifies the blocked submitter wakes up and gets `-1` (no hang, no use-after-free!).
7. **`test_destroy_modes`** — Submits 8 slow tasks (40 ms each) to a 1-worker pool:
   - `finish_pending = 1` → all **8** run.
   - `finish_pending = 0` → running task finishes, queued ones are dropped (`1 <= count < 8`).
8. **`test_nested_submissions`** — 10 parent tasks each submit 5 child tasks back into the **same** pool (`10 + 10×5 = 60`). Proves unlocking before running tasks prevents self-deadlock.
9. **`test_multiple_waits`** — Calls `threadpool_wait()` on an empty pool, after batch 1 (15 tasks), after batch 2 (25 tasks), and twice in a row. Asserts total = `40`.
10. **`test_dynamic_resizing`** *(your test!)* — Creates dynamic pool `(2, 6, 64)`, submits 30 tasks × 80 ms each, verifies `current_threads > 2` (grew), waits for completion (`30/30`), then verifies it shrinks back to `2`, with `peak_queue_length > 0`.

---

## 7. Your 4 Screenshots Explained Line by Line

All 4 screenshots in `Project_Report.docx` were run in a Linux Docker container (`root@063f8e46abdb:/app#`):

### Screenshot 1: `./build/demo_basic`
- `Creating pool with 4 workers and queue capacity 8...` — 4 threads created once; queue can hold at most 8 waiting tasks at a time.
- Notice there are only **4 unique `tid=` values** repeating across all 12 lines (`square(1)`..`square(12)`): proves the **same 4 workers are reused** instead of creating 12 threads!
- Notice `square(6)` printed before `square(5)`, `square(8)` before `square(7)`, `square(12)` before `square(10)` and `square(11)`: proves tasks run **concurrently in parallel** (whichever worker finishes first grabs the print mutex first).
- `Peak queue length : 8` — queue filled up to its maximum capacity of 8, then the main thread blocked briefly until workers popped tasks.
- `Tasks submitted : 12`, `Tasks completed : 12` — zero tasks lost.
- `Pool destroyed cleanly.` — graceful shutdown, all 4 threads joined, all memory freed.

### Screenshot 2: `./build/demo_dynamic` (YOUR STAR SCREENSHOT!)
Look at the **conservation of tasks** rule in every row: **`Busy + Queue + Completed = 50`!**
- **`0 ms` & `200 ms`:** `Threads=2, Busy=0, Idle=2, Queue=0` → Idle baseline at `min_threads=2`.
- **`400 ms`:** `Queue=50, Submitted=50, PeakQ=50` → All 50 tasks arrived in a sudden burst!
- **`602 ms`:** `Threads=4, Busy=4, Queue=43, Completed=3` → Check math: `4 + 43 + 3 = 50`! Because the manager wakes every **100 ms** and `demo_dynamic` prints every **200 ms**, you see threads jump by 2 (`2 → 4`).
- **`802 ms`:** `Threads=6, Busy=6, Queue=32, Completed=12` → `6 + 32 + 12 = 50`!
- **`1001 ms`:** `Threads=8, Busy=8, Queue=18, Completed=24` → Hit `max_threads=8` (`8 + 18 + 24 = 50`)! **It will NOT grow past 8.**
- **`1201 ms`:** `Threads=8, Busy=8, Queue=6, Completed=36` → Still crunching at max capacity (`8 + 6 + 36 = 50`).
- **`1402 ms` & `1603 ms`:** `Threads=8, Busy=0, Idle=8, Queue=0, Completed=50` → All 50 done! **Why does it stay at `8` for these two rows even though the label says `Shrinking idle`?** Because the manager waits **`IDLE_TICKS_TO_SHRINK = 5` ticks (~500 ms)** before retiring the first idle worker! (And `demo_dynamic` sets the label `"Shrinking idle"` as soon as `completed == 50 && current_threads > min_threads`.)
- **`1803 → 2804 ms`:** `7 → 6 → 5 → 4 → 3 → 2` → Exactly **1 worker retires every ~200 ms** (`IDLE_TICKS_TO_SHRINK - 2` = 2 ticks × 100 ms)!
- **`2804 ms` & `3003 ms`:** Back at `min_threads=2` (`Back to min`). Never drops below 2!

### Screenshot 3: `make test`
- Compiles (if needed) and runs `./build/tests`.
- Shows all **10/10** `[PASS]` lines ending in `All 10 test suites PASSED!`.

### Screenshot 4: `valgrind --leak-check=full ./build/tests`
- `total heap usage: 71 allocs, 71 frees, 2,824,056 bytes allocated` — every single byte allocated was freed.
- `in use at exit: 0 bytes in 0 blocks` — **zero memory leaks**.
- `ERROR SUMMARY: 0 errors from 0 contexts (suppressed: 0 from 0)` — **zero invalid reads/writes or uninitialized memory errors**.
- *(Remember: your `.txt` file says `Valgrind-3.26.0` / `2,823,544 bytes` because it ran on Ubuntu 26.04 WSL2, while the screenshot shows `Valgrind-3.24.0` / `2,824,056 bytes` from the Debian container. Both have 71 allocs, 71 frees, 0 leaks — just different glibc versions.)*

---

## 8. The 8 Benchmark Charts Explained

Each of the 4 workloads has **2 charts**:
1. **`chart_time_vs_tasks_<workload>.png`** — Log-log chart of **Total Time (ms)** vs **Number of Tasks** (`100` to `50,000`). **Lower = faster!**
2. **`chart_throughput_vs_pool_<workload>.png`** — **Tasks per second** vs **Pool Size (`2, 4, 8, 16`)**, with dashed horizontal lines showing the TPR baseline. **Higher = faster!**

What each workload proves:
- **`cpu_tiny` (500 tiny math steps/task):** Pool crushes TPR by up to **193.1x** (`N=10,000`: Pool-4 = `3.72 ms` vs TPR = `718.65 ms`). *Fun fact:* Pool-4 beats Pool-16 here because 16 threads fighting over **1 mutex** for sub-microsecond tasks creates **lock contention & cache bouncing**!
- **`cpu_heavy` (count primes up to 3,000):** Pool-16 wins by up to **7.75x** (`N=10,000`: `75.87 ms` vs `587.74 ms`). Real CPU work makes adding threads worthwhile (up to core count + mild overlap).
- **`io` (`nanosleep` 1–5 ms, average 3 ms):** Throughput of a fixed pool is physically capped at `pool_size / 0.003 sec` (~333 tasks/s per worker → Pool-16 caps at ~5,082 tasks/s). Pool-16 still beats TPR up to `N=10,000`, **but at `N=50,000` TPR wins** (`7,191 ms` vs `9,838 ms`) because TPR runs batches of **64** sleeping threads at once instead of 16! **OS lesson:** I/O-bound workloads need larger pools (or async I/O), not small CPU-sized pools.
- **`mixed` (50% primes up to 2,000 + 50% sleep 1–3 ms):** Pool-16 wins **1.72x–2.65x** across all task counts by overlapping I/O sleeps while keeping CPU cores busy without spawning 50,000 threads.

---

## 9. How to Run Everything Step-by-Step

> **Important (Windows):** This project uses Linux POSIX `pthread.h` and Makefile. Run it inside **WSL2 (Ubuntu)** or your **Linux Docker container**, NOT plain Windows PowerShell/CMD.

### Step 1: Go to the project folder inside WSL2 / Ubuntu
```bash
cd "/mnt/c/Users/laiba/Downloads/OS_PROJECT (1)/os_lab_project/threadpool"
```
*(If `gcc`, `make`, or `valgrind` aren't installed yet: `sudo apt update && sudo apt install -y build-essential valgrind python3-matplotlib`.)*

### Step 2: Build cleanly
```bash
make clean
make all
```

### Step 3: Run the Demos (for your live demo!)
```bash
./build/demo_basic
./build/demo_dynamic
```
Or run everything at once (builds + demos + tests + quick benchmark sample):
```bash
./scripts/run_demo.sh
```

### Step 4: Run Tests & Memory/Race Checkers
```bash
make test
make tsan                                   # ThreadSanitizer (0 races)
make asan                                   # AddressSanitizer + UBSan (0 leaks/UB)
valgrind --leak-check=full ./build/tests    # Memcheck (0 leaks)
valgrind --tool=helgrind ./build/tests      # Helgrind (0 thread errors)
```

### Step 5: Run Benchmarks & Regenerate Charts (optional — takes ~2–3 min)
```bash
make bench     # Writes results.csv (all 4 workloads, 5 repeats each)
make charts    # Generates all 8 PNG charts inside docs/
```
Or run just one fast workload:
```bash
./build/benchmark cpu_tiny --repeats 2 --csv /tmp/sample.csv
```

---

## 10. 20 Viva Questions With Ready-to-Speak Answers

1. **Q: What is a thread pool and why not just create a thread per task?**
   > A thread pool creates reusable worker threads once and feeds them tasks via a queue. Creating a thread per task wastes ~60–70 µs per task in kernel overhead (stack allocation, TCB setup, scheduling, teardown). In our `cpu_tiny` benchmark, Pool-4 is up to **193.1x faster** than thread-per-request.

2. **Q: Why do you use ONE mutex instead of multiple mutexes?**
   > One mutex protects all shared fields (`queue`, worker counters, `shutdown`, `slots`, stats), which mathematically **eliminates lock-ordering deadlocks** and keeps the code clean. The trade-off is contention under ultra-short tasks with 16 threads, which we actually observed in `cpu_tiny`.

3. **Q: Why do you use `while` instead of `if` around `pthread_cond_wait()`?**
   > To guard against **spurious wakeups** (OS wakes a thread without a signal) and **stolen wakeups** (another worker grabs the task first). `while` forces the thread to re-check the condition before proceeding.

4. **Q: Why does a worker unlock the mutex before calling `task.function(task.arg)`?**
   > Two reasons: (1) so all worker threads actually run tasks **in parallel**, not one at a time, and (2) so a task can submit child tasks back into the same pool (`test_nested_submissions`) without self-deadlocking.

5. **Q: What happens when the queue is full?**
   > `threadpool_submit()` blocks (sleeps on `not_full`) until a worker pops a task and signals `not_full` (or until shutdown). `threadpool_try_submit()` does **not** block — it returns `-1` immediately.

6. **Q: Why a circular queue instead of a linked list?**
   > A circular array is allocated once with `calloc`, is O(1) for push/pop, avoids `malloc`/`free` per task, is CPU-cache-friendly, and enforces a fixed memory bound.

7. **Q: How does `threadpool_destroy(pool, 1)` differ from `threadpool_destroy(pool, 0)`?**
   > `1` is **graceful shutdown**: workers drain all queued tasks before exiting. `0` is **immediate shutdown**: the queue is cleared (queued tasks dropped), running tasks finish, and workers exit right away.

8. **Q: What if someone calls `threadpool_submit()` while another thread is blocked inside it and `destroy` is called?**
   > `destroy` broadcasts `not_full` and waits on `all_done` while `waiting_submitters > 0`. The blocked submitter wakes up, sees `shutdown != SHUTDOWN_NONE`, decrements `waiting_submitters`, broadcasts `all_done`, unlocks, and returns `-1` — safely before `pool` is freed.

9. **Q: (Your Part) Explain your dynamic resizing algorithm.**
   > A manager thread wakes every **100 ms** via `pthread_cond_timedwait`. First it reaps any exited workers. If `queue_count >= 2`, all current workers are busy, and `current_threads < max_threads`, it spawns **1** new worker. If `queue_count == 0` and idle workers exist above `min_threads` for **5 ticks (~500 ms)**, it increments `shrink_count` and signals `not_empty`; then it retires 1 more idle worker every **200 ms**.

10. **Q: (Your Part) Why did `demo_dynamic` jump `2 → 4 → 6 → 8` instead of `2 → 3 → 4`?**
    > Internally it **does** grow by 1 worker every 100 ms (`2 → 3 → 4 → 5 → 6 → 7 → 8`). `demo_dynamic` samples stats every **200 ms**, so we see every second step!

11. **Q: (Your Part) Why did `demo_dynamic` stay at `8` threads for ~500 ms after finishing all 50 tasks?**
    > Because of `IDLE_TICKS_TO_SHRINK = 5` (5 × 100 ms ≈ 500 ms cooldown). That prevents thrashing — rapidly killing and recreating threads during brief quiet gaps between bursts.

12. **Q: (Your Part) Can dynamic shrinking ever drop a queued task?**
    > **No.** In `worker_loop`, a worker only exits for shrinking if `shrink_count > 0 && queue_count == 0`. If any task arrives before the worker exits, it processes the task instead.

13. **Q: (Your Part) Why `pthread_cond_timedwait` instead of `sleep()` in the manager thread?**
    > If `threadpool_destroy()` is called, broadcasting `manager_cond` wakes the manager thread **immediately** instead of forcing `destroy` to wait up to 100 ms for `sleep()` to finish.

14. **Q: (Your Part) Why pre-allocate `slots[max_threads]` and use 4 `SLOT_*` states?**
    > Each worker holds a pointer to its slot (`worker_slot_t *`). Pre-allocating prevents `realloc()` from moving memory and causing dangling pointers. The 4 states (`EMPTY`, `RUNNING`, `EXITED`, `JOINING`) prevent double-joining and track which threads need `pthread_join()`.

15. **Q: (Your Part) Why unlock `pool->mutex` before `pthread_join()` in `reap_exited_workers()`?**
    > Because a worker might still need to acquire `pool->mutex` to exit (`SLOT_EXITED`). Holding the lock while calling `pthread_join()` would deadlock — and even if it didn't, it would stall all other workers and submitters.

16. **Q: (Your Part) How is `threadpool_get_stats()` thread-safe?**
    > It locks `pool->mutex`, copies all 7 counters together (a consistent snapshot), and unlocks.

17. **Q: Why did the thread pool LOSE to TPR on `io` at `N=50,000`?**
    > Each `io` task sleeps 1–5 ms (mean 3 ms), so a 16-worker pool is capped at `16 / 0.003 ≈ 5,082 tasks/s`. Our TPR benchmark runs batches of **64** threads concurrently, so 64 sleepers finish faster at `N=50,000` where batch startup amortizes (`6,952 tasks/s`). Key OS lesson: I/O-bound workloads need larger pools or async I/O.

18. **Q: Why did Pool-4 beat Pool-16 on `cpu_tiny`?**
    > Each `cpu_tiny` task runs in under a microsecond, so 16 threads contending on a single mutex cause heavy lock contention and CPU cache-line bouncing, slowing throughput down drastically.

19. **Q: In `tests.c`, why doesn't `a->seen_array[a->index] += 1` have a data race without a mutex?**
    > Because every task gets a **unique** `index` (`0` to `99,999`). No two threads ever read or write the same array element.

20. **Q: What are the limitations / future improvements of your project?**
    > (1) Single mutex contends on ultra-tiny tasks with many threads → future work: per-worker work-stealing deques. (2) FIFO only (no task priorities or per-task cancellation). (3) `CLOCK_REALTIME` in manager wait → could upgrade to `CLOCK_MONOTONIC` so NTP clock jumps can't affect intervals. (4) `max_threads` is fixed at creation time for predictable memory usage.
