#pragma once

#include <algorithm>
#include <cstdint>
#include <mutex>
#include <queue>
#include <stdexcept>
#include <unordered_set>
#include <vector>

namespace stepquarry {
using Id = std::uint64_t;
struct Task {
    int priority;
    Id order;
    Id id;
    bool operator<(const Task& other) const noexcept {
        return priority == other.priority ? order > other.order : priority < other.priority;
    }
};

// Handles are opaque. No interpreter-owned objects cross the queue boundary.
class Scheduler {
    std::mutex mutex_;
    std::priority_queue<Task> ready_;
    std::unordered_set<Id> known_;
    std::unordered_set<Id> running_;
    const Id capacity_, slots_;
    Id order_ = 0;
    bool closed_ = false;

public:
    Scheduler(Id capacity, Id slots) : capacity_(capacity), slots_(slots) {
        if (!capacity || !slots) throw std::invalid_argument("invalid queue limits");
    }
    void push(Id id, int priority) {
        std::scoped_lock lock(mutex_);
        if (!id || closed_ || ready_.size() >= capacity_ || !known_.insert(id).second)
            throw std::runtime_error("queue closed, full or duplicate id");
        try {
            ready_.push({priority, order_++, id});
        } catch (...) {
            known_.erase(id);
            throw;
        }
    }
    Id claim() {
        std::scoped_lock lock(mutex_);
        if (ready_.empty() || running_.size() >= slots_) return 0;
        auto id = ready_.top().id;
        running_.insert(id);
        ready_.pop();
        return id;
    }
    void finish(Id id) {
        std::scoped_lock lock(mutex_);
        if (!running_.erase(id)) throw std::runtime_error("unknown lease");
        known_.erase(id);
    }
    void close() {
        std::scoped_lock lock(mutex_);
        closed_ = true;
    }
};

enum class Action { dispatch, reuse, review, exhausted, wait };
inline Action decide(int state, bool unsafe, int attempts, int limit) {
    // States: 0 fresh, 1 dispatched, 2 committed, 3 awaiting approval, 4 uncertain.
    if (state == 2) return Action::reuse;
    if (state == 3) return Action::wait;
    if (state == 4 || (state == 1 && unsafe)) return Action::review;
    if (attempts >= limit) return Action::exhausted;
    return Action::dispatch;
}
} // namespace stepquarry
