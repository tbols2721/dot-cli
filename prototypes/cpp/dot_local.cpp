#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif
#include <jansson.h>
#include <openssl/evp.h>
#include <openssl/crypto.h>
#include <array>
#include <cerrno>
#include <chrono>
#include <charconv>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <cstdint>
#include <exception>
#include <fcntl.h>
#include <memory>
#include <stdexcept>
#include <string>
#include <string_view>
#include <sys/file.h>
#include <sys/random.h>
#include <sys/stat.h>
#include <thread>
#include <unistd.h>
#include <utility>

namespace {
constexpr std::size_t limit=65536, file_limit=6*limit+4096;
constexpr char transport[]="local-manual";
constexpr int directory_flags=O_RDONLY|O_DIRECTORY|O_CLOEXEC|O_NOFOLLOW;
using Clock=std::chrono::steady_clock;
using namespace std::chrono_literals;
struct Error:std::runtime_error {using std::runtime_error::runtime_error;};
[[noreturn]] void fail(const char *message){throw Error(message);}
[[noreturn]] void osfail(){fail("Local inbox error; check path, ownership and envelope integrity.");}
class Fd {
    int fd_=-1;
public:
    explicit Fd(int f=-1) noexcept:fd_(f){}
    ~Fd(){if(fd_>=0)(void)::close(fd_);}
    Fd(const Fd&)=delete;Fd& operator=(const Fd&)=delete;
    Fd(Fd&& old) noexcept:fd_(std::exchange(old.fd_,-1)){}
    Fd& operator=(Fd&& old) noexcept {
        if(this!=&old){if(fd_>=0)(void)::close(fd_);fd_=std::exchange(old.fd_,-1);}return *this;
    }
    [[nodiscard]] int get()const noexcept{return fd_;}
    [[nodiscard]] bool valid()const noexcept{return fd_>=0;}
    void close_checked(){int old=std::exchange(fd_,-1);if(old>=0&&::close(old)<0)osfail();}
};
struct JsonDelete{void operator()(json_t *p)const noexcept{json_decref(p);}};
using Json=std::unique_ptr<json_t,JsonDelete>;
struct CryptoDelete{void operator()(EVP_MD_CTX *p)const noexcept{EVP_MD_CTX_free(p);}};
using Crypto=std::unique_ptr<EVP_MD_CTX,CryptoDelete>;
struct FreeDelete{void operator()(char *p)const noexcept{std::free(p);}};
using Cstr=std::unique_ptr<char,FreeDelete>;
Json own(json_t *v){if(!v)osfail();return Json(v);}
Json js(std::string_view v){return own(json_stringn(v.data(),v.size()));}
Json ji(json_int_t n){return own(json_integer(n));}
json_t *field(const Json &o,const char *k){return json_object_get(o.get(),k);}
void set(Json &o,const char *k,Json v){if(json_object_set_new(o.get(),k,v.release())<0)osfail();}
void copy(Json &o,const char *k,json_t *v){if(!v||json_object_set(o.get(),k,v)<0)osfail();}
bool text_equal(json_t *v,std::string_view s){
    return json_is_string(v)&&std::string_view(json_string_value(v),json_string_length(v))==s;
}
std::string_view text_of(json_t *v){
    if(!json_is_string(v))fail("Invalid local envelope.");
    return {json_string_value(v),json_string_length(v)};
}
int unhex(char c){
    return c>='0'&&c<='9'?c-'0':c>='a'&&c<='f'?c-'a'+10:-1;
}
bool ishex(std::string_view v,std::size_t n){
    if(v.size()!=n)return false;
    for(char c:v)if(unhex(c)<0)return false;
    return true;
}
bool jhex(json_t *v,std::size_t n){return json_is_string(v)&&ishex(text_of(v),n);}
bool uuid_ok(std::string_view s){
    if(s.size()!=36||s[14]!='4'||std::string_view("89ab").find(s[19])==std::string_view::npos)return false;
    for(std::size_t i=0;i<s.size();++i){
        bool dash=i==8||i==13||i==18||i==23;
        if(dash?s[i]!='-':unhex(s[i])<0)return false;
    }
    return true;
}
template<std::size_t N> std::array<unsigned char,N> random_bytes(){
    std::array<unsigned char,N> b{};
    std::size_t pos=0;
    while(pos<N){
        auto n=getrandom(b.data()+pos,N-pos,0);
        if(n<0&&errno==EINTR)continue;
        if(n<=0)osfail();
        pos+=static_cast<std::size_t>(n);
    }
    return b;
}
std::string hex(const unsigned char *p,std::size_t n){
    constexpr std::string_view digits="0123456789abcdef";
    std::string out;out.reserve(2*n);
    for(std::size_t i=0;i<n;++i){out+=digits[p[i]>>4];out+=digits[p[i]&15U];}
    return out;
}
std::string uuid(){
    auto b=random_bytes<16>();
    b[6]=static_cast<unsigned char>((b[6]&15U)|64U);b[8]=static_cast<unsigned char>((b[8]&63U)|128U);
    auto h=hex(b.data(),b.size());
    return h.substr(0,8)+"-"+h.substr(8,4)+"-"+h.substr(12,4)+"-"+h.substr(16,4)+"-"+h.substr(20);
}
bool body_valid(json_t *v){
    return json_is_string(v)&&json_string_length(v)>0&&json_string_length(v)<=limit;
}
std::string hash_body(json_t *body,std::string_view salt={}){
    if(!body_valid(body))fail("Invalid local body.");
    Crypto ctx(EVP_MD_CTX_new());
    if(!ctx||EVP_DigestInit_ex(ctx.get(),EVP_sha256(),nullptr)!=1)osfail();
    if(!salt.empty()){
        if(!ishex(salt,32))fail("Invalid local draft.");
        std::array<unsigned char,16> prefix{};
        for(std::size_t i=0;i<prefix.size();++i)prefix[i]=static_cast<unsigned char>((unhex(salt[2*i])<<4)|unhex(salt[2*i+1]));
        if(EVP_DigestUpdate(ctx.get(),prefix.data(),prefix.size())!=1)osfail();
    }
    auto b=text_of(body);std::array<unsigned char,EVP_MAX_MD_SIZE> digest{};unsigned int len=0;
    if(EVP_DigestUpdate(ctx.get(),b.data(),b.size())!=1||EVP_DigestFinal_ex(ctx.get(),digest.data(),&len)!=1||len!=32)osfail();
    return hex(digest.data(),len);
}
bool digest_equal(std::string_view a,std::string_view b){
    return a.size()==64&&b.size()==64&&CRYPTO_memcmp(a.data(),b.data(),64)==0;
}
struct stat metadata(const Fd &fd){
    struct stat s{};if(fstat(fd.get(),&s)<0)osfail();return s;
}
bool trusted(const struct stat &s){
    return S_ISDIR(s.st_mode)&&(s.st_uid==getuid()||s.st_uid==0)&&(!(s.st_mode&0022)||(s.st_uid==0&&(s.st_mode&S_ISVTX)));
}
void no_git(const Fd &fd){
    struct stat s{};
    if(fstatat(fd.get(),".git",&s,AT_SYMLINK_NOFOLLOW)==0)fail("Inbox must be outside Git checkouts.");
    if(errno!=ENOENT)osfail();
}
Fd open_inbox(std::string_view path,bool create){
    if(path.empty()||path.front()!='/'||path.size()==1||path.size()>4096)fail("Inbox must be an explicit absolute non-root directory.");
    Fd fd(open("/",directory_flags));if(!fd.valid())osfail();
    path.remove_prefix(1);
    for(;;){
        auto slash=path.find('/');
        std::string part(path.substr(0,slash));
        if(part.empty()||part=="."||part=="..")fail("Inbox path must not contain empty, dot or parent components.");
        if(!trusted(metadata(fd)))fail("Inbox ancestors must be trusted directories.");
        no_git(fd);
        if(slash==std::string_view::npos&&create){
            if(mkdirat(fd.get(),part.c_str(),0700)==0){if(fsync(fd.get())<0)osfail();}
            else if(errno!=EEXIST)osfail();
        }
        Fd next(openat(fd.get(),part.c_str(),directory_flags));if(!next.valid())osfail();fd=std::move(next);
        if(slash==std::string_view::npos)break;
        path.remove_prefix(slash+1);
    }
    auto s=metadata(fd);
    if(s.st_uid!=getuid()||(s.st_mode&07777)!=0700)fail("Inbox must be owned by this user with mode 0700.");
    no_git(fd);
    auto deadline=Clock::now()+2s;
    while(flock(fd.get(),LOCK_EX|LOCK_NB)<0){
        if(errno!=EWOULDBLOCK&&errno!=EAGAIN&&errno!=EINTR)osfail();
        if(Clock::now()>=deadline)fail("Inbox busy. Retry explicitly.");
        std::this_thread::sleep_for(25ms);
    }
    return fd;
}
bool same_stat(const struct stat &a,const struct stat &b){
    return a.st_dev==b.st_dev&&a.st_ino==b.st_ino&&a.st_mode==b.st_mode&&a.st_uid==b.st_uid&&
        a.st_nlink==b.st_nlink&&a.st_size==b.st_size&&a.st_mtim.tv_sec==b.st_mtim.tv_sec&&
        a.st_mtim.tv_nsec==b.st_mtim.tv_nsec&&a.st_ctim.tv_sec==b.st_ctim.tv_sec&&a.st_ctim.tv_nsec==b.st_ctim.tv_nsec;
}
std::string filename(std::string_view id,std::string_view kind){
    if(!uuid_ok(id))fail("Invalid request ID.");
    return std::string(id)+"."+std::string(kind)+".json";
}
/* Jansson handles strict JSON parsing, UTF-8 and escaping. Only normalize its
 * actual Unicode escape digits and DEL for exact Python wire canonicality. */
std::string canonical(const Json &value){
    Cstr raw(json_dumps(value.get(),JSON_COMPACT|JSON_SORT_KEYS|JSON_ENSURE_ASCII));
    if(!raw)osfail();
    std::string_view src(raw.get());
    if(src.size()>file_limit)fail("Local envelope exceeds storage bound.");
    std::string out;out.reserve(src.size()+1);
    for(std::size_t i=0;i<src.size();++i){
        if(out.size()+7>file_limit+1)fail("Local envelope exceeds storage bound.");
        if(src[i]=='\x7f'){out+="\\u007f";continue;}
        out+=src[i];
        if(src[i]=='\\'&&i+1<src.size()){
            out+=src[++i];
            if(src[i]=='u'&&i+4<src.size()){
                for(unsigned k=0;k<4;++k){char c=src[++i];out+=c>='A'&&c<='F'?static_cast<char>(c-'A'+'a'):c;}
            }
        }
    }
    out+='\n';return out;
}
Json get_record(const Fd &fd,std::string_view id,std::string_view kind,bool optional=false){
    auto name=filename(id,kind);
    Fd path(openat(fd.get(),name.c_str(),O_PATH|O_NOFOLLOW|O_CLOEXEC));
    if(!path.valid()){if(errno==ENOENT&&optional)return {};fail("Expected local envelope is missing or unsafe.");}
    auto before=metadata(path);
    if(!S_ISREG(before.st_mode)||before.st_uid!=getuid()||(before.st_mode&07777)!=0600||
        before.st_nlink!=1||before.st_size<=0||static_cast<std::uintmax_t>(before.st_size)>file_limit)
        fail("Unsafe or oversized local envelope.");
    Fd data(open(("/proc/self/fd/"+std::to_string(path.get())).c_str(),O_RDONLY|O_NONBLOCK|O_CLOEXEC));
    if(!data.valid())osfail();
    if(!same_stat(before,metadata(data)))fail("Local envelope changed during read.");
    std::string buf(file_limit+1,'\0');std::size_t n=0;
    while(n<buf.size()){
        auto k=read(data.get(),buf.data()+n,buf.size()-n);
        if(k<0&&errno==EINTR)continue;
        if(k<0)osfail();
        if(k==0)break;
        n+=static_cast<std::size_t>(k);
    }
    auto after=metadata(data);struct stat current{};
    if(fstatat(fd.get(),name.c_str(),&current,AT_SYMLINK_NOFOLLOW)<0)osfail();
    if(!same_stat(before,after)||!same_stat(after,current)||n!=static_cast<std::size_t>(before.st_size)||n>file_limit)
        fail("Local envelope changed during read.");
    buf.resize(n);
    json_error_t error{};
    Json value(json_loadb(buf.data(),buf.size(),JSON_REJECT_DUPLICATES|JSON_ALLOW_NUL,&error));
    if(!json_is_object(value.get()))fail("Invalid local envelope.");
    if(canonical(value)!=buf)fail("Noncanonical local envelope.");
    return value;
}
// A pending link is removed on normal or exceptional exits only if this
// instance created it; never remove final names or guess crash recovery.
class Pending {
    const Fd &dir_;
    std::string name_;
    bool pending_=false;
public:
    explicit Pending(const Fd &dir):dir_(dir){
        auto r=random_bytes<16>();name_=".pending-"+hex(r.data(),r.size());
    }
    Pending(const Pending&)=delete;Pending& operator=(const Pending&)=delete;
    Fd create(){
        Fd result(openat(dir_.get(),name_.c_str(),O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW|O_CLOEXEC,0600));
        if(!result.valid())osfail();
        pending_=true;
        return result;
    }
    void link_to(const std::string &target){
        if(linkat(dir_.get(),name_.c_str(),dir_.get(),target.c_str(),0)<0||fsync(dir_.get())<0)osfail();
    }
    void remove_checked(){
        if(unlinkat(dir_.get(),name_.c_str(),0)<0)osfail();
        pending_=false;if(fsync(dir_.get())<0)osfail();
    }
    ~Pending(){if(pending_){(void)unlinkat(dir_.get(),name_.c_str(),0);(void)fsync(dir_.get());}}
};
void publish(const Fd &fd,std::string_view id,std::string_view kind,const Json &v){
    auto target=filename(id,kind);auto buf=canonical(v);
    Pending pending(fd);Fd w=pending.create();
    std::size_t pos=0;
    while(pos<buf.size()){
        auto n=write(w.get(),buf.data()+pos,buf.size()-pos);
        if(n<0&&errno==EINTR)continue;
        if(n<=0)osfail();
        pos+=static_cast<std::size_t>(n);
    }
    if(fsync(w.get())<0)osfail();
    w.close_checked();pending.link_to(target);pending.remove_checked();
}
bool shape(const Json &o,std::string_view id,std::string_view kind,std::size_t extra){
    return json_is_object(o.get())&&json_object_size(o.get())==3+extra&&json_is_integer(field(o,"schema"))&&
        json_integer_value(field(o,"schema"))==1&&text_equal(field(o,"id"),id)&&text_equal(field(o,"kind"),kind);
}
struct State {
    Json draft,denied,request,reply;
    std::string digest,salt;
    json_int_t bytes{};
    [[nodiscard]] std::string_view name()const{return denied?"denied":reply?"reply_available":request?"awaiting_manual_reply":"draft";}
};
State load(const Fd &fd,std::string_view id){
    State s;s.draft=get_record(fd,id,"draft");
    if(!shape(s.draft,id,"draft",3)||!jhex(field(s.draft,"salt"),32)||!jhex(field(s.draft,"digest"),64)||
        !json_is_integer(field(s.draft,"bytes")))fail("Invalid local draft.");
    s.bytes=json_integer_value(field(s.draft,"bytes"));
    if(s.bytes<=0||s.bytes>static_cast<json_int_t>(limit))fail("Invalid local draft.");
    s.digest=text_of(field(s.draft,"digest"));s.salt=text_of(field(s.draft,"salt"));
    s.denied=get_record(fd,id,"denied",true);s.request=get_record(fd,id,"request",true);s.reply=get_record(fd,id,"reply",true);
    if(s.denied&&(!shape(s.denied,id,"denied",1)||!text_equal(field(s.denied,"request_digest"),s.digest)||s.request||s.reply))
        fail("Conflicting local envelope state.");
    if(s.request){
        auto b=field(s.request,"body");
        if(!shape(s.request,id,"request",2)||!text_equal(field(s.request,"request_digest"),s.digest)||
            !body_valid(b)||json_string_length(b)!=static_cast<std::size_t>(s.bytes)||!digest_equal(hash_body(b,s.salt),s.digest))
            fail("Request differs from reviewed local draft.");
    }
    if(s.reply){
        auto b=field(s.reply,"body"),d=field(s.reply,"body_digest");
        if(!s.request||!shape(s.reply,id,"reply",3)||!text_equal(field(s.reply,"request_digest"),s.digest)||
            !jhex(d,64)||!digest_equal(hash_body(b),text_of(d)))fail("Response correlation or integrity check failed.");
    }
    return s;
}
Json base(std::string_view state){
    Json result=own(json_pack("{s:i,s:s,s:b,s:b,s:b}","schema",1,"transport",transport,
        "remote_delivery",0,"automatic_wake",0,"authenticated_reply",0));
    set(result,"state",js(state));return result;
}
Json envelope(std::string_view id,std::string_view kind){
    auto o=own(json_object());set(o,"schema",ji(1));set(o,"id",js(id));set(o,"kind",js(kind));return o;
}
Json input(){
    std::array<char,limit+1> bytes{};std::size_t n=0;
    while(n<bytes.size()){
        auto k=read(STDIN_FILENO,bytes.data()+n,bytes.size()-n);
        if(k<0&&errno==EINTR)continue;
        if(k<0)osfail();
        if(k==0)break;
        n+=static_cast<std::size_t>(k);
    }
    if(n==0||n>limit)fail("Provide 1–65536 UTF-8 bytes on stdin.");
    Json result(json_stringn(bytes.data(),n));if(!result)fail("Input must be valid UTF-8.");return result;
}
struct Args {
    std::string_view inbox,action,id,digest;
    int seconds=30;bool confirm=false;
};
Args parse(int argc,char **argv,int i){
    if(i+3>=argc||std::string_view(argv[i])!="local"||std::string_view(argv[i+1])!="--inbox")fail("Use local --inbox ABS ACTION.");
    Args a;a.inbox=argv[i+2];a.action=argv[i+3];i+=4;
    if(a.action=="draft"||a.action=="init"){
        if(i!=argc)fail("Unexpected arguments.");
        return a;
    }
    if(a.action!="submit"&&a.action!="deny"&&a.action!="read"&&a.action!="reply"&&a.action!="show"&&a.action!="follow")
        fail("Unsupported local action.");
    if(i>=argc)fail("Invalid request ID.");
    a.id=argv[i++];
    bool seen_seconds=false,seen_digest=false;
    while(i<argc){
        std::string_view key=argv[i++];
        if(key=="--confirm"&&(a.action=="submit"||a.action=="reply")&&!a.confirm)a.confirm=true;
        else if(key=="--request-digest"&&a.action=="reply"&&!seen_digest&&i<argc){a.digest=argv[i++];seen_digest=true;}
        else if(key=="--seconds"&&a.action=="follow"&&!seen_seconds&&i<argc){
            std::string_view n=argv[i++];
            if(!n.empty()&&n.front()=='+'){
                n.remove_prefix(1);
                if(n.empty()||n.front()=='-'||n.front()=='+')fail("Follow timeout must be 0–60 seconds.");
            }
            auto result=std::from_chars(n.data(),n.data()+n.size(),a.seconds);
            if(result.ec!=std::errc{}||result.ptr!=n.data()+n.size()||a.seconds<0||a.seconds>60)fail("Follow timeout must be 0–60 seconds.");
            seen_seconds=true;
        }else fail("Unexpected arguments.");
    }
    if((a.action=="submit"||a.action=="reply")&&!a.confirm)fail("Explicit --confirm required. Nothing written.");
    if(a.action=="reply"&&a.digest.empty())fail("No matching reviewed request and digest. Nothing written.");
    return a;
}
Json run_once(const Args &a,const Json &body){
    Fd fd=open_inbox(a.inbox,a.action=="init");
    if(a.action=="init")return base("initialized");
    if(a.action=="draft"){
        auto id=uuid();auto salt_bytes=random_bytes<16>();auto salt=hex(salt_bytes.data(),salt_bytes.size());
        auto d=hash_body(body.get(),salt);
        auto record=envelope(id,"draft");auto res=base("draft");
        set(record,"salt",js(salt));set(record,"digest",js(d));set(record,"bytes",ji(static_cast<json_int_t>(json_string_length(body.get()))));
        set(res,"id",js(id));set(res,"bytes",ji(static_cast<json_int_t>(json_string_length(body.get()))));copy(res,"preview",body.get());
        publish(fd,id,"draft",record);return res;
    }
    auto s=load(fd,a.id);auto res=base(s.name());
    set(res,"id",js(a.id));set(res,"request_digest",js(s.digest));
    if(a.action=="submit"){
        if(s.denied)fail("Draft denied. Create a new draft.");
        if(!digest_equal(hash_body(body.get(),s.salt),s.digest)||json_string_length(body.get())!=static_cast<std::size_t>(s.bytes))
            fail("Payload differs from reviewed draft. Nothing written.");
        if(!s.request){
            auto record=envelope(a.id,"request");copy(record,"body",body.get());set(record,"request_digest",js(s.digest));
            publish(fd,a.id,"request",record);
        }
        set(res,"state",js(s.reply?"reply_available":"awaiting_manual_reply"));
    }else if(a.action=="deny"){
        if(s.request)fail("Request already submitted locally; retraction unsupported.");
        if(!s.denied){auto record=envelope(a.id,"denied");set(record,"request_digest",js(s.digest));publish(fd,a.id,"denied",record);}
        set(res,"state",js("denied"));
    }else if(a.action=="read"){
        if(!s.request)fail("No reviewed submitted request to read.");
        copy(res,"request",field(s.request,"body"));
    }else if(a.action=="reply"){
        if(!s.request||!ishex(a.digest,64)||!digest_equal(a.digest,s.digest))fail("No matching reviewed request and digest. Nothing written.");
        auto d=hash_body(body.get());auto record=envelope(a.id,"reply");copy(record,"body",body.get());
        set(record,"request_digest",js(s.digest));set(record,"body_digest",js(d));
        if(s.reply&&!json_equal(record.get(),s.reply.get()))fail("A different local reply already exists. Nothing overwritten.");
        if(!s.reply)publish(fd,a.id,"reply",record);
        set(res,"state",js("reply_available"));set(res,"body_digest",js(d));
    }else if(a.action=="show"||a.action=="follow"){
        if(s.reply){copy(res,"reply",field(s.reply,"body"));copy(res,"body_digest",field(s.reply,"body_digest"));}
    }else fail("Unsupported local action.");
    return res;
}
Json caps(){
    return own(json_pack("{s:i,s:b,s:b,s:b,s:b,s:b,s:b,s:b,s:b}","schema",1,"mock",0,"local_manual",1,
        "local_manual_requires_connected_computer_and_explicit_chat",1,"direct_dot_api",0,"automatic_wake",0,
        "email_transport",0,"codex_transport",0,"account_history_import",0));
}
void output(FILE *stream,const Json &value){
    auto s=canonical(value);if(std::fwrite(s.data(),1,s.size(),stream)!=s.size()||std::fflush(stream)!=0)osfail();
}
}
int main(int argc,char **argv){
    (void)umask(0077);int i=1;bool machine=i<argc&&std::string_view(argv[i])=="--json";if(machine)++i;
    const char *message="Local inbox error; check path, ownership and envelope integrity.";
    try{
        if(i+1==argc&&std::string_view(argv[i])=="capabilities"){output(stdout,caps());return 0;}
        auto a=parse(argc,argv,i);Json body;
        if(a.action=="submit"||a.action=="draft"||a.action=="reply")body=input();
        Json res;
        if(a.action=="follow"){
            auto deadline=Clock::now()+std::chrono::seconds(a.seconds);
            do {
                res=run_once(a,body);
                if(!text_equal(field(res,"state"),"awaiting_manual_reply")||Clock::now()>=deadline)break;
                std::this_thread::sleep_for(100ms);
            }while(true);
        }else res=run_once(a,body);
        if(!machine)std::puts("LOCAL MANUAL HANDOFF ONLY — no remote delivery, automatic wake or authenticated reply");
        output(stdout,res);
        return a.action=="follow"&&text_equal(field(res,"state"),"awaiting_manual_reply")?2:0;
    }catch(const Error &err){
        try{output(stderr,own(json_pack("{s:s,s:s}","error",err.what(),"transport",transport)));return 1;}catch(...){}
    }catch(...){}
    std::fprintf(stderr,"{\"error\":\"%s\",\"transport\":\"local-manual\"}\n",message);return 1;
}
