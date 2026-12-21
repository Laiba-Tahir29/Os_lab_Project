# Thread Pool Library in C (Project #18)

**Course:** Operating Systems — BSCS Semester 5B, Bahria University Islamabad  
**Group Members:** Aliza Ibrar (`01-134242-019`), Laiba Tahir (`01-134242-057`), Shaariff Mujtaba (`01-134242-112`)

---

## Overview

This project implements a reusable, thread-safe POSIX thread (`pthread`) pool library in C11 on Linux, together with:

1. **Core Fixed Thread Pool** (`threadpool_create`) using a bounded circular task queue, one mutex, and condition variables (`not_empty`, `not_full`, `all_done`).
2. **Extra Feature — Dynamic Pool Resizing & Live Statistics** (`threadpool_create_dynamic`, `threadpool_get_stats`), where a manager thread checks the queue every ~100 ms to scale worker threads between `min_threads` and `max_threads` without dropping tasks.
3. **Benchmark Suite** (`benchmark.c` + `plot_results.py`) comparing the thread pool against the traditional **one-thread-per-request** model across 4 workloads (`cpu_tiny`, `cpu_heavy`, `io`, `mixed`), task counts (`100`, `1000`, `10000`, `50000`), and pool sizes (`2`, `4`, `8`, `16`).
4. **Comprehensive Unit & Sanitizer Tests** (`tests.c`), verified with `-Wall -Wextra -Werror`, ThreadSanitizer (`make tsan`), AddressSanitizer (`make asan`), and Valgrind Helgrind / Memcheck.
5. **Interactive Demos** (`demo_basic`, `demo_dynamic`, and `scripts/run_demo.sh`).

---

## Features

- Bounded circular task queue with blocking (`threadpool_submit`) and non-blocking (`threadpool_try_submit`) submission.
- Spurious-wakeup-safe condition variable waits (`while` loops around `pthread_cond_wait`).
- `threadpool_wait` to wait until all queued and active tasks finish (callable multiple times).
- Two shutdown modes in `threadpool_destroy`:
  - `finish_pending = 1`: graceful shutdown (finishes all queued tasks first).
  - `finish_pending = 0`: immediate shutdown (drops queued tasks, finishes only running ones).
- Dynamic resizing (`threadpool_create_dynamic`) + live metrics (`threadpool_get_stats`).
- Zero memory leaks, zero data races, and clean error checking on every `malloc`/`calloc`/`pthread_*` call.

---

## Folder Structure

```text
threadpool-library/
├── include/
│   └── threadpool.h          # Public library API and stats struct
├── src/
│   ├── threadpool.c          # Core thread pool + dynamic manager implementation
│   └── benchmark.c           # Thread pool vs thread-per-request benchmark
├── tests/
│   ├── tests.c               # 10 unit & edge-case tests
│   └── expected_output.txt   # Reference passing output for make test
├── demos/
│   ├── demo_basic.c          # Simple square-computing viva demo
│   └── demo_dynamic.c        # Live 200 ms dashboard showing scale-up & shrink
├── samples/
│   ├── README.md             # Index of sample outputs and benchmark data
│   ├── sample_results.csv    # Reference 80-row benchmark dataset
│   └── sample_*.txt          # Captured sample terminal outputs
├── scripts/
│   ├── plot_results.py       # Matplotlib chart generator from results.csv
│   └── run_demo.sh           # Builds and runs all demos + tests
├── docs/
│   ├── Project_Report.md     # Full OS project report (Markdown)
│   ├── Project_Report.docx   # Full OS project report (Word)
│   ├── VIVA_NOTES.md         # Zero-to-viva complete study guide & 20 Q&As
│   ├── Demo_Video_Script.md  # Timed 6.5-minute D4 video recording script
│   └── ...                   # Real terminal output logs & benchmark PNG charts
├── Makefile
├── README.md
└── .gitignore
```

---

## How to Build and Run

### Build All Binaries
```bash
make all
```

### Run Demos
```bash
./build/demo_basic
./build/demo_dynamic
# Or run the full demo script:
./scripts/run_demo.sh
```

### Run Tests & Sanitizers
```bash
make test     # Run unit & edge-case tests
make tsan     # Build & run with ThreadSanitizer (-fsanitize=thread)
make asan     # Build & run with AddressSanitizer + UBSan
```

To run Valgrind manually:
```bash
valgrind --tool=helgrind ./build/tests
valgrind --leak-check=full ./build/tests
```

### Run Benchmarks & Generate Charts
```bash
# Run full benchmark (all 4 workloads, 5 repeats each -> results.csv)
make bench

# Or run a single workload (cpu_tiny | cpu_heavy | io | mixed)
./build/benchmark cpu_tiny

# Generate PNG charts into docs/
make charts
```

---

## API Reference

```c
#include "threadpool.h"
```

| Function | Purpose |
|---|---|
| `threadpool_t *threadpool_create(int num_threads, int queue_capacity)` | Create a fixed-size pool. Returns `NULL` on invalid arguments. |
| `threadpool_t *threadpool_create_dynamic(int min_threads, int max_threads, int queue_capacity)` | Create a dynamically resizing pool with a manager thread. |
| `int threadpool_submit(threadpool_t *pool, void (*fn)(void *), void *arg)` | Enqueue a task; blocks if queue is full. Returns `0` on success, `-1` if shutting down or invalid. |
| `int threadpool_try_submit(threadpool_t *pool, void (*fn)(void *), void *arg)` | Enqueue a task without blocking. Returns `-1` immediately if full or shutting down. |
| `void threadpool_wait(threadpool_t *pool)` | Block until all queued and running tasks complete. |
| `int threadpool_get_stats(threadpool_t *pool, threadpool_stats_t *stats)` | Copy current thread counts, queue length, and task totals into `stats`. |
| `void threadpool_destroy(threadpool_t *pool, int finish_pending)` | Shut down (`1` = finish queued tasks, `0` = drop queued), join all threads, free all memory. |

### Minimal Usage Example

```c
#include "threadpool.h"
#include <stdio.h>

void print_num(void *arg) {
    int *val = (int *)arg;
    printf("Processed %d\n", *val);
}

int main(void) {
    threadpool_t *pool = threadpool_create(4, 16);
    int values[5] = {1, 2, 3, 4, 5};

    for (int i = 0; i < 5; i++) {
        threadpool_submit(pool, print_num, &values[i]);
    }

    threadpool_wait(pool);
    threadpool_destroy(pool, 1);
    return 0;
}
```
