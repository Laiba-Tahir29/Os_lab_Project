# ThreadPool Library

A reusable, thread-safe POSIX thread pool library in C, with dynamic resizing and live statistics.

**Operating Systems Semester Project, Group 18**
Bahria University, Islamabad, Department of Computer Science (BSCS, Semester 5)
Instructor: Madam Sabira Ferox

| Member | Enrollment No. | Main responsibility |
|---|---|---|
| Shaariff Mujtaba Bhatti | 01-134242-112 | Benchmark suite, results and charts |
| Aliza Ibrar | 01-134242-019 | Core library, synchronization, basic demo, unit tests |
| Laiba Tahir | 01-134242-057 | Dynamic resizing, live statistics, dashboard demo, documentation |

---

## Overview

Creating a new thread for every short task (*thread-per-request*) wastes time in the kernel and can exhaust memory under load. This library creates worker threads once and reuses them. Applications submit tasks (a function pointer plus an argument) into a **bounded circular queue**, and the worker threads execute them concurrently.

- **Core fixed pool** (`threadpool_create`): bounded circular queue, **one mutex** and condition variables (`not_empty`, `not_full`, `all_done`).
- **Extra feature: dynamic resizing and live statistics** (`threadpool_create_dynamic`, `threadpool_get_stats`). A manager thread checks the pool about every 100 ms. It adds workers when tasks back up and retires idle workers, staying between `min_threads` and `max_threads`. No task is ever dropped.
- **Benchmark** (`src/benchmark.c`) compares the pool against thread-per-request for `cpu_tiny`, `cpu_heavy`, `io` and `mixed` workloads.
- **10 automated test suites** (`tests/tests.c`), verified with ThreadSanitizer, AddressSanitizer + UBSan, Valgrind Memcheck and Helgrind.

**OS concepts used:** POSIX threads, mutual exclusion, condition variables, the producer–consumer (bounded-buffer) problem, the master–worker model and deadlock avoidance.

## Repository Structure

```text
.
├── README.md              # This file: build, run, usage, members
├── Makefile               # Build, test, sanitizer, benchmark and chart targets
├── include/
│   └── threadpool.h       # Public API and threadpool_stats_t
├── src/
│   ├── threadpool.c       # Queue, workers, manager thread, sync, stats, shutdown
│   └── benchmark.c        # Thread pool vs. thread-per-request benchmark
├── demos/
│   ├── demo_basic.c       # Fixed pool: 4 workers, 12 square tasks
│   └── demo_dynamic.c     # Live dashboard: pool grows 2 -> 8 -> 2
├── tests/
│   ├── tests.c            # 10 unit, stress and edge-case test suites
│   └── expected_output.txt  # Expected output of `make test`
├── scripts/
│   ├── run_demo.sh        # Builds and runs demos and tests in one go
│   └── plot_results.py    # Generates PNG charts from results.csv
├── docs/
│   ├── OS_Project_Group18_Report.pdf   # Technical report (D3)
│   ├── OS_Project_Group18_Slides.pdf   # Presentation slides (D5)
│   ├── OS_Project_Group18_Proposal.pdf # Project proposal (D1)
│   ├── diagrams/          # Architecture, flowchart, worker-slot state diagram
│   ├── screenshots/       # Terminal screenshots used in the report
│   ├── chart_*.png        # Benchmark charts
│   └── output_*.txt       # Captured logs: tests, demos, Valgrind, TSan, ASan, benchmark
└── samples/               # Sample outputs and the full benchmark dataset (CSV)
```

## Requirements

- Ubuntu 22.04 or later (native, VM or WSL2)
- `gcc` and `make`
- Optional: `valgrind`; `python3` with `matplotlib` (only needed for charts)

```bash
sudo apt update && sudo apt install -y build-essential valgrind python3-matplotlib
```

## Build and Run

```bash
make clean && make all      # builds build/demo_basic, demo_dynamic, tests, benchmark

./build/demo_basic          # fixed pool demo
./build/demo_dynamic        # dynamic resizing live dashboard
./scripts/run_demo.sh       # build and run everything in one go
```

The build uses `-std=c11 -O2 -Wall -Wextra -Werror -pthread`, so any compiler warning fails the build.

## Testing

```bash
make test                                  # 10 unit and edge-case test suites
make tsan                                  # ThreadSanitizer build + tests (data races)
make asan                                  # AddressSanitizer + UBSan build + tests
valgrind --leak-check=full ./build/tests   # memory leaks
valgrind --tool=helgrind ./build/tests     # lock misuse / races
```

Expected output is in `tests/expected_output.txt`.

| Check | Result |
|---|---|
| `make test` | All 10 test suites passed (including a 100,000-task exactly-once test) |
| ThreadSanitizer | 0 warnings |
| AddressSanitizer + UBSan | No errors or leaks |
| Valgrind Memcheck | 71 allocs, 71 frees, 0 bytes in use at exit, 0 errors |
| Valgrind Helgrind | 0 errors from 0 contexts |

## Benchmark

```bash
./build/benchmark cpu_tiny  # one workload: cpu_tiny | cpu_heavy | io | mixed
make bench                  # all workloads, 5 repeats -> results.csv
make charts                 # results.csv -> docs/chart_*.png
```

Average time for 10,000 tasks (ms, lower is better):

| Workload | Thread-per-request | Best pool | Speed-up |
|---|---|---|---|
| cpu_tiny | 718.7 | 3.7 (4 workers) | 193× |
| cpu_heavy | 587.7 | 75.9 (16 workers) | 7.7× |
| io | 2,233.9 | 1,984.1 (16 workers) | 1.1× |
| mixed | 1,273.7 | 685.3 (16 workers) | 1.9× |

## API Reference

```c
#include "threadpool.h"
```

| Function | Purpose |
|---|---|
| `threadpool_t *threadpool_create(int num_threads, int queue_capacity)` | Create a fixed-size pool. Returns `NULL` on invalid arguments. |
| `threadpool_t *threadpool_create_dynamic(int min_threads, int max_threads, int queue_capacity)` | Create a dynamically resizing pool with a manager thread. |
| `int threadpool_submit(threadpool_t *pool, void (*fn)(void *), void *arg)` | Enqueue a task. Blocks while the queue is full. Returns `0`, or `-1` if shutting down or invalid. |
| `int threadpool_try_submit(threadpool_t *pool, void (*fn)(void *), void *arg)` | Enqueue without blocking. Returns `-1` immediately if full or shutting down. |
| `void threadpool_wait(threadpool_t *pool)` | Block until all queued and running tasks finish. Can be called repeatedly. |
| `int threadpool_get_stats(threadpool_t *pool, threadpool_stats_t *stats)` | Copy a consistent snapshot of thread counts, queue length and task totals. |
| `void threadpool_destroy(threadpool_t *pool, int finish_pending)` | `1` = graceful (run queued tasks), `0` = immediate (drop queued tasks). Joins all threads and frees all memory. |

### Usage Example

```c
#include "threadpool.h"
#include <stdio.h>

static void print_num(void *arg) {
    printf("Processed %d\n", *(int *)arg);
}

int main(void) {
    threadpool_t *pool = threadpool_create(4, 16);   /* 4 workers, queue of 16 */
    int values[5] = {1, 2, 3, 4, 5};

    for (int i = 0; i < 5; i++)
        threadpool_submit(pool, print_num, &values[i]);

    threadpool_wait(pool);        /* wait for all tasks   */
    threadpool_destroy(pool, 1);  /* graceful shutdown    */
    return 0;
}
```

Compile your own program against the library:

```bash
gcc -std=c11 -pthread -Iinclude my_app.c src/threadpool.c -o my_app
```

## Documentation

The full technical report is in [`docs/OS_Project_Group18_Report.pdf`](docs/OS_Project_Group18_Report.pdf). It covers the design, architecture diagram, data structures, implementation, test cases, performance results and the user manual.
