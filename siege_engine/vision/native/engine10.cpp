// C ABI for the local TensorRT 10 inference runtime. No Python headers.
// A serialized model is accepted only from the host's integrity-checked cache.
#include <NvInferRuntime.h>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <memory>
#include <new>

namespace {
using namespace nvinfer1;
static_assert(NV_TENSORRT_MAJOR == 10 && NV_TENSORRT_MINOR == 16);
static_assert(sizeof(void*) == 8);

thread_local char last_error[768] {};
void failure(char const* text) noexcept {
    if (text) {
        size_t i = 0;
        for (; i+1 < sizeof(last_error) && text[i]; ++i) last_error[i] = text[i];
        last_error[i] = 0;
    }
}

class Logger final : public ILogger {
public:
    void log(Severity severity, char const* message) noexcept override {
        if (severity <= Severity::kERROR) failure(message);
    }
};
Logger logger;

struct Engine {
    std::unique_ptr<IRuntime> runtime;
    std::unique_ptr<ICudaEngine> engine;
    bool valid() const noexcept {
        if (!engine || engine->getNbIOTensors()!=2 || engine->getNbOptimizationProfiles()!=1 ||
            engine->getTensorIOMode("image")!=TensorIOMode::kINPUT ||
            engine->getTensorIOMode("scores")!=TensorIOMode::kOUTPUT) return false;
        for (auto name : {"image","scores"}) {
            if (engine->getTensorDataType(name)!=DataType::kHALF ||
                engine->getTensorLocation(name)!=TensorLocation::kDEVICE ||
                engine->getTensorFormat(name)!=TensorFormat::kLINEAR) return false;
        }
        return true;
    }
};

struct Context {
    std::unique_ptr<IExecutionContext> ctx;
    int64_t bytes{};
    cudaStream_t stream{};
    bool managed{};
    bool bound{};
    bool sized{};
    void* buffer{};
    int64_t capacity{};
};

bool aligned(void const* p) noexcept {
    return p && (reinterpret_cast<uintptr_t>(p)&255u)==0;
}
} // namespace

#define API extern "C" __declspec(dllexport)
API int32_t studio_abi() noexcept { return 2; }
API int32_t studio_trt() noexcept { return getInferLibVersion(); }
API int32_t studio_build() noexcept { return getInferLibBuildVersion(); }
API char const* studio_error() noexcept { return last_error; }

API Engine* studio_load(void const* data, int64_t size) noexcept {
    last_error[0]=0;
    if (!data || size<16 || size>(256LL<<20)) return nullptr;
    auto e=std::unique_ptr<Engine>(new(std::nothrow) Engine{});
    if (!e) return nullptr;
    e->runtime.reset(createInferRuntime(logger));
    if (!e->runtime) return nullptr;
    e->engine.reset(e->runtime->deserializeCudaEngine(data,static_cast<size_t>(size)));
    if (!e->valid()) {
        if (!last_error[0]) failure("Expected one linear FP16 image-to-scores inference profile");
        return nullptr;
    }
    return e.release();
}
API void studio_unload(Engine* e) noexcept { delete e; }
API int64_t studio_required(Engine* e) noexcept {
    return e ? e->engine->getDeviceMemorySizeV2() : -1;
}

API Context* studio_context(Engine* e, int32_t managed, void* stream) noexcept {
    last_error[0]=0;
    if (!e || !stream) return nullptr;
    auto c=std::unique_ptr<Context>(new(std::nothrow) Context{});
    if (!c) return nullptr;
    c->bytes=e->engine->getDeviceMemorySizeV2();
    c->managed=managed!=0;
    c->bound=!c->managed || !c->bytes;
    c->stream=reinterpret_cast<cudaStream_t>(stream);
    auto strategy=c->managed ? ExecutionContextAllocationStrategy::kUSER_MANAGED
                             : ExecutionContextAllocationStrategy::kSTATIC;
    c->ctx.reset(e->engine->createExecutionContext(strategy));
    return c->ctx ? c.release() : nullptr;
}
API void studio_release(Context* c) noexcept { delete c; }

API int32_t studio_workspace(Context* c, void* memory, int64_t bytes) noexcept {
    if (!c || !c->managed || c->bound || c->sized || !aligned(memory) || bytes<=0)
        return 0;
    if (bytes>=c->bytes) c->ctx->setDeviceMemoryV2(memory,bytes);
    else {
        c->buffer=memory;
        c->capacity=bytes;
    }
    c->bound=true;
    return 1;
}

// Shape is always NCHW. The output rank can differ for OCR and dense heads.
API int32_t studio_shape(Context* c, int32_t n, int32_t d, int32_t h, int32_t w, int64_t* out) noexcept {
    if (!c) return 0;
    c->sized=false;
    if (!c->bound || !out) return 0;
    if (n<1 || n>256 || d<1 || d>16 || h<1 || h>1080 || w<1 || w>1920) return 0;
    Dims x{};
    x.nbDims=4;
    x.d[0]=n; x.d[1]=d; x.d[2]=h; x.d[3]=w;
    if (!c->ctx->setInputShape("image",x)) return 0;
    if (c->buffer) {
        // Never enqueue a dynamic shape against an undersized reservation.
        // This is repeated on shape changes, not while replaying a graph.
        size_t size=c->ctx->updateDeviceMemorySizeForShapes();
        if (!size || size>static_cast<size_t>(c->capacity)) {
            failure("Dynamic inference shape exceeds the activation reservation");
            return 0;
        }
        c->ctx->setDeviceMemoryV2(c->buffer,c->capacity);
    }
    Dims y=c->ctx->getTensorShape("scores");
    if (y.nbDims<2 || y.nbDims>8 || y.d[0]!=n) return 0;
    int64_t elements=1;
    for (int i=0; i<y.nbDims; ++i) {
        if (y.d[i]<1 || y.d[i]>(1LL<<28)/elements) return 0;
        elements*=y.d[i];
        out[i]=y.d[i];
    }
    c->sized=true;
    return y.nbDims;
}

API int32_t studio_run(Context* c, void const* x, void* y, void* stream) noexcept {
    if (!c || !c->bound || !c->sized || stream!=c->stream || !x || !y || x==y)
        return 0;
    return c->ctx->setInputTensorAddress("image",x) &&
           c->ctx->setOutputTensorAddress("scores",y) &&
           c->ctx->enqueueV3(c->stream);
}
