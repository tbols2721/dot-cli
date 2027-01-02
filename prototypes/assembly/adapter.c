/* Linux primitive adapter derived from reviewed C helpers at 6a383876.
 * State transition, rejection and follow/receipt plan belong to assembly. */
#define _GNU_SOURCE
#include "decision.h"
#include <jansson.h>
#include <openssl/evp.h>
#include <openssl/crypto.h>
#include <errno.h>
#include <fcntl.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <sys/random.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

enum { LIMIT=65536, FILE_LIMIT=6*LIMIT+4096 };
#define TRANSPORT "local-manual"
#define DIR_FLAGS (O_RDONLY|O_CLOEXEC|O_DIRECTORY|O_NOFOLLOW)
static const char *error_msg;
static bool fail(const char *message) { error_msg=message; return false; }
static bool osfail(void) { return fail("Local inbox error; check path, ownership and envelope integrity."); }
static double now(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC,&t)<0) return -1;
    return (double)t.tv_sec+(double)t.tv_nsec/1e9;
}
static void pause_ms(long ms) {
    struct timespec t={.tv_sec=ms/1000,.tv_nsec=(ms%1000)*1000000L};
    while(nanosleep(&t,&t)<0 && errno==EINTR) {}
}
static bool random_bytes(unsigned char *buf,size_t n) {
    while(n) {
        ssize_t k=getrandom(buf,n,0);
        if(k<0 && errno==EINTR) continue;
        if(k<=0) return osfail();
        buf+=(size_t)k;n-=(size_t)k;
    }
    return true;
}
static void hex_out(const unsigned char *bytes,size_t n,char *out) {
    static const char h[]="0123456789abcdef";
    for(size_t i=0;i<n;i++){out[2*i]=h[bytes[i]>>4];out[2*i+1]=h[bytes[i]&15U];}
    out[2*n]='\0';
}
static int unhex(unsigned char c) {
    return c>='0'&&c<='9'?c-'0':c>='a'&&c<='f'?c-'a'+10:-1;
}
static bool good_hex(const char *s,size_t n) {
    if(!s||strlen(s)!=n)return false;
    for(size_t i=0;i<n;i++)if(unhex((unsigned char)s[i])<0)return false;
    return true;
}
static bool uuid_ok(const char *s) {
    if(!s||strlen(s)!=36||s[14]!='4'||!strchr("89ab",s[19]))return false;
    for(size_t i=0;i<36;i++){
        if(i==8||i==13||i==18||i==23){if(s[i]!='-')return false;}
        else if(unhex((unsigned char)s[i])<0)return false;
    }
    return true;
}
static bool make_uuid(char out[37]) {
    unsigned char bytes[16];char h[33];
    if(!random_bytes(bytes,sizeof bytes))return false;
    bytes[6]=(unsigned char)((bytes[6]&15U)|64U);bytes[8]=(unsigned char)((bytes[8]&63U)|128U);
    hex_out(bytes,16,h);
    return snprintf(out,37,"%.8s-%.4s-%.4s-%.4s-%.12s",h,h+8,h+12,h+16,h+20)==36;
}
static bool same_text(json_t *v,const char *s) {
    return json_is_string(v)&&json_string_length(v)==strlen(s)&&!memcmp(json_string_value(v),s,strlen(s));
}
static bool jhex(json_t *v,size_t n) {
    return json_is_string(v)&&json_string_length(v)==n&&good_hex(json_string_value(v),n);
}
static bool body_valid(json_t *v) {
    return json_is_string(v)&&json_string_length(v)>0&&json_string_length(v)<=LIMIT;
}
static bool hash_body(json_t *v,const char *salt,char out[65]) {
    if(!body_valid(v))return fail("Invalid local body.");
    unsigned char digest[EVP_MAX_MD_SIZE],prefix[16];unsigned int len=0;
    EVP_MD_CTX *ctx=EVP_MD_CTX_new();bool ok=false;
    if(!ctx)return osfail();
    if(EVP_DigestInit_ex(ctx,EVP_sha256(),NULL)!=1)goto done;
    if(salt){
        if(!good_hex(salt,32))goto done;
        for(size_t i=0;i<16;i++)prefix[i]=(unsigned char)((unhex((unsigned char)salt[2*i])<<4)|unhex((unsigned char)salt[2*i+1]));
        if(EVP_DigestUpdate(ctx,prefix,sizeof prefix)!=1)goto done;
    }
    if(EVP_DigestUpdate(ctx,json_string_value(v),json_string_length(v))!=1||
       EVP_DigestFinal_ex(ctx,digest,&len)!=1||len!=32U)goto done;
    hex_out(digest,32,out);ok=true;
done: EVP_MD_CTX_free(ctx);return ok?true:osfail();
}
static bool trusted(const struct stat *st) {
    return S_ISDIR(st->st_mode)&&(st->st_uid==getuid()||st->st_uid==0)&&
        (!(st->st_mode&0022)||(st->st_uid==0&&(st->st_mode&S_ISVTX)));
}
static bool no_git(int fd) {
    struct stat st;
    if(fstatat(fd,".git",&st,AT_SYMLINK_NOFOLLOW)==0)return fail("Inbox must be outside Git checkouts.");
    return errno==ENOENT?true:osfail();
}
static int inbox_open(const char *path,bool create) {
    if(!path||path[0]!='/'||path[1]=='\0'||strlen(path)>4096){fail("Inbox must be an explicit absolute non-root directory.");return -1;}
    char *copy=strdup(path+1);
    if(!copy){osfail();return -1;}
    int fd=open("/",DIR_FLAGS);if(fd<0){free(copy);osfail();return -1;}
    char *part=copy;
    for(;;){
        char *slash=strchr(part,'/');
        if(slash)*slash='\0';
        if(!*part||!strcmp(part,".")||!strcmp(part,"..")){fail("Inbox path must not contain empty, dot or parent components.");goto bad;}
        struct stat st;
        if(fstat(fd,&st)<0){osfail();goto bad;}
        if(!trusted(&st)){fail("Inbox ancestors must be trusted directories.");goto bad;}
        if(!no_git(fd))goto bad;
        if(!slash&&create){
            if(mkdirat(fd,part,0700)==0){if(fsync(fd)<0){osfail();goto bad;}}
            else if(errno!=EEXIST){osfail();goto bad;}
        }
        int next=openat(fd,part,DIR_FLAGS);
        if(next<0){osfail();goto bad;}
        close(fd);fd=next;
        if(!slash)break;
        part=slash+1;
    }
    struct stat st;
    if(fstat(fd,&st)<0){osfail();goto bad;}
    if(st.st_uid!=getuid()||(st.st_mode&07777)!=0700){fail("Inbox must be owned by this user with mode 0700.");goto bad;}
    if(!no_git(fd))goto bad;
    double start=now();if(start<0){osfail();goto bad;}
    while(flock(fd,LOCK_EX|LOCK_NB)<0){
        if(errno!=EWOULDBLOCK&&errno!=EAGAIN&&errno!=EINTR){osfail();goto bad;}
        double t=now();if(t<0){osfail();goto bad;}
        if(t-start>=2){fail("Inbox busy. Retry explicitly.");goto bad;}
        pause_ms(25);
    }
    free(copy);return fd;
bad: close(fd);free(copy);return -1;
}
static bool same_stat(const struct stat *a,const struct stat *b) {
    return a->st_dev==b->st_dev&&a->st_ino==b->st_ino&&a->st_mode==b->st_mode&&a->st_uid==b->st_uid&&
           a->st_nlink==b->st_nlink&&a->st_size==b->st_size&&a->st_mtim.tv_sec==b->st_mtim.tv_sec&&
           a->st_mtim.tv_nsec==b->st_mtim.tv_nsec&&a->st_ctim.tv_sec==b->st_ctim.tv_sec&&a->st_ctim.tv_nsec==b->st_ctim.tv_nsec;
}
static bool filename(char name[64],const char *rid,const char *kind) {
    if(!uuid_ok(rid))return fail("Invalid request ID.");
    int n=snprintf(name,64,"%s.%s.json",rid,kind);
    return n>0&&n<64?true:osfail();
}
/* Jansson handles all validation/parsing/escaping. Normalize only its genuine
 * JSON escapes to Python's lowercase hex, and the DEL character if unescaped.
 * Never re-interpret a literal escaped backslash followed by "u". */
static char *canonical(json_t *obj,size_t *len) {
    char *raw=json_dumps(obj,JSON_COMPACT|JSON_SORT_KEYS|JSON_ENSURE_ASCII);
    if(!raw){osfail();return NULL;}
    size_t n=strlen(raw);
    if(n>FILE_LIMIT){free(raw);fail("Local envelope exceeds storage bound.");return NULL;}
    char *out=malloc(FILE_LIMIT+2U);
    if(!out){free(raw);osfail();return NULL;}
    size_t j=0;
    for(size_t i=0;i<n;i++){
        if(j+7U>FILE_LIMIT+1U){free(raw);free(out);fail("Local envelope exceeds storage bound.");return NULL;}
        unsigned char ch=(unsigned char)raw[i];
        if(ch==127U){memcpy(out+j,"\\u007f",6);j+=6;continue;}
        out[j++]=(char)ch;
        if(ch=='\\'&&i+1<n){
            out[j++]=raw[++i];
            if(raw[i]=='u'&&i+4<n){
                for(size_t k=0;k<4;k++){
                    char c=raw[++i];out[j++]=(c>='A'&&c<='F')?(char)(c-'A'+'a'):c;
                }
            }
        }
    }
    free(raw);out[j++]='\n';out[j]='\0';*len=j;return out;
}
static bool get_record(int fd,const char *rid,const char *kind,bool optional,json_t **out) {
    *out=NULL;char name[64],proc[64];
    if(!filename(name,rid,kind))return false;
    int path_fd=openat(fd,name,O_PATH|O_NOFOLLOW|O_CLOEXEC),data_fd=-1;
    if(path_fd<0){if(errno==ENOENT&&optional)return true;return fail("Expected local envelope is missing or unsafe.");}
    bool ok=false;char *data=NULL,*encoded=NULL;json_t *value=NULL;struct stat before,after,current;
    if(fstat(path_fd,&before)<0){osfail();goto done;}
    if(!S_ISREG(before.st_mode)||before.st_uid!=getuid()||(before.st_mode&07777)!=0600||before.st_nlink!=1||
        before.st_size<=0||before.st_size>FILE_LIMIT){fail("Unsafe or oversized local envelope.");goto done;}
    int pn=snprintf(proc,sizeof proc,"/proc/self/fd/%d",path_fd);
    if(pn<0||(size_t)pn>=sizeof proc){osfail();goto done;}
    data_fd=open(proc,O_RDONLY|O_NONBLOCK|O_CLOEXEC);
    if(data_fd<0||fstat(data_fd,&after)<0){osfail();goto done;}
    if(!same_stat(&before,&after)){fail("Local envelope changed during read.");goto done;}
    data=malloc(FILE_LIMIT+1U);if(!data){osfail();goto done;}
    size_t n=0;
    while(n<=FILE_LIMIT){
        ssize_t k=read(data_fd,data+n,FILE_LIMIT+1U-n);
        if(k<0&&errno==EINTR)continue;
        if(k<0){osfail();goto done;}
        if(k==0)break;
        n+=(size_t)k;
    }
    if(fstat(data_fd,&after)<0||fstatat(fd,name,&current,AT_SYMLINK_NOFOLLOW)<0){osfail();goto done;}
    if(!same_stat(&before,&after)||!same_stat(&after,&current)||n!=(size_t)before.st_size||n>FILE_LIMIT){
        fail("Local envelope changed during read.");goto done;
    }
    json_error_t parse_error;
    value=json_loadb(data,n,JSON_REJECT_DUPLICATES|JSON_ALLOW_NUL,&parse_error);
    if(!json_is_object(value)){fail("Invalid local envelope.");goto done;}
    size_t en=0;encoded=canonical(value,&en);
    if(!encoded||en!=n||memcmp(encoded,data,n)){fail("Noncanonical local envelope.");goto done;}
    *out=value;value=NULL;ok=true;
done:
    json_decref(value);free(encoded);free(data);if(data_fd>=0)close(data_fd);close(path_fd);return ok;
}
static bool publish(int fd,const char *rid,const char *kind,json_t *value){
    char target[64],temp[48],random_hex[33];unsigned char rand[16];
    if(!filename(target,rid,kind)||!random_bytes(rand,sizeof rand))return false;
    hex_out(rand,16,random_hex);
    if(snprintf(temp,sizeof temp,".pending-%s",random_hex)<0)return osfail();
    size_t n=0;char *data=canonical(value,&n);if(!data)return false;
    int w=openat(fd,temp,O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW|O_CLOEXEC,0600);
    if(w<0){free(data);return osfail();}
    bool ok=true;size_t pos=0;
    while(pos<n){
        ssize_t k=write(w,data+pos,n-pos);
        if(k<0&&errno==EINTR)continue;
        if(k<=0){ok=osfail();break;}pos+=(size_t)k;
    }
    if(ok&&fsync(w)<0)ok=osfail();
    if(close(w)<0)ok=osfail();
    if(ok&&linkat(fd,temp,fd,target,0)<0)ok=osfail();
    if(ok&&fsync(fd)<0)ok=osfail();
    if(unlinkat(fd,temp,0)<0)ok=osfail();
    if(fsync(fd)<0)ok=osfail();
    free(data);return ok;
}
static bool shape(json_t *o,const char *rid,const char *kind,size_t extra) {
    return json_is_object(o)&&json_object_size(o)==3+extra&&
        json_is_integer(json_object_get(o,"schema"))&&json_integer_value(json_object_get(o,"schema"))==1&&
        same_text(json_object_get(o,"id"),rid)&&same_text(json_object_get(o,"kind"),kind);
}

struct facts {
    json_t *draft,*denied,*request,*reply;
    const char *digest,*salt;
    uint32_t state,proof;
};
static void facts_free(struct facts *s){
    json_decref(s->draft);json_decref(s->denied);
    json_decref(s->request);json_decref(s->reply);
    memset(s,0,sizeof *s);
}
/* Validate individual file facts; not state transitions. Presence and matching
 * validated bits are separate. The assembly rejects contradictory/missing
 * states and invalid proofs, never allowing a writer after a failed read. */
static bool load_facts(int fd,const char *rid,struct facts *s){
    if(!get_record(fd,rid,"draft",true,&s->draft))return false;
    if(!s->draft)return true;
    s->state|=DOT_STATE_DRAFT;
    if(!shape(s->draft,rid,"draft",3)||!jhex(json_object_get(s->draft,"salt"),32)||
       !jhex(json_object_get(s->draft,"digest"),64)||
       !json_is_integer(json_object_get(s->draft,"bytes")))return true;
    json_int_t n=json_integer_value(json_object_get(s->draft,"bytes"));
    if(n<=0||n>LIMIT)return true;
    s->proof|=DOT_STATE_DRAFT;
    s->digest=json_string_value(json_object_get(s->draft,"digest"));
    s->salt=json_string_value(json_object_get(s->draft,"salt"));
    if(!get_record(fd,rid,"denied",true,&s->denied)||
       !get_record(fd,rid,"request",true,&s->request)||
       !get_record(fd,rid,"reply",true,&s->reply))return false;
    if(s->denied){
        s->state|=DOT_STATE_DENIED;
        if(shape(s->denied,rid,"denied",1)&&same_text(json_object_get(s->denied,"request_digest"),s->digest))
            s->proof|=DOT_STATE_DENIED;
    }
    char h[65];
    if(s->request){
        s->state|=DOT_STATE_REQUEST;
        json_t *v=json_object_get(s->request,"body");
        if(shape(s->request,rid,"request",2)&&same_text(json_object_get(s->request,"request_digest"),s->digest)&&
           body_valid(v)&&json_string_length(v)==(size_t)n&&hash_body(v,s->salt,h)&&!CRYPTO_memcmp(h,s->digest,64))
            s->proof|=DOT_STATE_REQUEST;
    }
    if(s->reply){
        s->state|=DOT_STATE_REPLY;
        json_t *v=json_object_get(s->reply,"body"),*d=json_object_get(s->reply,"body_digest");
        if(shape(s->reply,rid,"reply",3)&&same_text(json_object_get(s->reply,"request_digest"),s->digest)&&
           jhex(d,64)&&hash_body(v,NULL,h)&&!CRYPTO_memcmp(h,json_string_value(d),64))
            s->proof|=DOT_STATE_REPLY;
    }
    return true;
}
/* Side-effect postcondition: read published envelope and re-evaluate state
 * under the SAME descriptor lock. Failed verification is an error, never an
 * excuse to overwrite an existing record. */
static bool check_published(int fd,const char *id,const char *kind,json_t *record,uint32_t expected_plan){
    json_t *actual=NULL;struct facts after={0};
    bool ok=get_record(fd,id,kind,false,&actual)&&json_equal(record,actual)&&
        load_facts(fd,id,&after)&&dot_decide_v1(DOT_ACT_SHOW,after.state,after.proof)==expected_plan;
    json_decref(actual);facts_free(&after);
    return ok?true:fail("Local publication verification failed; inspect the inbox explicitly.");
}
static json_t *base(const char *state){
    return json_pack("{s:i,s:s,s:s,s:b,s:b,s:b}","schema",1,"transport",TRANSPORT,"state",state,
        "remote_delivery",0,"automatic_wake",0,"authenticated_reply",0);
}
static bool set_new(json_t *o,const char *k,json_t *v) {
    if(!v||json_object_set_new(o,k,v)<0)return osfail();
    return true;
}
static bool set_str(json_t *o,const char *k,const char *v){return set_new(o,k,json_string(v));}
static bool set_int(json_t *o,const char *k,json_int_t v){return set_new(o,k,json_integer(v));}
static json_t *envelope(const char *rid,const char *kind) {
    return json_pack("{s:i,s:s,s:s}","schema",1,"id",rid,"kind",kind);
}
static json_t *read_stdin(void){
    char bytes[LIMIT+1];size_t n=0;
    while(n<=LIMIT){
        ssize_t k=read(STDIN_FILENO,bytes+n,LIMIT+1U-n);
        if(k<0&&errno==EINTR)continue;
        if(k<0){osfail();return NULL;}if(!k)break;n+=(size_t)k;
    }
    if(n==0||n>LIMIT){fail("Provide 1–65536 UTF-8 bytes on stdin.");return NULL;}
    json_t *v=json_stringn(bytes,n);if(!v)fail("Input must be valid UTF-8.");return v;
}
struct args {const char *inbox,*action,*id,*digest;int seconds;bool confirm;};

static uint32_t action_code(const char *s){
    static const char *names[]={"init","draft","submit","deny","read","reply","show","follow"};
    for(uint32_t i=0;i<8;i++)if(!strcmp(names[i],s))return i;
    return UINT32_MAX;
}
static bool reject_plan(uint32_t plan,uint32_t action){
    switch(plan){
    case DOT_REJECT_CONFIRM:return fail("Explicit --confirm required. Nothing written.");
    case DOT_REJECT_BODY:return fail("Invalid local body.");
    case DOT_REJECT_MATCH:return fail("Payload differs from reviewed draft. Nothing written.");
    case DOT_REJECT_DENIED:return fail("Draft denied. Create a new draft.");
    case DOT_REJECT_SUBMITTED:return fail("Request already submitted locally; retraction unsupported.");
    case DOT_REJECT_NO_REQUEST:return fail(action==DOT_ACT_READ?"No reviewed submitted request to read.":"No matching reviewed request and digest. Nothing written.");
    case DOT_REJECT_COLLISION:return fail("A different local reply already exists. Nothing overwritten.");
    default:return fail("Invalid or conflicting local envelope state.");
    }
}
static const char *planned_state(uint32_t plan){
    switch(plan){
    case DOT_PLAN_INIT:return "initialized";
    case DOT_PLAN_DRAFT:case DOT_PLAN_SHOW_DRAFT:return "draft";
    case DOT_PLAN_DENY_CREATE:case DOT_PLAN_DENY_REPLAY:case DOT_PLAN_SHOW_DENIED:return "denied";
    case DOT_PLAN_SUBMIT_CREATE:case DOT_PLAN_SUBMIT_PENDING:case DOT_PLAN_READ_PENDING:
    case DOT_PLAN_SHOW_PENDING:case DOT_PLAN_FOLLOW_WAIT:return "awaiting_manual_reply";
    case DOT_PLAN_SUBMIT_REPLIED:case DOT_PLAN_READ_REPLIED:case DOT_PLAN_REPLY_CREATE:
    case DOT_PLAN_REPLY_REPLAY:case DOT_PLAN_SHOW_REPLIED:return "reply_available";
    default:return NULL;
    }
}
static json_t *run_once(const struct args *a,json_t *body,uint32_t *out_plan){
    uint32_t action=action_code(a->action),plan=DOT_REJECT_INVALID;
    int fd=-1;json_t *res=NULL,*record=NULL;struct facts s={0};bool ok=false;
    uint32_t proof=body_valid(body)?DOT_PROOF_BODY:0U;
    if(a->confirm)proof|=DOT_PROOF_CONFIRM;
    *out_plan=DOT_REJECT_INVALID;
    if(action==DOT_ACT_INIT||action==DOT_ACT_DRAFT){
        plan=dot_decide_v1(action,0,proof);
        if(!planned_state(plan)){reject_plan(plan,action);goto done;}
        fd=inbox_open(a->inbox,plan==DOT_PLAN_INIT);
        if(fd<0)goto done;
        if(plan==DOT_PLAN_INIT){res=base(planned_state(plan));ok=res!=NULL;goto done;}
        if(plan!=DOT_PLAN_DRAFT){reject_plan(plan,action);goto done;}
        char rid[37],salt[33],d[65];unsigned char random[16];
        if(!make_uuid(rid)||!random_bytes(random,sizeof random))goto done;
        hex_out(random,16,salt);if(!hash_body(body,salt,d))goto done;
        record=envelope(rid,"draft");res=base(planned_state(plan));
        if(!record||!res||!set_str(record,"salt",salt)||!set_str(record,"digest",d)||
           !set_int(record,"bytes",(json_int_t)json_string_length(body))||
           !set_str(res,"id",rid)||!set_int(res,"bytes",(json_int_t)json_string_length(body))||
           !set_new(res,"preview",json_incref(body))||!publish(fd,rid,"draft",record)||
           !check_published(fd,rid,"draft",record,DOT_PLAN_SHOW_DRAFT))goto done;
        ok=true;goto done;
    }
    if(!uuid_ok(a->id)){fail("Invalid request ID.");goto done;}
    fd=inbox_open(a->inbox,false);if(fd<0)goto done;
    if(!load_facts(fd,a->id,&s))goto done;
    proof|=s.proof;
    if(action==DOT_ACT_SUBMIT&&s.digest&&body_valid(body)){
        char d[65];
        if(hash_body(body,s.salt,d)&&!CRYPTO_memcmp(d,s.digest,64)&&
           json_string_length(body)==(size_t)json_integer_value(json_object_get(s.draft,"bytes")))
            proof|=DOT_PROOF_MATCH;
    }
    if(action==DOT_ACT_REPLY&&s.digest&&body_valid(body)&&good_hex(a->digest,64)&&
       !CRYPTO_memcmp(a->digest,s.digest,64)){
        char d[65];if(!hash_body(body,NULL,d))goto done;
        proof|=DOT_PROOF_MATCH;
        record=envelope(a->id,"reply");
        if(!record||!set_new(record,"body",json_incref(body))||!set_str(record,"request_digest",s.digest)||
           !set_str(record,"body_digest",d))goto done;
        if(s.reply&&json_equal(record,s.reply))proof|=DOT_PROOF_EQUAL;
    }
    plan=dot_decide_v1(action,s.state,proof);
    const char *status=planned_state(plan);
    if(!status){reject_plan(plan,action);goto done;}
    if(!s.digest){fail("Invalid local proof.");goto done;}
    res=base(status);
    if(!res||!set_str(res,"id",a->id)||!set_str(res,"request_digest",s.digest))goto done;
    /* Execute only the explicit returned assembly plan; no second C decision
     * of whether a transition is permitted. Unknown plans fail closed. */
    switch(plan){
    case DOT_PLAN_SUBMIT_CREATE:
        record=envelope(a->id,"request");
        if(!record||!set_new(record,"body",json_incref(body))||!set_str(record,"request_digest",s.digest)||
           !publish(fd,a->id,"request",record)||
           !check_published(fd,a->id,"request",record,DOT_PLAN_SHOW_PENDING))goto done;
        break;
    case DOT_PLAN_DENY_CREATE:
        record=envelope(a->id,"denied");
        if(!record||!set_str(record,"request_digest",s.digest)||!publish(fd,a->id,"denied",record)||
           !check_published(fd,a->id,"denied",record,DOT_PLAN_SHOW_DENIED))goto done;
        break;
    case DOT_PLAN_READ_PENDING:case DOT_PLAN_READ_REPLIED:
        if(!s.request||!set_new(res,"request",json_incref(json_object_get(s.request,"body"))))goto done;
        break;
    case DOT_PLAN_REPLY_CREATE:
        if(!record||!publish(fd,a->id,"reply",record)||
           !check_published(fd,a->id,"reply",record,DOT_PLAN_SHOW_REPLIED))goto done;
        /* fall through to the common receipt output */
        __attribute__((fallthrough));
    case DOT_PLAN_REPLY_REPLAY:
        if(!record||!set_new(res,"body_digest",json_incref(json_object_get(record,"body_digest"))))goto done;
        break;
    case DOT_PLAN_SHOW_REPLIED:
        if(!s.reply||!set_new(res,"reply",json_incref(json_object_get(s.reply,"body")))||
           !set_new(res,"body_digest",json_incref(json_object_get(s.reply,"body_digest"))))goto done;
        break;
    case DOT_PLAN_SUBMIT_PENDING:case DOT_PLAN_SUBMIT_REPLIED:case DOT_PLAN_DENY_REPLAY:
    case DOT_PLAN_SHOW_DRAFT:case DOT_PLAN_SHOW_DENIED:case DOT_PLAN_SHOW_PENDING:case DOT_PLAN_FOLLOW_WAIT:
        break;
    default:reject_plan(plan,action);goto done;
    }
    ok=true;
done:
    facts_free(&s);json_decref(record);if(fd>=0)close(fd);
    if(!ok){json_decref(res);if(!error_msg)osfail();return NULL;}
    *out_plan=plan;return res;
}
static bool parse(int argc,char **argv,int i,struct args *a){
    if(i+3>=argc||strcmp(argv[i],"local")||strcmp(argv[i+1],"--inbox"))return fail("Use local --inbox ABS ACTION.");
    a->inbox=argv[i+2];a->action=argv[i+3];a->seconds=30;i+=4;
    if(!strcmp(a->action,"init")||!strcmp(a->action,"draft"))return i==argc?true:fail("Unexpected arguments.");
    if(strcmp(a->action,"submit")&&strcmp(a->action,"deny")&&strcmp(a->action,"read")&&strcmp(a->action,"reply")&&
       strcmp(a->action,"show")&&strcmp(a->action,"follow"))return fail("Unsupported local action.");
    if(i>=argc)return fail("Invalid request ID.");
    a->id=argv[i++];
    bool seen_seconds=false;
    while(i<argc){
        if(!strcmp(argv[i],"--confirm")&&(!strcmp(a->action,"submit")||!strcmp(a->action,"reply"))&&!a->confirm){a->confirm=true;i++;}
        else if(!strcmp(argv[i],"--request-digest")&&!strcmp(a->action,"reply")&&!a->digest&&i+1<argc){a->digest=argv[i+1];i+=2;}
        else if(!strcmp(argv[i],"--seconds")&&!strcmp(a->action,"follow")&&!seen_seconds&&i+1<argc){
            char *end=NULL;errno=0;long n=strtol(argv[i+1],&end,10);
            if(errno||!end||end==argv[i+1]||*end||n<0||n>60)return fail("Follow timeout must be 0–60 seconds.");
            a->seconds=(int)n;seen_seconds=true;i+=2;
        }else return fail("Unexpected arguments.");
    }
    if((!strcmp(a->action,"submit")||!strcmp(a->action,"reply"))&&!a->confirm)return fail("Explicit --confirm required. Nothing written.");
    if(!strcmp(a->action,"reply")&&!a->digest)return fail("No matching reviewed request and digest. Nothing written.");
    return true;
}
static json_t *capabilities(void){
    return json_pack("{s:i,s:b,s:b,s:b,s:b,s:b,s:b,s:b,s:b}","schema",1,"mock",0,"local_manual",1,
     "local_manual_requires_connected_computer_and_explicit_chat",1,"direct_dot_api",0,"automatic_wake",0,
     "email_transport",0,"codex_transport",0,"account_history_import",0);
}
static bool output(FILE *stream,json_t *record){
    size_t n=0;char *data=record?canonical(record,&n):NULL;
    if(!data)return false;
    bool ok=fwrite(data,1,n,stream)==n&&fflush(stream)==0;free(data);return ok;
}

int main(int argc,char **argv){
    (void)umask(0077);
    int i=1;bool machine=i<argc&&!strcmp(argv[i],"--json");if(machine)i++;
    struct args a={0};json_t *body=NULL,*res=NULL;int rc=1;uint32_t plan=DOT_REJECT_INVALID;
    if(i+1==argc&&!strcmp(argv[i],"capabilities"))res=capabilities();
    else if(parse(argc,argv,i,&a)){
        bool has_body=!strcmp(a.action,"draft")||!strcmp(a.action,"submit")||!strcmp(a.action,"reply");
        if(has_body){body=read_stdin();if(!body)goto done;}
        if(!strcmp(a.action,"follow")){
            double start=now();if(start<0){osfail();goto done;}
            for(;;){
                res=run_once(&a,NULL,&plan);if(!res)break;
                double t=now();if(t<0){json_decref(res);res=NULL;osfail();break;}
                if(plan!=DOT_PLAN_FOLLOW_WAIT||t-start>=a.seconds)break;
                json_decref(res);res=NULL;pause_ms(100);
            }
        }else res=run_once(&a,body,&plan);
    }
    if(res){
        rc=plan==DOT_PLAN_FOLLOW_WAIT?2:0;
        if(!machine&&a.action)puts("LOCAL MANUAL HANDOFF ONLY — no remote delivery, automatic wake or authenticated reply");
        if(!output(stdout,res)){rc=1;osfail();}
    }
done:
    json_decref(body);json_decref(res);
    if(rc==1){json_t *err=json_pack("{s:s,s:s}","error",error_msg?error_msg:"Local inbox error.", "transport",TRANSPORT);
        if(!output(stderr,err))fputs("{\"error\":\"Local inbox error.\",\"transport\":\"local-manual\"}\n",stderr);
        json_decref(err);}
    return rc;
}
