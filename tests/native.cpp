#ifdef NDEBUG
#undef NDEBUG
#endif
#include "../cpp/scheduler.hpp"
#include <atomic>
#include <cassert>
#include <thread>

int main() {
    using namespace stepquarry;
    Scheduler q(10000, 4);
    q.push(1, 1);
    q.push(2, 2);
    q.push(3, 2);
    for (auto id : {2u, 3u, 1u}) {
        assert(q.claim() == id);
        q.finish(id);
    }
    std::atomic<int> count{};
    std::vector<std::jthread> threads;
    for (int i = 0; i < 4; ++i)
        threads.emplace_back([&, i] {
            for (int n = 1; n <= 2500; ++n) q.push(i*2500+n, n%5);
        });
    threads.clear();
    q.close();
    for (int i = 0; i < 4; ++i)
        threads.emplace_back([&] {
            while (auto id = q.claim()) {
                ++count;
                q.finish(id);
            }
        });
    threads.clear();
    assert(count == 10000);
    assert(decide(1, true, 1, 3) == Action::review);
}
