"""Conservative row-run component prefilter for packed head tiles.

The final glyph and line tests still inspect the exact pixels. This prefilter
only discards a tile if no component can have the necessary shape. Extremely
fragmented rows bypass it and are processed by the original CPU reader.
"""

SOURCE = r"""
constexpr int ROW_LIMIT=20;
struct Components {
    unsigned char mask[104*220];
    unsigned short run[104*ROW_LIMIT];
    int parent[104*ROW_LIMIT];
    int count[104];
};

__device__ __forceinline__ int root(int* parent, int v) {
    // All changes point towards a smaller row-major index.
    while (true) {
        int p=atomicAdd(parent+v,0);
        if (p==v) return v;
        v=p;
    }
}

__device__ __forceinline__ void unite(int* parent, int v, int u) {
    while (true) {
        int a=root(parent,v), b=root(parent,u);
        if (a==b) return;
        int hi=max(a,b), lo=min(a,b);
        int was=atomicCAS(parent+hi,hi,lo);
        if (was==hi) return;
        v=lo; u=was;
    }
}

__device__ bool possible(Components& s, const u8* src, int w, int h, int W, int H,
                         int left, int top, int cols, int rows, bool shirt) {
    int lane=threadIdx.x;
    for (int k=lane;k<rows*cols;k+=blockDim.x) {
        int p=pixel(left+k%cols,top+k/cols,w,h,W,H);
        s.mask[k]=white(src+p,shirt?149:140,shirt?167:165);
    }
    __syncthreads();
    // Horizontal dilation by seven columns is a three-pixel expansion at
    // either boundary. Merge the overlapping or touching intervals here.
    int n=0, pad=shirt?3:0;
    if (lane<rows) {
        int begin=-1, last=-1;
        for (int x=0;x<=cols;++x) {
            bool fg=x<cols && s.mask[lane*cols+x];
            if (begin>=0 && (x==cols || (fg && x-last>2*pad+1))) {
                if (n==ROW_LIMIT) { n++; break; }
                int k=lane*ROW_LIMIT+n++;
                s.run[k]=max(begin-pad,0) | (min(last+pad,cols-1)<<8);
                s.parent[k]=k;
                begin=-1;
            }
            if (fg) {
                if (begin<0) begin=x;
                last=x;
            }
        }
        s.count[lane]=n;
    }
    if (__syncthreads_or(n>ROW_LIMIT)) return true;
    // A one-column overlap after expanding either row by one gives the
    // original OpenCV eight-neighbour connectivity, including diagonals.
    for (int k=lane+ROW_LIMIT;k<rows*ROW_LIMIT;k+=blockDim.x) {
        int y=k/ROW_LIMIT;
        if (k%ROW_LIMIT>=s.count[y]) continue;
        int r=s.run[k], x0=(r&255)-1, x1=(r>>8)+1;
        for (int j=0;j<s.count[y-1];++j) {
            int v=(y-1)*ROW_LIMIT+j;
            int up=s.run[v];
            if ((up&255)>x1) break;
            if ((up>>8)>=x0) unite(s.parent,k,v);
        }
    }
    __syncthreads();
    for (int k=lane;k<rows*ROW_LIMIT;k+=blockDim.x) {
        if (k%ROW_LIMIT<s.count[k/ROW_LIMIT])
            atomicExch(s.parent+k,root(s.parent,k));
    }
    __syncthreads();
    bool candidate=false;
    for (int k=lane;k<rows*ROW_LIMIT;k+=blockDim.x) {
        int y=k/ROW_LIMIT;
        if (k%ROW_LIMIT>=s.count[y] || s.parent[k]!=k) continue;
        if (shirt ? (y<6 || y>84) : (y<1 || y+18>=rows)) continue;
        int x0=cols, x1=0, height=0, area=0;
        // The root is in the first component row. Its last possible legal
        // row plus one is sufficient to detect excessive height.
        int last=min(rows-1,y+(shirt?10:20));
        for (int v=y;v<=last;++v) {
            bool connected=false;
            for (int j=0;j<s.count[v];++j) {
                int i=v*ROW_LIMIT+j;
                if (s.parent[i]!=k) continue;
                int a=s.run[i]&255, b=s.run[i]>>8;
                x0=min(x0,a); x1=max(x1,b); area+=b-a+1;
                connected=true;
            }
            if (!connected) break;
            height=v-y+1;
        }
        int width=x1-x0+1;
        if (shirt) {
            int cx=x0+width/2, cy=y+height/2;
            candidate |= height>=5 && height<=10 && width>=25 && width<=170
                && 100*area>=60*width*height && x0>=3 && x1+1<217
                && abs(cx-110)<=18 && cy>=14 && cy<=85;
        } else {
            candidate |= height>=15 && height<=20 && width>=8 && width<=11
                && 100*area>=52*width*height && x0>=1 && x0+36<cols
                && y+top>25 && y+top<650 && x0+left>15 && x0+left<1200;
        }
    }
    return __syncthreads_or(candidate);
}
"""
