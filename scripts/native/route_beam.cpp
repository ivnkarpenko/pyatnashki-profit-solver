// Anytime bidirectional beam between two snapshots of an incumbent route.
// Hashes guide the heuristic only. Replay checks the exact board and price
// before any improved route is emitted. Input directions describe tiles.
#include <algorithm>
#include <array>
#include <chrono>
#include <cstdint>
#include <iostream>
#include <queue>
#include <random>
#include <string>
#include <unordered_map>
#include <vector>

using Board = std::array<unsigned char, 100>;
using Clock = std::chrono::steady_clock;
struct Node { Board board; uint64_t key; int hole, previous, cost, h, wrong, trace, rank; };
struct Trace { int parent, dir, cost; };
struct Side {
    int dist[100][100], targets[100];
    std::vector<Node> layer;
    std::vector<Trace> trace;
    std::unordered_map<uint64_t,int> seen;
};
int rows, cols, n, cost[4], edge[100][4], taxi[100][100];
uint64_t salt[100][100];
std::mt19937 rng;
Clock::time_point deadline;
std::vector<Board> snapshots;
std::vector<int> holes, prices;
std::vector<uint64_t> keys;
const std::string dirs="UDLR";

int charge(const std::string& route) {
    int total=0;
    for(char ch : route) total+=cost[dirs.find(ch)];
    return total;
}
bool replay(const Board& root, const std::string& route, Board& end) {
    end=root;
    int hole=std::find(end.begin(),end.begin()+n,0)-end.begin();
    for(char ch : route) {
        auto d=dirs.find(ch);
        if(d==std::string::npos || edge[hole][d]<0) return false;
        int next=edge[hole][d];
        std::swap(end[next],end[hole]); hole=next;
    }
    return true;
}
void index_route(const Board& root, const std::string& route) {
    Board board=root;
    int hole=std::find(root.begin(),root.begin()+n,0)-root.begin(), price=0;
    uint64_t key=0;
    for(int i=0;i<n;i++) if(board[i]) key^=salt[board[i]][i];
    holes={hole}; prices={0}; keys={key}; snapshots={board};
    for(char ch : route) {
        int d=dirs.find(ch), next=edge[hole][d], t=board[next];
        key^=salt[t][hole]^salt[t][next]; price+=cost[d];
        std::swap(board[hole],board[next]); hole=next;
        holes.push_back(hole); prices.push_back(price); keys.push_back(key); snapshots.push_back(board);
    }
}
std::string trace_path(const Side& side, int trace, bool backward) {
    std::string answer;
    while(trace>0) {
        const auto& t=side.trace[trace];
        answer+=dirs[t.dir]; trace=t.parent;
    }
    if(!backward) std::reverse(answer.begin(),answer.end());
    return answer;
}
void start(Side& side,int from,int to,bool back) {
    const Board& target=snapshots[to];
    for(int i=0;i<n;i++) side.targets[target[i]]=i;
    int h=0,wrong=0;
    for(int t=1;t<n;t++) for(int i=0;i<n;i++) {
        int g=side.targets[t], dr=g/cols-i/cols, dc=g%cols-i%cols;
        side.dist[t][i]=abs(dr)*cost[(dr>0)^back]+abs(dc)*cost[2+((dc>0)^back)];
    }
    for(int i=0;i<n;i++) if(int t=snapshots[from][i]) {
        h+=side.dist[t][i]; wrong+=(i!=side.targets[t]);
    }
    side.trace.push_back({-1,-1,0});
    side.layer.push_back({snapshots[from],keys[from],holes[from],-1,0,h,wrong,0,0});
    side.seen[keys[from]]=0;
}
// Restrict some trials to corridors traced by each numbered tile. The known
// route remains feasible while many unrelated moves disappear. A tile may
// take a shorter path inside its corridor, or move earlier than in the input.
void corridors(Side& side, const std::string& route, int lo, int hi, bool back,
               int mode, unsigned char allowed[100][100]) {
    bool visited[100][100]={};
    for(int k=lo;k<hi;k++) {
        int d=dirs.find(route[k]), a=holes[k+1], b=holes[k];
        int t=snapshots[k][a];
        if(back) { std::swap(a,b); d^=1; }
        allowed[t][a]|=1<<d;
        visited[t][a]=visited[t][b]=true;
    }
    for(int t=1;t<n;t++) {
        visited[t][side.targets[t]]=true;
        if(mode>=3) {
            // Relax a random subset to adjacent cells, giving the blank room
            // to pass without forcing every tile to follow its old trail.
            bool extra[100]={};
            for(int i=0;i<n;i++) if(visited[t][i]) for(int d=0;d<4;d++) {
                int j=edge[i][d];
                if(j>=0 && rng()%3==0) extra[j]=true;
            }
            for(int i=0;i<n;i++) visited[t][i]|=extra[i];
        }
        for(int i=0;i<n;i++) {
            if(mode>=2 && visited[t][i]) for(int d=0;d<4;d++) {
                int j=edge[i][d^1];
                if(j>=0 && visited[t][j]) allowed[t][i]|=1<<d;
            }
            if(mode==1) for(int d=0;d<4;d++) if(allowed[t][i]&(1<<d))
                allowed[t][edge[i][d^1]]|=1<<(d^1);
        }
        std::fill_n(side.dist[t],n,1000000);
        int target=side.targets[t];
        using Entry=std::pair<int,int>;
        std::priority_queue<Entry,std::vector<Entry>,std::greater<Entry>> queue;
        side.dist[t][target]=0; queue.push({0,target});
        while(!queue.empty()) {
            auto [g,cell]=queue.top(); queue.pop();
            if(side.dist[t][cell]!=g) continue;
            for(int d=0;d<4;d++) {
                int source=edge[cell][d], ng=g+cost[d^back];
                if(source<0 || !(allowed[t][source]&(1<<d)) || side.dist[t][source]<=ng) continue;
                side.dist[t][source]=ng; queue.push({ng,source});
            }
        }
    }
    auto& root=side.layer.front();
    root.h=0;
    for(int i=0;i<n;i++) if(int t=root.board[i]) root.h+=side.dist[t][i];
}
std::string shortcut(const std::string& route,int lo,int hi,int width,bool neutral,int corridor) {
    Side sides[2];
    start(sides[0],lo,hi,false); start(sides[1],hi,lo,true);
    unsigned char allowed[2][100][100]={};
    if(corridor>=0) for(int side=0;side<2;side++)
        corridors(sides[side],route,lo,hi,side,corridor,allowed[side]);
    int limit=prices[hi]-prices[lo]-(neutral?0:1);
    if(sides[0].layer[0].h>limit) return route;
    const int greed=2+rng()%8, placement=rng()%5, jitter=1+rng()%28;
    std::unordered_map<uint64_t,int> old;
    for(int i=lo;i<=hi;i++) old[keys[i]]=i;
    for(int depth=0; depth<2*(hi-lo+8) && Clock::now()<deadline; ++depth) {
        bool back=depth%2;
        Side& side=sides[back]; Side& other=sides[!back];
        std::vector<Node> nextLayer;
        std::unordered_map<uint64_t,int> duplicates;
        for(const Node& cur : side.layer) for(int d=0;d<4;d++) {
            int source=edge[cur.hole][d];
            if(source<0 || source==cur.previous) continue;
            int t=cur.board[source], actual=d^back, g=cur.cost+cost[actual];
            if(corridor>=0 && !(allowed[back][t][source]&(1<<d))) continue;
            int nh=cur.h+side.dist[t][cur.hole]-side.dist[t][source];
            if(g+nh>limit) continue;
            uint64_t key=cur.key^salt[t][source]^salt[t][cur.hole];
            auto visited=side.seen.find(key);
            if(visited!=side.seen.end() && side.trace[visited->second].cost<=g) continue;
            auto dup=duplicates.find(key);
            if(dup!=duplicates.end() && nextLayer[dup->second].cost<=g) continue;
            auto joined=other.seen.find(key);
            auto waypoint=old.find(key);
            if((joined!=other.seen.end() && g+other.trace[joined->second].cost<=limit) ||
               (waypoint!=old.end() && (back ? prices[hi]-prices[waypoint->second] :
                                        prices[waypoint->second]-prices[lo])>=g)) {
                std::string half=trace_path(side,cur.trace,back);
                if(back) half=dirs[actual]+half; else half+=dirs[actual];
                std::string replacement;
                if(joined!=other.seen.end() && g+other.trace[joined->second].cost<=limit) {
                    std::string rest=trace_path(other,joined->second,!back);
                    replacement=back ? rest+half : half+rest;
                } else {
                    int mid=waypoint->second;
                    replacement=back ? route.substr(lo,mid-lo)+half : half+route.substr(mid,hi-mid);
                }
                if(charge(replacement)<=limit && replacement!=route.substr(lo,hi-lo)) {
                    Board end;
                    if(replay(snapshots[lo],replacement,end) && end==snapshots[hi])
                        return route.substr(0,lo)+replacement+route.substr(hi);
                }
            }
            int wrong=cur.wrong+(source==side.targets[t])-(cur.hole==side.targets[t]);
            Node node=cur;
            node.board[cur.hole]=t; node.board[source]=0;
            node.key=key; node.hole=source; node.previous=cur.hole;
            node.cost=g; node.h=nh; node.wrong=wrong;
            // Across one layer g distinguishes axis prices, while h guides
            // the beam towards the specific snapshot in this direction.
            node.rank=(greed*nh+g+placement*wrong)*16+int(rng()%jitter);
            side.trace.push_back({cur.trace,actual,g}); node.trace=side.trace.size()-1;
            if(dup==duplicates.end()) {
                duplicates[key]=nextLayer.size(); nextLayer.push_back(node);
            } else nextLayer[dup->second]=node;
        }
        if(nextLayer.empty()) break;
        if(int(nextLayer.size())>width) {
            std::nth_element(nextLayer.begin(),nextLayer.begin()+width,nextLayer.end(),
                             [](const Node& a,const Node& b){return a.rank<b.rank;});
            nextLayer.resize(width);
        }
        for(const auto& node : nextLayer) side.seen[node.key]=node.trace;
        side.layer=std::move(nextLayer);
    }
    return route;
}
// Advance the reference route by one frame and either move or wait in the
// alternative. Discrepancies may survive across many original windows.
std::string align(const std::string& route,int lo,int hi,int width,bool neutral) {
    Side side;
    start(side,lo,hi,false);
    struct Frame { Node node; int discrepancy; };
    std::vector<Frame> layer={{side.layer[0],0}};
    int weight=1+rng()%6, jitter=16+rng()%90;
    int goalBias=rng()%4;
    std::unordered_map<uint64_t,int> old;
    for(int j=lo+1;j<=hi;j++) old[keys[j]]=j;
    for(int frame=lo+1;frame<=hi && Clock::now()<deadline;frame++) {
        const Board& reference=snapshots[frame];
        int places[100];
        for(int i=0;i<n;i++) places[reference[i]]=i;
        int a=holes[frame],b=holes[frame-1], changed=reference[b];
        std::vector<Frame> next;
        std::unordered_map<uint64_t,int> indices;
        for(const Frame& parent : layer) {
            const Node& cur=parent.node;
            int cell=std::find(cur.board.begin(),cur.board.begin()+n,changed)-cur.board.begin();
            int diff=parent.discrepancy+taxi[cell][b]-taxi[cell][a];
            for(int d=-1;d<4;d++) {
                int source=d<0?cur.hole:edge[cur.hole][d];
                if(source<0 || (d>=0 && source==cur.previous)) continue;
                int t=cur.board[source], g=cur.cost+(d<0?0:cost[d]);
                int h=cur.h+(d<0?0:side.dist[t][cur.hole]-side.dist[t][source]);
                if(g+h>prices[hi]-prices[lo]-(neutral?0:1)) continue;
                int near=diff+(d<0?0:taxi[cur.hole][places[t]]-taxi[source][places[t]]);
                uint64_t key=d<0?cur.key:cur.key^salt[t][source]^salt[t][cur.hole];
                auto dup=indices.find(key);
                if(dup!=indices.end() && next[dup->second].node.cost<=g) continue;
                auto hit=old.find(key);
                if(hit!=old.end() && g<=prices[hit->second]-prices[lo]-(neutral?0:1)) {
                    std::string path=trace_path(side,cur.trace,false);
                    if(d>=0) path+=dirs[d];
                    Board end;
                    if(path!=route.substr(lo,hit->second-lo) &&
                       replay(snapshots[lo],path,end) && end==snapshots[hit->second])
                        return route.substr(0,lo)+path+route.substr(hit->second);
                }
                Node node=cur;
                node.key=key; node.cost=g; node.h=h;
                if(d>=0) {
                    node.board[cur.hole]=t; node.board[source]=0;
                    node.previous=cur.hole; node.hole=source;
                    side.trace.push_back({cur.trace,d,g}); node.trace=side.trace.size()-1;
                }
                node.rank=(g+weight*near+taxi[source][holes[frame]]+goalBias*(g+h)/4)*16+int(rng()%jitter);
                if(dup==indices.end()) {
                    indices[key]=next.size(); next.push_back({node,near});
                } else next[dup->second]={node,near};
            }
        }
        if(next.empty()) break;
        if(int(next.size())>width) {
            std::nth_element(next.begin(),next.begin()+width,next.end(),
                [](const Frame& x,const Frame& y){return x.node.rank<y.node.rank;});
            next.resize(width);
        }
        layer=std::move(next);
    }
    return route;
}
int main() {
    Board root{}, goal{}, end{};
    unsigned seed; double seconds;
    if(!(std::cin>>rows>>cols>>seed>>seconds) || rows<1 || cols<1 ||
        rows>100 || cols>100 || rows*cols>100 || !(seconds>0)) return 2;
    n=rows*cols;
    for(auto& price : cost) if(!(std::cin>>price) || price<0 || price>1000) return 2;
    std::array<bool,100> used{};
    rng.seed(seed);
    for(int i=0;i<n;i++) {
        int t;
        if(!(std::cin>>t) || t<0 || t>=n || used[t]) return 2;
        root[i]=t; used[t]=true;
        edge[i][0]=i+cols<n?i+cols:-1; edge[i][1]=i>=cols?i-cols:-1;
        edge[i][2]=i%cols+1<cols?i+1:-1; edge[i][3]=i%cols?i-1:-1;
        for(int j=0;j<n;j++) {
            salt[i][j]=(uint64_t(rng())<<32)|rng();
            taxi[i][j]=abs(i/cols-j/cols)+abs(i%cols-j%cols);
        }
    }
    std::string best;
    if(!(std::cin>>best) || best.size()>2048 || !replay(root,best,goal)) return 2;
    deadline=Clock::now()+std::chrono::milliseconds(static_cast<long long>(seconds*1000));
    std::string route=best;
    index_route(root,route);
    for(int round=0;route.size()>=4 && Clock::now()<deadline;round++) {
        int len=std::min<int>(route.size(),12+rng()%112);
        int corridor=(round%6==5)?-1:int(rng()%5);
        if(corridor>=0 && round%7==0) len=route.size();
        int lo=rng()%(route.size()-len+1),hi=lo+len;
        int width=32<<(rng()%6);
        std::string candidate=(round%3==0) ? shortcut(route,lo,hi,width,round%9==6,corridor)
                                           : align(route,lo,hi,width,round%11==7);
        if(candidate!=route && replay(root,candidate,end) && end==goal &&
           (charge(candidate)<charge(route) ||
            (charge(candidate)==charge(route) && candidate.size()<=route.size()))) {
            route=candidate;
            if(std::make_pair(charge(route),route.size())<std::make_pair(charge(best),best.size())) {
                best=route; std::cout<<charge(best)<<" "<<best<<std::endl;
            }
            index_route(root,route);
        }
        if(round%97==96 && route!=best) { route=best; index_route(root,route); }
    }
}
