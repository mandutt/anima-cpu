// Standalone exercise of the actual patched SnapRefFile API; no model needed.
#include "model/diffusion/anima_snapref.hpp"
#include <cassert>
#include <filesystem>
#include <iostream>
#include <iterator>
#include <unistd.h>
namespace fs=std::filesystem;
using Anima::SnapRefFile;
using Map=std::map<std::string,ggml_tensor*>;
static std::string bytes(const fs::path& p) {
    std::ifstream f(p,std::ios::binary);
    assert(f);
    return std::string(std::istreambuf_iterator<char>(f), {});
}
static void no_staging(const fs::path& dir) {
    for (auto& e:fs::directory_iterator(dir))
        assert(e.path().filename().string().find(".tmp")==std::string::npos);
}
int main(int argc,char** argv) {
    assert(argc==2);
    fs::path dir=fs::absolute(argv[1]); assert(fs::create_directory(dir));
    auto dest=dir/"test.snapref"; Map out;
    struct Shape{int layers;int64_t dim,len;};
    for (auto q:std::vector<Shape>{{0,64,16},{65,64,16},{1,0,16},{1,64,0},{1,65537,16},
                                  {1,65536,32768},{1,65536,32769},{64,65536,65536},{1,1,1}}) {
        {SnapRefFile direct;assert(!direct.create_direct(dest.string(),"fixture","ref",q.layers,q.dim,q.len,out));assert(out.empty());}
        no_staging(dir);
    }
    assert(!fs::exists(dest));
    {
        SnapRefFile direct; assert(direct.create_direct(dest.string(),"fixture","ref",1,64,16,out));
        assert(out.size()==2);
        Map none;assert(!direct.create_direct((dir/"other.snapref").string(),"fixture","other",1,64,16,none));assert(none.empty());
        std::vector<uint16_t> values(64*16);
        for(size_t i=0;i<values.size();++i) values[i]=uint16_t(i%4096);
        for(auto& kv:out) ggml_backend_tensor_set(kv.second,values.data(),0,values.size()*sizeof(uint16_t));
        auto legacy=dir/"legacy.snapref";
        assert(SnapRefFile::save(legacy.string(),"fixture",1,64,16,[&](const auto& key){return out.at("ref."+key);}));
        assert(direct.commit_direct(dest.string()));
        assert(bytes(dest)==bytes(legacy));no_staging(dir);
    }
    out.clear();
    {
        SnapRefFile check; assert(check.open(dest.string(),"fixture","ref",1,64,16,out));
        assert(out.size()==2);std::vector<uint16_t> values(64*16);
        for(auto& kv:out) {ggml_backend_tensor_get(kv.second,values.data(),0,values.size()*sizeof(uint16_t));
        for(size_t i=0;i<values.size();++i)assert(values[i]==i%4096);}
    }
    out.clear();
    {
        // Canonical path is a directory; rename must fail and destructor cleans staging.
        auto block=dir/"blocked.snapref";assert(fs::create_directory(block));
        {SnapRefFile direct;assert(direct.create_direct(block.string(),"fixture","ref",1,64,16,out));
         assert(!direct.commit_direct(block.string()));}
        out.clear();no_staging(dir);assert(fs::is_directory(block));
    }
    {
        // The actual file is on tmpfs although the parent lexical directory is on disk.
        char temp[]="/tmp/snapref-test-XXXXXX"; assert(mkdtemp(temp));
        auto link=dir/"cache-link";fs::create_directory_symlink(temp, link);
        {SnapRefFile direct;assert(!direct.create_direct((link/"bad.snapref").string(),"fixture","ref",1,64,16,out));assert(out.empty());}
        no_staging(temp);fs::remove(link);assert(fs::remove(temp));
    }
    no_staging(dir);
    std::cout<<"patched SnapRefFile: 9 invalid inputs, canonical byte identity, warm read, repeat-create guard, failed rename, symlink-to-tmpfs rejection PASS\n";
}
