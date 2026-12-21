# Operating Systems Project Report — Project #18: Thread Pool Library

**Course:** Operating Systems (BSCS Semester 5)  
**Institution:** Bahria University, Islamabad  
**Project #18:** Thread Pool Library (*A worker pool with a task queue, benchmarked against one thread per request*)  
**Language & Platform:** C11 on Linux (POSIX `pthread` + standard C library; Python `matplotlib` for charts)  
**Group Members:** Aliza Ibrar (`01-134242-019`), Laiba Tahir (`01-134242-057`), Shaariff Mujtaba (`01-134242-112`)

---

## 1. Introduction and Objectives

Modern servers and parallel applications handle thousands of independent tasks (such as client requests, background computations, or I/O operations). Creating a brand-new OS thread (`pthread_create` + `pthread_join`) for every single task introduces heavy kernel overhead: stack allocation, thread control block initialization, scheduler registration, and teardown.

A **Thread Pool** solves this by creating a pool of reusable worker threads once at startup. Producers enqueue tasks into a shared bounded queue, and sleeping workers wake up, execute tasks concurrently, and return to wait for more work.

### Objectives
1. Design and build a reusable, thread-safe C11 POSIX thread pool library (`threadpool.h` + `threadpool.c`) with a bounded circular task queue, blocking/non-blocking submission, `threadpool_wait`, and graceful vs. immediate shutdown.
2. Implement an original extra feature: **Dynamic Pool Resizing with Live Statistics** (`threadpool_create_dynamic` and `threadpool_get_stats`), accompanied by a live terminal dashboard (`demo_dynamic`).
3. Benchmark the thread pool against the **one-thread-per-request** model across 4 workloads (`cpu_tiny`, `cpu_heavy`, `io`, `mixed`), 4 task counts (`100`, `1,000`, `10,000`, `50,000`), and 4 pool sizes (`2`, `4`, `8`, `16`), repeated 5 times each, and plot comparison charts.
4. Verify correctness, memory safety, and race-freedom using unit/edge-case tests, `-Wall -Wextra -Werror`, ThreadSanitizer (`-fsanitize=thread`), AddressSanitizer (`-fsanitize=address,undefined`), and Valgrind (`memcheck` and `helgrind`).

---

## 2. Operating Systems Concepts Used

1. **POSIX Threads (`pthread`)**: User-level API backed by Linux kernel threads (`clone()`). Threads share the same process virtual address space (heap, globals) while each having its own stack and registers.
2. **Mutual Exclusion (`pthread_mutex_t`)**: Ensures only one thread at a time reads or modifies shared pool state (`queue`, `queue_head`, `queue_tail`, `queue_count`, `active_workers`, `shutdown`, and statistics). Using **one** mutex eliminates lock-ordering deadlocks.
3. **Condition Variables (`pthread_cond_t`)**: Allow threads to sleep in the kernel without wasting CPU cycles until a condition becomes true (`not_empty`, `not_full`, `all_done`, `manager_cond`). Always wrapped in `while` loops to handle spurious wakeups and stolen wakeups.
4. **Producer–Consumer Problem**: Submitters act as *producers* pushing tasks into a bounded circular buffer (`queue_capacity`); worker threads act as *consumers* popping tasks. Full-queue backpressure (`not_full`) and empty-queue waiting (`not_empty`) coordinate both sides.
5. **Race Conditions**: Unsynchronized concurrent updates to `queue_count` or `tasks_completed` would lose updates or corrupt pointers. Protecting all shared fields under `pool->mutex` prevents data races.
6. **Deadlock Avoidance**:
   - Single-mutex design (impossible to acquire two locks in opposite orders).
   - `pool->mutex` is **unlocked before executing `task.function(task.arg)`**, so tasks can even submit nested tasks to the same pool without self-deadlock.
   - `pool->mutex` is **unlocked before calling `pthread_join`**, preventing join-vs-lock deadlocks.
   - `threadpool_destroy` broadcasts all condition variables so no sleeping thread can hang forever.
7. **Thread Creation & Context Switch Overhead**: Spawning thousands of threads wastes time in kernel allocation and increases context-switching overhead when runnable threads outnumber CPU cores (`12` logical cores on the test system).

---

## 3. System Design & Architecture

### Architecture Diagram

```text
Producers (Caller Threads)
   |  threadpool_submit() / threadpool_try_submit()
   v
+-------------------------------------------------------------------+
|                   threadpool_t (Protected by ONE mutex)           |
|                                                                   |
|  [ Circular Task Queue: task_t queue[queue_capacity] ]            |
|    queue_head ---> [ T1 ][ T2 ][ T3 ][   ] <--- queue_tail        |
|                                                                   |
|  Condition Variables:                                             |
|    - not_empty    (workers wait when queue_count == 0)            |
|    - not_full     (submitters wait when queue is full)            |
|    - all_done     (threadpool_wait waits until idle)              |
|    - manager_cond (dynamic manager sleeps ~100 ms / wakes early)  |
+-------------------------------------------------------------------+
   |                         |                         ^
   v (pop task)              v (pop task)              | (every 100 ms)
[Worker 0]               [Worker k]            [Manager Thread]
   | unlock mutex            | unlock mutex    (Dynamic mode only:
   v                         v                  grows up to max_threads,
task.function(arg)       task.function(arg)     shrinks down to min_threads)
```

### Key Data Structures (`src/threadpool.c`)

- **`task_t`**: Stores `void (*function)(void *)` and `void *arg`.
- **`worker_slot_t`**: Stores `pthread_t thread`, `int state` (`SLOT_EMPTY`, `SLOT_RUNNING`, `SLOT_EXITED`, `SLOT_JOINING`), and back-pointer `threadpool_t *pool`. Pre-allocating `max_threads` slots avoids array reallocation while threads are running.
- **`threadpool_t`**: Holds `mutex`, the 4 condition variables, the circular buffer (`queue`, `queue_capacity`, `queue_head`, `queue_tail`, `queue_count`), worker counters (`min_threads`, `max_threads`, `current_threads`, `active_workers`, `shrink_count`), `shutdown`, `waiting_submitters`, and live stats (`tasks_submitted`, `tasks_completed`, `peak_queue_length`).

### Flowcharts: Submit & Worker Loop

```text
threadpool_submit(pool, fn, arg):
  lock(mutex)
  while (queue_count == queue_capacity && shutdown == 0):
      cond_wait(not_full, mutex)
  if (shutdown != 0):
      unlock(mutex); return -1
  enqueue_task(fn, arg)       // copies into queue[tail], signals not_empty
  unlock(mutex); return 0

worker_loop(slot):
  lock(mutex)
  loop forever:
      while (queue_count == 0 && shutdown == 0 && shrink_count == 0):
          cond_wait(not_empty, mutex)
      if (immediate shutdown || (graceful shutdown && queue_count == 0)):
          break
      if (shrink_count > 0 && queue_count == 0):
          shrink_count--; break
      pop task from queue[head]; active_workers++; cond_signal(not_full)
      unlock(mutex)
      task.function(task.arg) // executes concurrently!
      lock(mutex)
      active_workers--; tasks_completed++
      if (queue_count == 0 && active_workers == 0):
          cond_broadcast(all_done)
  current_threads--; slot->state = SLOT_EXITED
  unlock(mutex)
```

---

## 4. Core Algorithm Excerpts

### Spurious-Wakeup-Safe Worker Wait (`src/threadpool.c`)
```c
while (pool->queue_count == 0 &&
       pool->shutdown == SHUTDOWN_NONE &&
       pool->shrink_count == 0) {
    pthread_cond_wait(&pool->not_empty, &pool->mutex);
}
```
Using `while` instead of `if` guarantees that even if a spurious wakeup occurs or another worker steals the last task first, the worker re-verifies the predicate before touching `queue_head`.

### Unlocking Before Task Execution (`src/threadpool.c`)
```c
pthread_mutex_unlock(&pool->mutex);
task.function(task.arg);
pthread_mutex_lock(&pool->mutex);
```
This short critical-section discipline lets all `N` workers execute tasks truly in parallel and enables tasks to submit additional child tasks (`test_nested_submissions`).

---

## 5. Extra Feature: Dynamic Pool Resizing & Live Statistics

Fixed thread pools waste memory if sized for peak load during quiet periods, or build a backlog if sized too small. Our extra feature adds:

1. **`threadpool_create_dynamic(min_threads, max_threads, queue_capacity)`**:
   - Starts with `min_threads` workers and one lightweight `manager_loop` thread.
   - Every `~100 ms` (using `pthread_cond_timedwait` on `manager_cond` so shutdown wakes it immediately without waiting 100 ms):
     - Reaps any `SLOT_EXITED` workers via `pthread_join` outside the mutex.
     - **Scale Up**: If `queue_count >= 2` and all active workers are busy (`active_workers == current_threads`) and `current_threads < max_threads`, spawns an additional worker into an empty slot.
     - **Scale Down**: If `queue_count == 0` and idle workers exist above `min_threads` for 5 consecutive ticks (~500 ms), increments `shrink_count` and signals `not_empty`. A worker **only** exits for shrink when `queue_count == 0`, guaranteeing zero task loss.
2. **`threadpool_get_stats(pool, &stats)`**:
   - Returns a mutex-consistent snapshot of `current_threads`, `busy_workers`, `idle_workers`, `queue_length`, `tasks_submitted`, `tasks_completed`, and `peak_queue_length`.
3. **Live Terminal Dashboard (`demos/demo_dynamic.c`)**:
   - Samples `threadpool_get_stats()` every `200 ms` while a burst of 50 tasks (120 ms each) arrives, visibly demonstrating scaling from `2 -> 4 -> 6 -> 8` threads during the burst and shrinking `8 -> 7 -> 6 -> 5 -> 4 -> 3 -> 2` once idle.

---

## 6. Benchmark Setup, Results & Analysis

### Experimental Setup
- **Machine**: Ubuntu 26.04 LTS (WSL2 on Windows), `12` logical CPU cores, compiled with `gcc 15.2.0` (`-std=c11 -O2 -pthread`).
- **Timing**: `clock_gettime(CLOCK_MONOTONIC)` measuring total wall-clock execution time (including pool creation/destruction for the pool, and batched `pthread_create`/`pthread_join` with `TPR_BATCH_SIZE = 64` for Thread-Per-Request).
- **Repetitions**: Every configuration was executed **5 times** and averaged.
- **Workloads**:
  1. `cpu_tiny`: 500 integer arithmetic operations per task.
  2. `cpu_heavy`: Prime counting up to 3,000 per task.
  3. `io`: Simulated I/O sleep of 1–5 ms (`(1 + (id % 5)) * 1000` µs via `nanosleep`).
  4. `mixed`: Even tasks count primes up to 2,000; odd tasks sleep 1–3 ms.

### Results Summary (Selected Key Task Counts: `N = 1,000`, `10,000`, `50,000`)

*(Full 80-row dataset is stored in `results.csv`, with terminal logs in `docs/output_benchmark_cpu.txt` and `docs/output_benchmark_io_mixed.txt`.)*

#### Workload 1: `cpu_tiny`
| Tasks | TPR (ms) | Pool-2 (ms) | Pool-4 (ms) | Pool-8 (ms) | Pool-16 (ms) | Best Speedup vs TPR |
|---:|---:|---:|---:|---:|---:|---:|
| 100 | 12.910 | **0.281** | 0.660 | 1.399 | 2.265 | **45.9x** (Pool-2) |
| 1,000 | 67.939 | **0.494** | 0.960 | 1.687 | 6.159 | **137.5x** (Pool-2) |
| 10,000 | 718.651 | 9.407 | **3.722** | 14.689 | 118.712 | **193.1x** (Pool-4) |
| 50,000 | 3068.749 | 63.086 | **23.471** | 86.942 | 630.736 | **130.7x** (Pool-4) |

#### Workload 2: `cpu_heavy`
| Tasks | TPR (ms) | Pool-2 (ms) | Pool-4 (ms) | Pool-8 (ms) | Pool-16 (ms) | Best Speedup vs TPR |
|---:|---:|---:|---:|---:|---:|---:|
| 100 | 5.449 | 2.927 | **2.164** | 2.266 | 2.571 | **2.52x** (Pool-4) |
| 1,000 | 58.330 | 26.488 | 13.051 | 10.260 | **9.788** | **5.96x** (Pool-16) |
| 10,000 | 587.741 | 318.141 | 199.246 | 117.493 | **75.872** | **7.75x** (Pool-16) |
| 50,000 | 3059.453 | 1810.461 | 1158.491 | 705.369 | **419.234** | **7.30x** (Pool-16) |

#### Workload 3: `io` (1–5 ms sleep)
| Tasks | TPR (ms) | Pool-2 (ms) | Pool-4 (ms) | Pool-8 (ms) | Pool-16 (ms) | Pool-16 Throughput (tasks/s) |
|---:|---:|---:|---:|---:|---:|---:|
| 100 | 32.685 | 159.580 | 81.335 | 43.742 | **27.313** | 3,661.3 |
| 1,000 | 244.800 | 1571.798 | 786.922 | 395.228 | **201.360** | 4,966.2 |
| 10,000 | 2233.899 | 15933.128 | 7919.534 | 3957.062 | **1984.124** | 5,040.0 |
| 50,000 | **7191.502** | 79686.670 | 39660.826 | 19734.557 | 9837.863 | 5,082.4 |

#### Workload 4: `mixed`
| Tasks | TPR (ms) | Pool-2 (ms) | Pool-4 (ms) | Pool-8 (ms) | Pool-16 (ms) | Best Speedup vs TPR |
|---:|---:|---:|---:|---:|---:|---:|
| 100 | 29.544 | 55.843 | 29.031 | 21.305 | **11.129** | **2.65x** (Pool-16) |
| 1,000 | 169.232 | 554.927 | 273.709 | 137.446 | **70.649** | **2.40x** (Pool-16) |
| 10,000 | 1273.721 | 5598.436 | 2774.310 | 1378.297 | **685.259** | **1.86x** (Pool-16) |
| 50,000 | 5865.666 | 28081.423 | 13900.037 | 6896.467 | **3416.933** | **1.72x** (Pool-16) |

### Generated Charts (in `docs/`)
- `docs/chart_time_vs_tasks_cpu_tiny.png` & `docs/chart_throughput_vs_pool_cpu_tiny.png`
- `docs/chart_time_vs_tasks_cpu_heavy.png` & `docs/chart_throughput_vs_pool_cpu_heavy.png`
- `docs/chart_time_vs_tasks_io.png` & `docs/chart_throughput_vs_pool_io.png`
- `docs/chart_time_vs_tasks_mixed.png` & `docs/chart_throughput_vs_pool_mixed.png`

### Analysis: Why the Thread Pool Wins or Loses
1. **`cpu_tiny` (Thread Pool wins massively — up to 193x faster):** Each task takes well under a microsecond, whereas `pthread_create` + `pthread_join` takes ~60–70 µs per task in TPR. Notice also that Pool-2/Pool-4 outperform Pool-16 here because 16 threads contending on a single mutex for sub-microsecond tasks cause lock contention and cache-line bouncing, whereas 4 workers match the workload's synchronization cost best.
2. **`cpu_heavy` (Thread Pool wins consistently — up to 7.75x faster):** Each task does meaningful prime-counting work (~60–90 µs single-thread equivalent), so adding workers scales throughput steadily from Pool-2 (27.6k/s) up to Pool-16 (119.3k/s at `N=50,000`), while TPR wastes time creating 50,000 threads and oversubscribing the 12 CPU cores (64 threads active per batch).
3. **`io` (Small fixed pools lose at large `N`; Pool-16 wins at `N=100..10,000`):** Because tasks spend almost 100% of their time sleeping (`nanosleep` 1–5 ms, mean 3 ms), throughput is bounded by `pool_size / 3 ms` (~333 tasks/sec per thread: Pool-2 ≈ 627/s, Pool-16 ≈ 5,082/s). TPR runs `TPR_BATCH_SIZE = 64` threads concurrently, reaching 6,952.7 tasks/s at `N = 50,000` where batch startup amortizes. For `N = 100..10,000`, Pool-16 still beats TPR (`1,984 ms` vs `2,234 ms` at `N=10,000`) because TPR pays the cost of spawning 10,000 threads. **Key OS lesson:** I/O-bound workloads benefit from larger pools (e.g., 32–64+ threads) or non-blocking async I/O, not small CPU-sized pools.
4. **`mixed` (Pool-8 matches TPR; Pool-16 wins by 1.72x–2.65x):** When half the tasks are CPU-bound and half are I/O-bound, Pool-16 overlaps I/O sleeps while still keeping CPU cores busy without TPR's 50,000-thread creation overhead.

---

## 7. Testing, Edge Cases & Sanitizer Results

All 10 test suites in `tests/tests.c` compiled cleanly with `-std=c11 -O2 -Wall -Wextra -Werror -pthread` and passed across standard release builds, ThreadSanitizer, AddressSanitizer + UBSan, Valgrind Memcheck, and Valgrind Helgrind:

| Check / Tool | Command | Outcome | Notes |
|---|---|---|---|
| Unit & Edge-Case Suite | `make test` | **10/10 PASS** | Includes 100,000-task exact-once test, queue cap=1, nested tasks, shutdown modes, dynamic grow/shrink |
| ThreadSanitizer | `make tsan` | **10/10 PASS, 0 races** | Built with `-fsanitize=thread -O1 -g` |
| AddressSanitizer + UBSan | `make asan` | **10/10 PASS, 0 leaks/UB** | Built with `-fsanitize=address,undefined -O1 -g` |
| Valgrind Memcheck | `valgrind --leak-check=full --show-leak-kinds=all ./build/tests` | **0 leaks, 0 errors** | `71 allocs, 71 frees, 2,823,544 bytes allocated`, `0 bytes in 0 blocks` in use at exit |
| Valgrind Helgrind | `valgrind --tool=helgrind ./build/tests` | **0 errors** | `ERROR SUMMARY: 0 errors from 0 contexts` |

---

## 8. Limitations and Future Work

1. **Single-mutex queue**: Under ultra-short sub-microsecond tasks (`cpu_tiny`) with high thread counts (`16` workers), all workers contend on the single `pool->mutex`. Future work could adopt **work-stealing per-worker deques** to reduce lock contention.
2. **Task priority & cancellation**: Currently tasks execute FIFO and individual queued tasks cannot be cancelled once submitted (only all pending tasks on immediate shutdown).
3. **Fixed slot array upper bound**: Dynamic pools cap growth at `max_threads` specified at creation time, which is safe and predictable but prevents unbounded growth beyond `max_threads`.

---

## 9. Group Contribution Table

| Member | Enrollment | Responsibilities |
|---|---|---|
| Aliza Ibrar | 01-134242-019 | Core thread pool library (`threadpool.h`, `threadpool.c` circular queue, mutex/condition-variable synchronization, graceful/immediate shutdown), `demo_basic.c`, unit & edge-case tests (`tests.c`) |
| Laiba Tahir | 01-134242-057 | Extra feature: Dynamic pool resizing (`threadpool_create_dynamic`, `manager_loop`), live statistics (`threadpool_get_stats`), `demo_dynamic.c` live dashboard, dynamic resizing tests, documentation & viva guide |
| Shaariff Mujtaba | 01-134242-112 | Benchmark suite (`benchmark.c` — thread-per-request vs. thread pool across all 4 workloads), `results.csv`, Matplotlib visualization (`plot_results.py`), comparison charts & performance analysis |

---

## 10. Captured Terminal Outputs (For Screenshots)

Real program outputs captured in `docs/`:
- `docs/output_demo_basic.txt` — Basic square-calculation viva demo
- `docs/output_demo_dynamic.txt` — Live 200 ms dynamic resizing dashboard (`2 -> 8 -> 2`)
- `docs/output_tests.txt` — All 10 unit & edge-case tests
- `docs/output_valgrind_memcheck.txt` — Valgrind leak-check summary (0 leaks)
- `docs/output_valgrind_helgrind.txt` — Valgrind Helgrind race-check summary (0 errors)
- `docs/output_benchmark_cpu.txt` & `docs/output_benchmark_io_mixed.txt` — Benchmark tables
