// Optional isolated Windows benchmark. Never linked into the daemon.
// CUpti_ActivityKernel9 / Memcpy6 / Memset4 are the CUDA 12.8 record types.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <cupti_activity.h>
#include <algorithm>
#include <array>
#include <cstdlib>
#include <cstring>
#include <map>
#include <mutex>
#include <string>
#include <vector>

namespace {
using U = uint64_t;
struct Span { U start, end; uint32_t type; };
struct Summary {
    U count[3]{}, elapsed[3]{}, busy[3]{}, union_ns{}, first{}, last{};
    U host_to_device{}, device_to_host{}, device_to_device{}, invalid{}, dropped{}, errors{};
};
struct Family { U count{}, elapsed{}; };
std::vector<Span> spans;
std::map<std::string, Family> families;
std::mutex writer;
Summary stats;
#define PROC(name) decltype(&name) p_##name
PROC(cuptiActivityGetNumDroppedRecords);
PROC(cuptiActivityRegisterCallbacks);
PROC(cuptiActivityGetNextRecord);
PROC(cuptiActivityFlushAll);
PROC(cuptiActivityEnable);
PROC(cuptiActivityDisable);
const CUpti_ActivityKind kinds[] = {
    CUPTI_ACTIVITY_KIND_CONCURRENT_KERNEL, CUPTI_ACTIVITY_KIND_MEMCPY, CUPTI_ACTIVITY_KIND_MEMSET
};

void CUPTIAPI allocate(uint8_t** ptr, size_t* size, size_t* max) {
    *max = 0;
    *size = 2 << 20;
    *ptr = static_cast<uint8_t*>(_aligned_malloc(*size, 16));
    if (!*ptr) {
        *size = 0;
        std::lock_guard lock(writer);
        ++stats.errors;
    }
}

void append(U start, U end, uint32_t type) {
    if (!start || end < start || spans.size() >= 5000000) {
        ++stats.invalid;
        return;
    }
    spans.push_back({start, end, type});
    ++stats.count[type];
    stats.elapsed[type] += end-start;
}

void CUPTIAPI complete(CUcontext context, uint32_t stream, uint8_t* buf, size_t size, size_t valid) {
    size_t lost{};
    CUptiResult code = p_cuptiActivityGetNumDroppedRecords(context,stream,&lost);
    std::lock_guard lock(writer);
    stats.dropped += lost;
    stats.errors += (code != CUPTI_SUCCESS);
    try {
        CUpti_Activity* item = nullptr;
        while (valid) {
            auto status = p_cuptiActivityGetNextRecord(buf,valid,&item);
            if (status == CUPTI_ERROR_MAX_LIMIT_REACHED) break;
            if (status != CUPTI_SUCCESS || !item) {
                ++stats.errors;
                break;
            }
            if (item->kind == kinds[0]) {
                auto k = reinterpret_cast<CUpti_ActivityKernel9*>(item);
                append(k->start, k->end, 0);
                if (k->name && k->end >= k->start && families.size() < 15000) {
                    auto& row = families[k->name];
                    row.elapsed += k->end-k->start;
                    ++row.count;
                }
            } else if (item->kind == kinds[1]) {
                auto m = reinterpret_cast<CUpti_ActivityMemcpy6*>(item);
                append(m->start, m->end, 1);
                if (m->copyKind == CUPTI_ACTIVITY_MEMCPY_KIND_HTOD) stats.host_to_device += m->bytes;
                if (m->copyKind == CUPTI_ACTIVITY_MEMCPY_KIND_DTOH) stats.device_to_host += m->bytes;
                if (m->copyKind == CUPTI_ACTIVITY_MEMCPY_KIND_DTOD) stats.device_to_device += m->bytes;
            } else if (item->kind == kinds[2]) {
                auto m = reinterpret_cast<CUpti_ActivityMemset4*>(item);
                append(m->start, m->end, 2);
            }
        }
    } catch (...) {
        ++stats.errors;
    }
    _aligned_free(buf);
}

U admit(const Span& s, U& through) {
    auto lo = std::max(s.start,through);
    through = std::max(through,s.end);
    return through-lo;
}
} // namespace

#define API extern "C" __declspec(dllexport)
API int begin_activity(HMODULE provider) {
    if (!provider) return -1;
    #define BIND(fn) p_##fn = reinterpret_cast<decltype(&fn)>(GetProcAddress(provider,#fn)); if(!p_##fn) return -2
    BIND(cuptiActivityGetNumDroppedRecords);
    BIND(cuptiActivityRegisterCallbacks);
    BIND(cuptiActivityGetNextRecord);
    BIND(cuptiActivityFlushAll);
    BIND(cuptiActivityEnable);
    BIND(cuptiActivityDisable);
    auto code = p_cuptiActivityRegisterCallbacks(allocate,complete);
    if (code != CUPTI_SUCCESS) return int(code);
    for (auto k : kinds) {
        code = p_cuptiActivityEnable(k);
        if (code != CUPTI_SUCCESS) return int(code);
    }
    return 0;
}

API int end_activity(Summary* out, size_t bytes) {
    if (bytes != sizeof(Summary) || !out) return -3;
    auto code = p_cuptiActivityFlushAll(0);
    if (code != CUPTI_SUCCESS) return int(code);
    for (auto k : kinds) {
        code = p_cuptiActivityDisable(k);
        if (code != CUPTI_SUCCESS) return int(code);
    }
    code = p_cuptiActivityFlushAll(0);
    if (code != CUPTI_SUCCESS) return int(code);
    std::lock_guard lock(writer);
    std::sort(spans.begin(),spans.end(),[](auto& a,auto& b){ return a.start<b.start; });
    U through[3]{};
    if (!spans.empty()) stats.first = spans.front().start;
    for (auto& s : spans) {
        stats.union_ns += admit(s,stats.last);
        stats.busy[s.type] += admit(s,through[s.type]);
    }
    *out = stats;
    return 0;
}

using FamilyCallback = void(*)(const char*,uint64_t,uint64_t);
API void activity_families(FamilyCallback callback) {
    std::lock_guard lock(writer);
    for (auto& [name,f] : families) callback(name.c_str(),f.count,f.elapsed);
}
