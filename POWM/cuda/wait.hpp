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
