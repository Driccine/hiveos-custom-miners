// SPDX-License-Identifier: Apache-2.0
// Host-side waiting only. Include after the OpenCL 1.2 headers.
#pragma once
#include <algorithm>
#include <chrono>
#include <cstdint>
#include <thread>

struct AthoKernelWait {
    // Owned by one fixed-kernel session, under that session's mutex.
    std::uint64_t last_batch = 0;
    std::int64_t estimate_us = 0;
    bool recalibrate = false;

    cl_int finish(cl_command_queue queue, cl_event event, std::uint64_t batch) {
        using Clock = std::chrono::steady_clock;
        using Us = std::chrono::microseconds;
        const auto started = Clock::now();
        auto elapsed = [&]() -> std::int64_t {
            return std::chrono::duration_cast<Us>(Clock::now() - started).count();
        };
        // Launch before sleeping, including on drivers that buffer commands.
        const cl_int flushed = clFlush(queue);
        if (flushed != CL_SUCCESS) {
            estimate_us = 0;
            return flushed;
        }
        const auto expected = (batch == last_batch) ? estimate_us : 0;
        bool observed_complete = false;
        bool valid_sample = recalibrate;
        bool timed_out = false;
        while (!recalibrate) {
            cl_int status = CL_QUEUED;
            if (clGetEventInfo(event, CL_EVENT_COMMAND_EXECUTION_STATUS,
                               sizeof(status), &status, nullptr) != CL_SUCCESS) break;
            if (status <= CL_COMPLETE) {
                observed_complete = valid_sample = (status == CL_COMPLETE);
                break;
            }
            const auto used = elapsed();
            // Fall back to the driver if queries never show forward progress.
            if (used >= (expected >= 250 ? expected + 500 : 12000)) {
                timed_out = valid_sample = true;
                break;
            }
            const auto remaining = expected - used;
            // Keep the last short interval native to limit oversleep on fast GPUs.
            if (expected >= 250 && remaining > 0 && remaining <= 135) {
                valid_sample = true;
                break;
            }
            std::int64_t sleep_us = 75;
            if (expected >= 250 && remaining > 135)
                sleep_us = std::clamp<std::int64_t>(remaining - 120, 10, 5000);
            std::this_thread::sleep_for(Us(sleep_us));
        }
        // A status observation is not a synchronization point. Always wait and
        // propagate the driver's error before any result buffer can be read.
        const auto before_wait = elapsed();
        const cl_int rc = clWaitForEvents(1, &event);
        const auto actual = elapsed();
        last_batch = batch;
        // If a driver never updates the polled status but then returns at once,
        // take a direct timing sample next time instead of learning the timeout.
        recalibrate = timed_out && rc == CL_SUCCESS && actual - before_wait < 150;
        if (recalibrate || rc != CL_SUCCESS || !valid_sample || actual <= 0 || actual >= 250000) {
            estimate_us = 0;
        } else if (observed_complete && expected >= 250) {
            // The device finished before a poll. Shift the next wake-up earlier.
            estimate_us = std::max<std::int64_t>(0, std::min(actual, expected) - 65);
        } else {
            // A slow clock transition or descheduling must not inflate the next sleep.
            estimate_us = expected > 0 ? std::min(actual, expected + expected / 8 + 50) : actual;
        }
        return rc;
    }
};
