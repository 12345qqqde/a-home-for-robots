/* 3D 高斯光栅化器（OpenCL，前向渲染，不求导）
 *
 * 目标平台：D-Robotics RDK S600 的 Mali-G78AE（OpenCL 1.2）
 * 为什么不用 CUDA：S600 没有 CUDA，但 Mali 的 OpenCL 是通的
 * （clinfo 实测：Mali-G78AE r0p2，4 CU，23.6GiB 共享内存）
 *
 * 流程（标准 3DGS 前向）：
 *   1. preprocess  每个高斯：世界→相机、3D 协方差→2D 协方差（EWA）、
 *                求 conic（2D 逆协方差）、半径、深度、tile 范围
 *   2. 主机侧     按 tile 分桶 + 桶内按深度排序
 *   3. render     每个像素：从前往后 alpha 混合
 *
 * 高斯参数布局（每个 16 个 float）：
 *   [0..2]  mean xyz
 *   [3..5]  scale xyz
 *   [6..9]  quaternion wxyz
 *   [10..12] color rgb（已从球谐 DC 还原）
 *   [13]    opacity
 *   [14..15] 保留
 */

#define CL_TARGET_OPENCL_VERSION 120
#include <CL/cl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <time.h>

#define MAXG 400000
#define TILE 16

static const char *KERNEL_SRC =
"/* ---------- 公共函数 ---------- */\n"
"float3 quat_rot(float4 q, float3 v){\n"
"  float3 u = (float3)(q.y,q.z,q.w); float s = q.x;\n"
"  return 2.0f*dot(u,v)*u + (s*s - dot(u,u))*v + 2.0f*s*cross(u,v);\n"
"}\n"
"float4 mat3_to_quat(float3 c0, float3 c1, float3 c2){\n"
"  /* 由旋转矩阵列向量求四元数 */\n"
"  float m00=c0.x,m10=c0.y,m20=c0.z, m01=c1.x,m11=c1.y,m21=c1.z, m02=c2.x,m12=c2.y,m22=c2.z;\n"
"  float tr = m00+m11+m22; float4 q;\n"
"  if(tr>0.0f){ float s=sqrt(tr+1.0f)*2.0f; q=(float4)(0.25f*s,(m21-m12)/s,(m02-m20)/s,(m10-m01)/s); }\n"
"  else if(m00>m11 && m00>m22){ float s=sqrt(1.0f+m00-m11-m22)*2.0f; q=(float4)((m21-m12)/s,0.25f*s,(m01+m10)/s,(m02+m20)/s); }\n"
"  else if(m11>m22){ float s=sqrt(1.0f+m11-m00-m22)*2.0f; q=(float4)((m02-m20)/s,(m01+m10)/s,0.25f*s,(m12+m21)/s); }\n"
"  else { float s=sqrt(1.0f+m22-m00-m11)*2.0f; q=(float4)((m10-m01)/s,(m02+m20)/s,(m12+m21)/s,0.25f*s); }\n"
"  return normalize(q);\n"
"}\n"
"\n"
"/* ---------- 1. 预处理：投影 + 2D 协方差 + tile 范围 ---------- */\n"
"__kernel void preprocess(__global const float *g,\n"
"                        __global float *cam,      /* 每个高斯 8 个 float: x,y,z, conic_a,conic_b,conic_c, radius, depth */\n"
"                        __global int   *tiles,    /* 每个高斯 4 个 int: tx0,ty0,tx1,ty1 */\n"
"                        __constant float *view,   /* 12: W2C 3x4 */\n"
"                        __constant float *proj,   /* 4: fx, fy, cx, cy */\n"
"                        const int N, const int W, const int H,\n"
"                        const float tanfovx, const float tanfovy)\n"
"{\n"
"  int i = get_global_id(0);\n"
"  if(i >= N) return;\n"
"  __global const float *p = g + (size_t)i*16;\n"
"  float3 mu = (float3)(p[0],p[1],p[2]);\n"
"  float3 sc = (float3)(p[3],p[4],p[5]);\n"
"  float4 q  = normalize((float4)(p[6],p[7],p[8],p[9]));\n"
"\n"
"  /* 世界 → 相机 */\n"
"  float3 t = (float3)(view[0]*mu.x+view[1]*mu.y+view[2]*mu.z+view[3],\n"
"                      view[4]*mu.x+view[5]*mu.y+view[6]*mu.z+view[7],\n"
"                      view[8]*mu.x+view[9]*mu.y+view[10]*mu.z+view[11]);\n"
"  /* 3D 协方差 Σ = R S Sᵀ Rᵀ */\n"
"  float3 r0 = quat_rot(q,(float3)(1,0,0)) * sc.x;\n"
"  float3 r1 = quat_rot(q,(float3)(0,1,0)) * sc.y;\n"
"  float3 r2 = quat_rot(q,(float3)(0,0,1)) * sc.z;\n"
"  float3 a0=(float3)(r0.x,r1.x,r2.x), a1=(float3)(r0.y,r1.y,r2.y), a2=(float3)(r0.z,r1.z,r2.z);\n"
"  float s00=dot(a0,a0), s01=dot(a0,a1), s02=dot(a0,a2);\n"
"  float s11=dot(a1,a1), s12=dot(a1,a2), s22=dot(a2,a2);\n"
"\n"
"  /* 相机空间协方差（去掉平移） */\n"
"  float3 w0=(float3)(view[0],view[4],view[8]);\n"
"  float3 w1=(float3)(view[1],view[5],view[9]);\n"
"  float3 w2=(float3)(view[2],view[6],view[10]);\n"
"  float3 c0 = (float3)(dot(w0,a0),dot(w0,a1),dot(w0,a2));\n"
"  float3 c1 = (float3)(dot(w1,a0),dot(w1,a1),dot(w1,a2));\n"
"  float3 c2 = (float3)(dot(w2,a0),dot(w2,a1),dot(w2,a2));\n"
"  float v00=dot(c0,c0), v01=dot(c0,c1), v02=dot(c0,c2);\n"
"  float v11=dot(c1,c1), v12=dot(c1,c2), v22=dot(c2,c2);\n"
"\n"
"  /* 投影到图像平面（EWA splatting） */\n"
"  float limx = 1.3f*tanfovx, limy = 1.3f*tanfovy;\n"
"  float tx = clamp(t.x/t.z, -limx, limx) * t.z;\n"
"  float ty = clamp(t.y/t.z, -limy, limy) * t.z;\n"
"  float fx = proj[0], fy = proj[1];\n"
"  float j00 = fx/t.z, j02 = -fx*tx/(t.z*t.z);\n"
"  float j11 = fy/t.z, j12 = -fy*ty/(t.z*t.z);\n"
"  float cov00 = j00*j00*v00 + 2.0f*j00*j02*v02 + j02*j02*v22 + 0.3f;\n"
"  float cov01 = j00*j11*v01 + j00*j12*v02 + j02*j11*v12 + j02*j12*v22;\n"
"  float cov11 = j11*j11*v11 + 2.0f*j11*j12*v12 + j12*j12*v22 + 0.3f;\n"
"\n"
"  /* conic = 2D 协方差的逆 */\n"
"  float det = cov00*cov11 - cov01*cov01;\n"
"  if(det <= 1e-12f){ cam[i*8+6]=0.0f; tiles[i*4]=0; tiles[i*4+1]=0; tiles[i*4+2]=-1; tiles[i*4+3]=-1; return; }\n"
"  float ca = cov11/det, cb = -cov01/det, cc = cov00/det;\n"
"  /* 半径 = 3σ */\n"
"  float mid = 0.5f*(cov00+cov11);\n"
"  float lam = mid + sqrt(max(0.1f, mid*mid - det));\n"
"  float rad = ceil(3.0f*sqrt(lam));\n"
"\n"
"  float px = proj[2] + fx*t.x/t.z;\n"
"  float py = proj[3] + fy*t.y/t.z;\n"
"  __global float *o = cam + (size_t)i*8;\n"
"  o[0]=px; o[1]=py; o[2]=t.z;\n"
"  o[3]=ca; o[4]=cb; o[5]=cc;\n"
"  o[6]=rad; o[7]=p[13];   /* 深度 + 不透明度 */\n"
"  __global int *ti = tiles + (size_t)i*4;\n"
"  ti[0] = max(0, (int)((px-rad)/16.0f));\n"
"  ti[1] = max(0, (int)((py-rad)/16.0f));\n"
"  ti[2] = min((W+15)/16-1, (int)((px+rad)/16.0f));\n"
"  ti[3] = min((H+15)/16-1, (int)((py+rad)/16.0f));\n"
"}\n"
"\n"
"/* ---------- 2. 渲染：逐像素 alpha 混合 ---------- */\n"
"__kernel void render(__global const float *g,\n"
"                     __global const float *cam,\n"
"                     __global const int   *tile_off,   /* 每个 tile 的起始下标 */\n"
"                     __global const int   *tile_list,  /* 排好序的高斯下标 */\n"
"                     __global float *img,              /* W*H*4: rgb + depth */\n"
"                     const int W, const int H)\n"
"{\n"
"  int px = get_global_id(0), py = get_global_id(1);\n"
"  if(px >= W || py >= H) return;\n"
"  int tx = px/16, ty = py/16;\n"
"  int t = ty*((W+15)/16) + tx;\n"
"  int a = tile_off[t], b = tile_off[t+1];\n"
"  float3 C = (float3)(0.0f,0.0f,0.0f); float A = 0.0f; float D = 0.0f;\n"
"  for(int k=a; k<b; k++){\n"
"    int gi = tile_list[k];\n"
"    __global const float *c = cam + (size_t)gi*8;\n"
"    float dx = (float)px - c[0], dy = (float)py - c[1];\n"
"    float power = -0.5f*(c[3]*dx*dx + 2.0f*c[4]*dx*dy + c[5]*dy*dy);\n"
"    if(power > 0.0f) continue;\n"
"    float alpha = min(0.99f, c[7]*exp(power));\n"
"    if(alpha < 1.0f/255.0f) continue;\n"
"    __global const float *p = g + (size_t)gi*16;\n"
"    float w = (1.0f - A)*alpha;\n"
"    C += w*(float3)(p[10],p[11],p[12]);\n"
"    if(D == 0.0f) D = c[2];\n"
"    A += w;\n"
"    if(A > 0.999f) break;\n"
"  }\n"
"  __global float *o = img + ((size_t)py*W + px)*4;\n"
"  o[0]=C.x; o[1]=C.y; o[2]=C.z; o[3]=D;\n"
"}\n";

/* ---------- 主机侧 ---------- */
static int cmp_depth(const void *a, const void *b, void *arg) {
    const float *cam = (const float *)arg;
    int ia = *(const int *)a, ib = *(const int *)b;
    float da = cam[ia * 8 + 2], db = cam[ib * 8 + 2];
    return (da < db) ? -1 : (da > db);
}

static double now_s(void) {
    struct timespec ts; clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec + ts.tv_nsec * 1e-9;
}

int main(int argc, char **argv) {
    if (argc < 6) {
        fprintf(stderr, "用法: %s <gaussians.bin> <out.ppm> <W> <H> <N> [view.txt]\n", argv[0]);
        return 1;
    }
    const char *gpath = argv[1], *opath = argv[2];
    int W = atoi(argv[3]), H = atoi(argv[4]), N = atoi(argv[5]);
    if (N > MAXG) N = MAXG;

    FILE *f = fopen(gpath, "rb");
    if (!f) { fprintf(stderr, "打不开 %s\n", gpath); return 1; }
    float *g = (float *)malloc((size_t)N * 16 * sizeof(float));
    if (fread(g, sizeof(float), (size_t)N * 16, f) != (size_t)N * 16) {
        fprintf(stderr, "高斯数据不足\n"); fclose(f); return 1;
    }
    fclose(f);

    /* ---- OpenCL 初始化 ---- */
    cl_platform_id plat; cl_device_id dev; cl_int err;
    clGetPlatformIDs(1, &plat, NULL);
    clGetDeviceIDs(plat, CL_DEVICE_TYPE_GPU, 1, &dev, NULL);
    char dname[256] = {0};
    clGetDeviceInfo(dev, CL_DEVICE_NAME, sizeof(dname), dname, NULL);
    cl_context ctx = clCreateContext(NULL, 1, &dev, NULL, NULL, &err);
    cl_command_queue q = clCreateCommandQueue(ctx, dev, 0, &err);

    cl_program prog = clCreateProgramWithSource(ctx, 1, &KERNEL_SRC, NULL, &err);
    err = clBuildProgram(prog, 1, &dev, "-cl-fast-relaxed-math", NULL, NULL);
    if (err != CL_SUCCESS) {
        size_t sz = 0; clGetProgramBuildInfo(prog, dev, CL_PROGRAM_BUILD_LOG, 0, NULL, &sz);
        char *log = (char *)malloc(sz + 1); log[sz] = 0;
        clGetProgramBuildInfo(prog, dev, CL_PROGRAM_BUILD_LOG, sz, log, NULL);
        fprintf(stderr, "kernel 编译失败:\n%s\n", log); return 1;
    }
    cl_kernel kpre = clCreateKernel(prog, "preprocess", &err);
    cl_kernel kren = clCreateKernel(prog, "render", &err);

    /* ---- 相机：绕机器人前方看 ---- */
    float view[12] = {1,0,0,0, 0,1,0,0, 0,0,1,0};   /* 默认单位阵（世界=相机） */
    if (argc >= 7) {                                 /* 外部相机：12 个 float 的 W2C 3x4 */
        FILE *vf = fopen(argv[6], "r");
        if (vf) { for (int i = 0; i < 12; i++) if (fscanf(vf, "%f", &view[i]) != 1) break; fclose(vf); }
    }
    float fovy = 1.0472f;                             /* 60° */
    float fy = (float)(H / 2.0) / tanf(fovy / 2.0f);
    float fx2 = fy;
    float proj[4] = {fx2, fy, (float)(W / 2.0), (float)(H / 2.0)};
    float tanx = (float)(W / 2.0) / fx2, tany = (float)(H / 2.0) / fy;

    int ntx = (W + 15) / 16, nty = (H + 15) / 16;
    int ntiles = ntx * nty;

    float *cam = (float *)calloc((size_t)N * 8, sizeof(float));
    int *tiles = (int *)calloc((size_t)N * 4, sizeof(int));
    float *img = (float *)calloc((size_t)W * H * 4, sizeof(float));

    cl_mem bg = clCreateBuffer(ctx, CL_MEM_READ_ONLY | CL_MEM_COPY_HOST_PTR,
                               (size_t)N * 16 * sizeof(float), g, &err);
    cl_mem bcam = clCreateBuffer(ctx, CL_MEM_READ_WRITE, (size_t)N * 8 * sizeof(float), NULL, &err);
    cl_mem btiles = clCreateBuffer(ctx, CL_MEM_READ_WRITE, (size_t)N * 4 * sizeof(int), NULL, &err);
    cl_mem bview = clCreateBuffer(ctx, CL_MEM_READ_ONLY | CL_MEM_COPY_HOST_PTR, sizeof(view), view, &err);
    cl_mem bproj = clCreateBuffer(ctx, CL_MEM_READ_ONLY | CL_MEM_COPY_HOST_PTR, sizeof(proj), proj, &err);
    cl_mem bimg = clCreateBuffer(ctx, CL_MEM_WRITE_ONLY, (size_t)W * H * 4 * sizeof(float), NULL, &err);

    double t0 = now_s();
    /* ---- 1. 预处理 ---- */
    clSetKernelArg(kpre, 0, sizeof(cl_mem), &bg);
    clSetKernelArg(kpre, 1, sizeof(cl_mem), &bcam);
    clSetKernelArg(kpre, 2, sizeof(cl_mem), &btiles);
    clSetKernelArg(kpre, 3, sizeof(cl_mem), &bview);
    clSetKernelArg(kpre, 4, sizeof(cl_mem), &bproj);
    clSetKernelArg(kpre, 5, sizeof(int), &N);
    clSetKernelArg(kpre, 6, sizeof(int), &W);
    clSetKernelArg(kpre, 7, sizeof(int), &H);
    clSetKernelArg(kpre, 8, sizeof(float), &tanx);
    clSetKernelArg(kpre, 9, sizeof(float), &tany);
    size_t gs = N; clEnqueueNDRangeKernel(q, kpre, 1, NULL, &gs, NULL, 0, NULL, NULL);
    clEnqueueReadBuffer(q, bcam, CL_TRUE, 0, (size_t)N * 8 * sizeof(float), cam, 0, NULL, NULL);
    clEnqueueReadBuffer(q, btiles, CL_TRUE, 0, (size_t)N * 4 * sizeof(int), tiles, 0, NULL, NULL);
    double t1 = now_s();

    /* ---- 2. 主机侧分桶 + 排序 ---- */
    int *cnt = (int *)calloc(ntiles + 1, sizeof(int));
    for (int i = 0; i < N; i++) {
        if (tiles[i*4+2] < tiles[i*4]) continue;
        for (int ty = tiles[i*4+1]; ty <= tiles[i*4+3]; ty++)
            for (int tx = tiles[i*4]; tx <= tiles[i*4+2]; tx++)
                cnt[ty*ntx + tx + 1]++;
    }
    for (int t = 0; t < ntiles; t++) cnt[t+1] += cnt[t];
    int total = cnt[ntiles];
    int *list = (int *)malloc((size_t)(total > 0 ? total : 1) * sizeof(int));
    int *fill = (int *)calloc(ntiles, sizeof(int));
    for (int i = 0; i < N; i++) {
        if (tiles[i*4+2] < tiles[i*4]) continue;
        for (int ty = tiles[i*4+1]; ty <= tiles[i*4+3]; ty++)
            for (int tx = tiles[i*4]; tx <= tiles[i*4+2]; tx++) {
                int t = ty*ntx + tx;
                list[cnt[t] + fill[t]++] = i;
            }
    }
    /* 桶内按深度排序：各 tile 互相独立，用 OpenMP 并行（18 核）
       —— 这一步原来是单线程，占了总耗时近一半 */
    #pragma omp parallel for schedule(dynamic, 16)
    for (int t = 0; t < ntiles; t++) {
        int a = cnt[t], b = cnt[t+1];
        for (int i = a + 1; i < b; i++) {
            int v = list[i]; float dv = cam[v*8+2]; int j = i - 1;
            while (j >= a && cam[list[j]*8+2] > dv) { list[j+1] = list[j]; j--; }
            list[j+1] = v;
        }
    }
    double t2 = now_s();

    cl_mem boff = clCreateBuffer(ctx, CL_MEM_READ_ONLY | CL_MEM_COPY_HOST_PTR,
                                 (size_t)(ntiles + 1) * sizeof(int), cnt, &err);
    cl_mem blist = clCreateBuffer(ctx, CL_MEM_READ_ONLY | CL_MEM_COPY_HOST_PTR,
                                  (size_t)(total > 0 ? total : 1) * sizeof(int), list, &err);

    /* ---- 3. 渲染 ---- */
    clSetKernelArg(kren, 0, sizeof(cl_mem), &bg);
    clSetKernelArg(kren, 1, sizeof(cl_mem), &bcam);
    clSetKernelArg(kren, 2, sizeof(cl_mem), &boff);
    clSetKernelArg(kren, 3, sizeof(cl_mem), &blist);
    clSetKernelArg(kren, 4, sizeof(cl_mem), &bimg);
    clSetKernelArg(kren, 5, sizeof(int), &W);
    clSetKernelArg(kren, 6, sizeof(int), &H);
    size_t g2[2] = {(size_t)W, (size_t)H};
    clEnqueueNDRangeKernel(q, kren, 2, NULL, g2, NULL, 0, NULL, NULL);
    clEnqueueReadBuffer(q, bimg, CL_TRUE, 0, (size_t)W*H*4*sizeof(float), img, 0, NULL, NULL);
    double t3 = now_s();

    /* ---- 输出 PPM ---- */
    FILE *o = fopen(opath, "wb");
    fprintf(o, "P6\n%d %d\n255\n", W, H);
    for (int i = 0; i < W*H; i++) {
        unsigned char c[3];
        for (int k = 0; k < 3; k++) {
            float v = img[i*4+k]; v = v < 0 ? 0 : (v > 1 ? 1 : v);
            c[k] = (unsigned char)(v * 255.0f + 0.5f);
        }
        fwrite(c, 1, 3, o);
    }
    fclose(o);

    printf("设备 %s\n", dname);
    printf("高斯 %d  图像 %dx%d  tile %d (%dx%d)  桶内条目 %d\n", N, W, H, ntiles, ntx, nty, total);
    printf("预处理 %.2f ms | 分桶排序 %.2f ms | 渲染 %.2f ms | 合计 %.2f ms (%.1f FPS)\n",
           (t1-t0)*1e3, (t2-t1)*1e3, (t3-t2)*1e3, (t3-t0)*1e3, 1.0/(t3-t0));
    return 0;
}
