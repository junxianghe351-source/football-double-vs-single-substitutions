// Closed projection over trusted, hash-verified JSON. No filesystem access.
// Each root object has a selector. Unselected values are skipped as byte spans,
// never converted into numbers, strings, dictionaries or JSON output.
#include <map>
#include <string>
#include <string_view>
#include <cstring>
#include <stdexcept>
#include <vector>
using namespace std;
struct Node {
    map<string, Node,less<>> children;
    void load(string_view list) {
        while(!list.empty()){
            auto pos=list.find(' ');auto path=list.substr(0,pos);
            Node *n=this;
            while(!path.empty()){
                auto dot=path.find('.');
                string item(path.substr(0,dot));for(char &c:item)if(c=='~')c=' ';n=&n->children[item];
                if(dot==string_view::npos)break;
                path.remove_prefix(dot+1);
            }
            if(pos==string_view::npos)break;
            list.remove_prefix(pos+1);
        }
    }
};
struct Walker{
    const char *p,*end;char *dst;size_t len;
    void ws(){while(p<end && (*p==' '||*p=='\n'||*p=='\t'||*p=='\r'))++p;}
    char ch(){ws();if(p>=end)throw 1;return *p;}
    void put(char c){dst[len++]=c;}
    void span(const char*start){size_t n=p-start;memcpy(dst+len,start,n);len+=n;}
    void quoted(){
        if(p==end||*p!='"')throw 2;++p;
        while(p<end){
            char c=*p++;
            if(c=='"')return;
            if(c=='\\'){if(p==end)throw 2;++p;}
        } throw 2;
    }
    void skip(){
        char c=ch();
        if(c=='"'){quoted();return;}
        if(c!='{'&&c!='['){
            while(p<end&&*p!=','&&*p!=']'&&*p!='}'&&*p>32)++p;
            return;
        }
        int depth=0;
        do{
            if(p>=end)throw 3;
            char x=*p;
            if(x=='"'){quoted();continue;}
            ++p;
            if(x=='['||x=='{')++depth;
            if(x==']'||x=='}')--depth;
        }while(depth);
    }
    void value(Node& node,int depth){
        if(depth>80)throw 4;
        char c=ch();
        if(c=='['){
            ++p;put('[');bool first=true;
            while(ch()!=']'){
                if(!first){if(*p++!=',')throw 4;put(',');}
                value(node,depth+1);first=false;
            }++p;put(']');return;
        }
        if(c!='{'){
            const char* start=p;skip();span(start);return;
        }
        ++p;put('{');bool first=true,firstOut=true;
        while(ch()!='}'){
            if(!first&&*p++!=',')throw 5;
            first=false;ws();const char*k=p;quoted();auto key=string_view(k+1,p-k-2);
            auto it=node.children.find(key);
            if(it!=node.children.end()){
                if(!firstOut)put(',');firstOut=false;span(k);put(':');
                if(ch()!=':')throw 5;++p;
                value(it->second,depth+1);
            }else{if(ch()!=':')throw 5;++p;skip();}
        }
        ++p;put('}');
    }
};
extern "C" long project(const char*raw,long n,const char*columns,const char*selection,long z,char*output){
    try{
        vector<Node> spec(1);string_view paths(columns);
        while(true){
            auto k=paths.find('|');spec.back().load(paths.substr(0,k));
            if(k==string_view::npos)break;
            spec.emplace_back();paths.remove_prefix(k+1);
        }
        Walker w{raw,raw+n,output,0};
        if(w.ch()!='[')return -1;w.p++;w.put('[');long i=0;
        while(w.ch()!=']'){
            if(i){if(*w.p++!=',')throw 6;w.put(',');}
            if(z && i>=z)throw 7;
            int k=z?selection[i]:0;
            if(k<0||k>=int(spec.size()))throw 7;
            if(!k && z){w.skip();w.put('{');w.put('}');}
            else w.value(spec[k],0);
            ++i;
        }
        w.p++;w.ws();w.put(']');
        if((z&&z!=i)||w.p!=w.end||w.len>size_t(n))return -8;
        return w.len;
    }catch(...){return -9;}
}
