// Test the production host-side helper against simulated OpenCL events.
// This measures waiting overhead, never mining performance.
#include <cassert>
#include <chrono>
#include <ctime>
#include <cstddef>
#include <cstdio>
#include <cstdlib>
using Clock = std::chrono::steady_clock;
using Us = std::chrono::microseconds;
constexpr int CL_COMPLETE = 0, CL_SUCCESS = 0, CL_QUEUED = 3;
constexpr int CL_EVENT_COMMAND_EXECUTION_STATUS = 0x11d3;
using cl_command_queue = int;
using cl_event = int;
using cl_int = int;
struct Fake {
    int query_error = 0, flush_error = 0, result = 0;
    int flushes = 0, queries = 0, waits = 0;
    bool stale = false;
    int duration = 0;
    Clock::time_point deadline;
} f;

int clFlush(int queue) {
    assert(queue == 1 && f.queries == 0 && f.waits == 0);
    ++f.flushes;
    f.deadline = Clock::now() + Us(f.duration);
    return f.flush_error;
}
int clGetEventInfo(int event, int name, size_t n, int *out, size_t *) {
    assert(f.flushes == 1 && f.waits == 0);
    assert(event == 2 && n == sizeof(int) && name == CL_EVENT_COMMAND_EXECUTION_STATUS);
    ++f.queries;
    *out = f.stale || Clock::now() < f.deadline ? 1 : (f.result ? -1 : CL_COMPLETE);
    return f.query_error;
}
int clWaitForEvents(unsigned n, const int *event) {
    assert(f.flushes == 1 && f.waits == 0 && n == 1 && *event == 2);
    ++f.waits;
    while (Clock::now() < f.deadline) {}  // Simulated busy-waiting driver.
    return f.result;
}
#include "low_la.hpp"

void tests() {
    AthoKernelWait state;
    f = {};
    assert(state.finish(1,2,100) == 0 && f.waits == 1 && f.queries == 1);
    f = {};
    f.flush_error = -5;
    assert(state.finish(1,2,100) == -5 && f.waits == 0 && f.queries == 0);
    f = {};
    f.result = -14;
    assert(state.finish(1,2,100) == -14 && f.waits == 1);
    f = {};
    f.query_error = -30;
    assert(state.finish(1,2,100) == 0 && f.waits == 1 && f.queries == 1);
    assert(state.estimate_us == 0);
    f = {};
    f.duration = 8000;
    assert(state.finish(1,2,100) == 0 && f.waits == 1 && Clock::now() >= f.deadline);
    f = {};
    f.stale = true;
    f.duration = 5000;
    assert(state.finish(1,2,101) == 0 && f.waits == 1 && Clock::now() >= f.deadline);
    assert(state.last_batch == 101);
    f = {};
    f.query_error = -30;
    f.result = -14;
    assert(state.finish(1,2,101) == -14 && f.waits == 1);
}
void bench(int delay, int count, bool low) {
    AthoKernelWait state;
    const auto start = Clock::now();
    const auto cpu = std::clock();
    int queries = 0;
    for (int i=0; i<count; ++i) {
        f = {};
        f.duration = delay;
        if (low) {
            assert(state.finish(1,2,2000000) == 0);
        } else {
            int event = 2;
            clFlush(1);
            clWaitForEvents(1, &event);
        }
        assert(f.waits == 1 && Clock::now() >= f.deadline);
        queries += f.queries;
    }
    const double seconds = std::chrono::duration<double>(Clock::now() - start).count();
    const double used = double(std::clock() - cpu)/CLOCKS_PER_SEC;
    std::printf("mock us=%d count=%d mode=%s cpu_ms=%.2f wall_ms=%.2f queries=%d\n",
                delay,count,low?"adaptive":"busy",used*1000,seconds*1000,queries);
}
int main(int argc, char **argv) {
    tests();
    if (argc == 3) {
        for (bool low : {false,true})
            bench(std::atoi(argv[1]),std::atoi(argv[2]),low);
    }
}
