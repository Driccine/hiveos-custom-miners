#pragma once
#include <chrono>
#include <thread>

// Host scheduling only. Query completion before the pageable D2H copy.
// No CUDA callback, stream ownership change or timeout that could lose work.
// The query and the sleep are injectable so CPU tests need no CUDA runtime.
namespace powm_wait {
template <typename Query, typename Sleep, typename Status>
inline Status until_ready(Query query, Sleep sleep, Status not_ready, unsigned ceiling_us) {
    unsigned pause = 125;
    for (;;) {
        Status state = query();
        if (state != not_ready) return state;  // include asynchronous CUDA errors
        if (pause > ceiling_us) pause = ceiling_us;
        sleep(pause);
        if (pause < ceiling_us) pause *= 2;
    }
}
inline void sleep_us(unsigned us) {
    std::this_thread::sleep_for(std::chrono::microseconds(us));
}
}

// A hint per device, reset on each epoch. Ignore slow outliers, follow faster
// launches immediately and grow by at most 5% per launch. No inter-GPU state.
namespace powm_wait {
inline unsigned update_hint(unsigned previous, long long elapsed_us, unsigned target_us) {
    if (elapsed_us < 4000 || !target_us) return 0;
    unsigned sample = static_cast<unsigned>(elapsed_us < target_us ? elapsed_us : target_us);
    if (!previous || sample < previous) return sample;
    unsigned limit = previous + previous / 20;
    return sample < limit ? sample : limit;
}

// One long sleep at the beginning of a predictable kernel. Poll only the
// remaining part with the usual backoff. Near the predicted end keep the
// pauses short. A longer-than-usual launch returns to normal polling.
template <typename Query, typename Sleep, typename Clock, typename Status>
inline Status adaptive(Query query, Sleep sleep, Clock now_us, Status not_ready,
                       unsigned ceiling_us, unsigned hint_us) {
    if (!hint_us) return until_ready(query, sleep, not_ready, ceiling_us);
    Status state = query();
    if (state != not_ready) return state;
    auto left = static_cast<long long>(hint_us) * 4 / 5 - now_us();
    if (left > 0) sleep(static_cast<unsigned>(left));
    for (;;) {
        state = query();
        if (state != not_ready) return state;
        auto remaining = static_cast<long long>(hint_us) - now_us();
        unsigned pause = ceiling_us;
        if (remaining > -1000 && remaining <= 2500) {
            pause = 250;
        } else if (remaining > 2500 && remaining < 2500 + ceiling_us) {
            pause = static_cast<unsigned>(remaining - 2500);
            if (pause < 250) pause = 250;
        }
        sleep(pause);
    }
}
}
