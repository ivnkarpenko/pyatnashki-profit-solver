/* Cost-bounded search between arbitrary configurations, with positive prices.
   Cache hits compare every tile. Hash collisions can only evict an entry. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <limits.h>

enum { MAXCELLS=100, MAXPATH=500, SLOTS=1<<19 };
static int rows, cols, n, price[4], neighbor[MAXCELLS][4], target[MAXCELLS];
static int dist[MAXCELLS][MAXCELLS], line_penalty[2*MAXCELLS];
static int cell_line[2][MAXCELLS], goal_line[2][MAXCELLS];
static unsigned char board[MAXCELLS], goal[MAXCELLS], path[MAXPATH+1];
static uint64_t salt[MAXCELLS][MAXCELLS], nodes;
static unsigned char *cache, *used;
static unsigned short *paid_cache;
static int elapsed_limit, length;
static time_t started;

static uint64_t mix(uint64_t x) {
    x ^= x >> 30; x *= UINT64_C(0xbf58476d1ce4e5b9);
    x ^= x >> 27; x *= UINT64_C(0x94d049bb133111eb);
    return x ^ (x >> 31);
}
static int conflicts(int axis, int line) {
    int tails[MAXCELLS], size=0, count=0;
    int stride=axis?cols:1;
    int first=axis?line:line*cols;
    int steps=axis?rows:cols;
    int end=first+steps*stride;
    if (steps<=64) {
        uint64_t tails_mask=0;
        for (int cell=first;cell<end;cell+=stride) {
            int tile=board[cell];
            if (!tile || goal_line[axis][tile]!=line) continue;
            uint64_t bit=UINT64_C(1)<<goal_line[!axis][tile];
            // Replace the smallest tail at or above this rank. Replacing a
            // tail leaves the LIS length unchanged, so one tile must depart.
            uint64_t higher=tails_mask & -bit;
            tails_mask=(tails_mask ^ (higher & -higher)) | bit;
            count+=higher!=0;
        }
        return count*(axis?price[2]+price[3]:price[0]+price[1]);
    }
    for (int cell=first;cell<end;cell+=stride) {
        int t=board[cell];
        if (!t || goal_line[axis][t]!=line) continue;
        int val=goal_line[!axis][t], k=size;
        while (k && tails[k-1]>=val) --k;
        tails[k]=val;
        if (k==size) size++;
        count++;
    }
    return (count-size)*(axis?price[2]+price[3]:price[0]+price[1]);
}
/* -1 exhaustion, -2 timeout, nonnegative success. */
static int visit(int blank,int prev,int g,int h,int md,int bound,int depth,uint64_t key) {
    if (g+h>bound) return -1;
    if (md==0) { length=depth; return g; }
    if ((++nodes & 65535)==0 && difftime(time(NULL),started)>=elapsed_limit) return -2;
    size_t idx=key & (SLOTS-1);
    unsigned char *entry=cache+idx*n;
    if (used[idx] && paid_cache[idx]<=g && !memcmp(entry,board,n)) return -1;
    used[idx]=1; paid_cache[idx]=(unsigned short)g; memcpy(entry,board,n);
    for(int pass=0;pass<2;pass++) for(int d=0;d<4;d++) {
        int s=neighbor[blank][d];
        if (s<0 || s==prev) continue;
        int t=board[s], delta=dist[t][blank]-dist[t][s], ng=g+price[d];
        if ((delta>0)!=pass || ng+md+delta>bound) continue;
        int ax=d>=2, tile_line=goal_line[ax][t];
        int changed=tile_line==cell_line[ax][s] || tile_line==cell_line[ax][blank];
        int line=tile_line+(ax?rows:0), before=line_penalty[line], nh=h+delta;
        board[blank]=(unsigned char)t; board[s]=0;
        if(changed) { line_penalty[line]=conflicts(ax,tile_line); nh+=line_penalty[line]-before; }
        path[depth]=(unsigned char)d;
        int res=visit(s,blank,ng,nh,md+delta,bound,depth+1,
                      key^salt[t][s]^salt[t][blank]);
        board[s]=(unsigned char)t; board[blank]=0; line_penalty[line]=before;
        if(res!=-1) return res;
    }
    return -1;
}
int main(int argc,char **argv) {
    int incumbent;
    if (scanf("%d%d%d%d",&rows,&cols,&incumbent,&elapsed_limit)!=4 ||
        rows<1 || rows>100 || cols<1 || cols>100 || rows*cols>MAXCELLS ||
        incumbent<0 || incumbent>MAXPATH || elapsed_limit<=0) return 2;
    n=rows*cols;
    for(int d=0;d<4;d++) if(scanf("%d",price+d)!=1 || price[d]<1 || price[d]>100) return 2;
    unsigned char seen[2][MAXCELLS]={{0}};
    for(int side=0;side<2;side++) for(int i=0;i<n;i++) {
        int t; if(scanf("%d",&t)!=1 || t<0 || t>=n || seen[side][t]++) return 2;
        if(side) { goal[i]=(unsigned char)t; target[t]=i; } else board[i]=(unsigned char)t;
    }
    int blank=0,md=0; uint64_t key=0;
    for(int i=0;i<n;i++) {
        int r=i/cols,c=i%cols;
        cell_line[0][i]=r; cell_line[1][i]=c;
        goal_line[0][i]=target[i]/cols; goal_line[1][i]=target[i]%cols;
        neighbor[i][0]=r+1<rows?i+cols:-1; neighbor[i][1]=r?i-cols:-1;
        neighbor[i][2]=c+1<cols?i+1:-1; neighbor[i][3]=c?i-1:-1;
        for(int t=1;t<n;t++) {
            int dr=target[t]/cols-r, dc=target[t]%cols-c;
            dist[t][i]=abs(dr)*price[dr>0]+abs(dc)*price[2+(dc>0)];
            salt[t][i]=mix((uint64_t)(t*n+i+1));
        }
        if(board[i]) { md+=dist[board[i]][i]; key^=salt[board[i]][i]; } else blank=i;
    }
    int h=md;
    for(int k=0;k<rows+cols;k++) {
        line_penalty[k]=conflicts(k>=rows,k>=rows?k-rows:k);
        h+=line_penalty[k];
    }
    cache=malloc((size_t)SLOTS*n); used=calloc(SLOTS,1); paid_cache=malloc(SLOTS*sizeof(*paid_cache));
    if(!cache || !paid_cache || !used) return 3;
    started=time(NULL);
    if(argc==2 && !strcmp(argv[1],"--decision")) {
        int status=visit(blank,-1,0,h,md,incumbent,0,key);
        printf("decision %d %llu ",status,(unsigned long long)nodes);
        if(status>=0)for(int k=0;k<length;k++)putchar("UDLR"[path[k]]);
        putchar('\n');return 0;
    }
    for(int bound=h;bound<incumbent;bound++) {
        printf("floor %d\n",bound); fflush(stdout);
        memset(used,0,SLOTS);
        int res=visit(blank,-1,0,h,md,bound,0,key);
        if(res==-2) { printf("timeout %llu\n",(unsigned long long)nodes); return 0; }
        if(res>=0) {
            printf("solution %d ",res);
            for(int k=0;k<length;k++) putchar("UDLR"[path[k]]);
            printf("\nnodes %llu\n",(unsigned long long)nodes); return 0;
        }
    }
    printf("floor %d\nnodes %llu\n",incumbent,(unsigned long long)nodes); return 0;
}
