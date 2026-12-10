#include <dlfcn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
int main(int argc, char **argv) {
    if (argc != 2) return 2;
    void *lib = dlopen("libcuda.so.1", RTLD_NOW);
    if (!lib) {fprintf(stderr,"%s\n",dlerror());return 2;}
    int (*init)(unsigned) = dlsym(lib, "cuInit");
    int (*count)(int *) = dlsym(lib, "cuDeviceGetCount");
    int (*device)(int *,int) = dlsym(lib, "cuDeviceGet");
    int (*name)(char *,int,int) = dlsym(lib,"cuDeviceGetName");
    int (*uuid)(void *,int) = dlsym(lib,"cuDeviceGetUuid");
    if (!init || !count || !device || !name || !uuid) return 3;
    int n=-1,d=-1,rc=init(0);
    if (rc || count(&n) || n!=1 || device(&d,0)) {fprintf(stderr,"CUDA init=%d count=%d\n",rc,n);return 4;}
    unsigned char id[16]; char hardware[160]={0}; char out[41];
    if (uuid(id,d) || name(hardware,sizeof hardware,d)) return 5;
    snprintf(out,sizeof out,"GPU-%02x%02x%02x%02x-%02x%02x-%02x%02x-%02x%02x-%02x%02x%02x%02x%02x%02x",id[0],id[1],id[2],id[3],id[4],id[5],id[6],id[7],id[8],id[9],id[10],id[11],id[12],id[13],id[14],id[15]);
    printf("CUDA-visible devices=%d name=%s uuid=%s\n",n,hardware,out);
    return !strstr(hardware,"GB300") || strcmp(out,argv[1]);
}
