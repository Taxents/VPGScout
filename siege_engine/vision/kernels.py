"""Small, header-free CUDA kernels compiled from bundled source only."""
import ctypes

import torch


class Launcher:
    """Keep the driver entry point alive for small, repeatedly launched kernels.

    All kernels in this package take CUDA tensor pointers or signed 32-bit
    counts. Keep each argument alive through cuLaunchKernel. Never share
    argument buffers between the decoder thread and the detector stream.
    """
    def __init__(self, module):
        from torch.cuda._utils import _get_gpu_runtime_library
        self.module=module
        self.function=module.func
        self.driver=_get_gpu_runtime_library()
        self.launch=self.driver.cuLaunchKernel
        self.launch.argtypes=[ctypes.c_void_p,*([ctypes.c_uint]*7),
                              ctypes.c_void_p,ctypes.POINTER(ctypes.c_void_p),ctypes.c_void_p]
        self.launch.restype=ctypes.c_int

    def __call__(self,*,grid,block,args):
        current=torch.cuda.current_stream()
        values=[]
        for a in args:
            if isinstance(a,torch.Tensor) and a.device==current.device:
                values.append(ctypes.c_void_p(a.data_ptr()))
            elif isinstance(a,int) and -(1<<31)<=a<(1<<31):
                values.append(ctypes.c_int32(a))
            else:
                raise ValueError("Invalid kernel input device or count")
        ptrs=(ctypes.c_void_p*len(args))(*(ctypes.addressof(i) for i in values))
        code=self.launch(self.function,*grid,*block,0,current.cuda_stream,ptrs,None)
        if code:
            raise RuntimeError(f"CUDA launch failed ({code})")


def compile_kernel(device, source, entry):
    """Use Torch's bundled NVRTC library without requiring a toolkit install."""
    from torch.cuda._utils import _cuda_load_module, _get_nvrtc_library
    nv = _get_nvrtc_library()
    major, minor = torch.cuda.get_device_capability(device)
    options = (ctypes.c_char_p * 2)(f"--gpu-architecture=sm_{major}{minor}".encode(),
                                    b"--fmad=false")
    prog = ctypes.c_void_p()

    def checked(status):
        if status:
            raise RuntimeError(f"CUDA compiler error for {entry} ({status})")

    checked(nv.nvrtcCreateProgram(ctypes.byref(prog),source.encode(),b"vision.cu",0,None,None))
    try:
        checked(nv.nvrtcCompileProgram(prog,len(options),options))
        size = ctypes.c_size_t()
        checked(nv.nvrtcGetCUBINSize(prog,ctypes.byref(size)))
        cubin = ctypes.create_string_buffer(size.value)
        checked(nv.nvrtcGetCUBIN(prog,cubin))
    finally:
        nv.nvrtcDestroyProgram(ctypes.byref(prog))
    kernel=_cuda_load_module(cubin.raw,[entry])[entry]
    try:
        return Launcher(kernel)
    except (ImportError,AttributeError,TypeError):
        return kernel
