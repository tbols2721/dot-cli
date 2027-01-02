/*
 * Native C prepared-request lifecycle and validated local mail readback.
 * Included by dot_local.c to reuse its translation-unit-private storage,
 * encoding and cryptographic primitives, without widening their ABI.
 * Selected-Sent and selected-reply parsers are private includes. No transport.
 */
#define MAIL_TRANSPORT "mail-draft-import"
#define MAIL_ERROR "Unsupported or inconsistent local mail state. Nothing written."
enum { MAIL_ADDRESS=255, MAIL_DATE=32, MAIL_HEADER=1024, MAIL_ID=255 };
struct mail_state {
    json_t *draft,*denied,*prepared,*binding,*reply;
    char from[MAIL_ADDRESS],to[MAIL_ADDRESS],generated[MAIL_ID];
    const char *digest,*salt,*date,*thread;
    size_t bytes;
};
struct mail_out {json_t *json;unsigned char *wire;size_t len;};
struct mail_args {
    const char *path,*action,*id,*digest,*source_digest,*from,*to;
    unsigned seconds;bool confirm;
};
static bool mail_fail(void){return fail(MAIL_ERROR);}
static const char *mail_field(json_t *o,const char *name){
    json_t *v=json_object_get(o,name);
    if(!json_is_string(v)||json_string_length(v)!=strlen(json_string_value(v)))return NULL;
    return json_string_value(v);
}
static bool mail_ascii_alnum(unsigned char c){
    return (c>='a'&&c<='z')||(c>='A'&&c<='Z')||(c>='0'&&c<='9');
}
static unsigned char mail_lower(unsigned char c){return c>='A'&&c<='Z'?(unsigned char)(c-'A'+'a'):c;}
static bool mail_atom(const char *s,size_t n){
    if(!n)return false;
    bool atom=false;
    for(size_t i=0;i<n;i++){
        unsigned char c=(unsigned char)s[i];
        if(c=='.'){if(!atom)return false;atom=false;}
        else if(c&&(mail_ascii_alnum(c)||c==96U||strchr("!#$%&'*+/=?^_{|}~-",c)))atom=true;
        else return false;
    }
    return atom;
}
static bool mail_domain(const char *s,size_t n){
    if(!n||n>253)return false;
    size_t first=0;
    for(size_t i=0;i<=n;i++){
        if(i==n||s[i]=='.'){
            if(i==first||i-first>63||!mail_ascii_alnum((unsigned char)s[first])||
               !mail_ascii_alnum((unsigned char)s[i-1]))return false;
            first=i+1;
        }else if(!mail_ascii_alnum((unsigned char)s[i])&&s[i]!='-')return false;
    }
    return true;
}
static bool mail_mailbox(const char *s,char out[MAIL_ADDRESS]){
    if(!s)return false;
    size_t n=strlen(s);
    const char *at=strchr(s,'@');
    if(n<3||n>=MAIL_ADDRESS||!at||strchr(at+1,'@')||!strchr(at+1,'.'))return false;
    size_t local=(size_t)(at-s);
    if(local>64||!mail_atom(s,local)||!mail_domain(at+1,n-local-1))return false;
    memcpy(out,s,local+1);
    for(size_t i=local+1;i<n;i++)out[i]=(char)mail_lower((unsigned char)s[i]);
    out[n]='\0';return true;
}
static bool mail_message_id(const char *s){
    if(!s)return false;
    size_t n=strlen(s);
    if(n<5||n>=MAIL_ID||s[0]!='<'||s[n-1]!='>')return false;
    const char *at=strchr(s+1,'@');
    if(!at||strchr(at+1,'@'))return false;
    size_t k=(size_t)(at-s);
    return k>1&&mail_atom(s+1,k-1)&&mail_domain(at+1,n-k-2);
}
static bool mail_generated(const char *rid,char s[MAIL_ID]){
    int n=snprintf(s,MAIL_ID,"<%s@dot-cli.invalid>",rid);
    return n>0&&n<MAIL_ID;
}
static bool mail_bound_id(const char *s,const char *generated){
    static const char suffix[]="@dot-cli.invalid>";
    if(!mail_message_id(s))return false;
    size_t n=strlen(s),k=sizeof suffix-1;
    if(n>=k){
        bool reserved=true;
        for(size_t i=0;i<k;i++)if(mail_lower((unsigned char)s[n-k+i])!=(unsigned char)suffix[i])reserved=false;
        if(reserved&&strcmp(s,generated))return false;
    }
    return true;
}
/* Jansson validates UTF-8 at the string boundary. This length-based scan
 * additionally rejects embedded NUL, forbidden controls, bare CR, C1,
 * and directional format characters. No advancement outside the buffer. */
static bool mail_text(json_t *v){
    if(!body_valid(v))return false;
    const unsigned char *p=(const unsigned char *)json_string_value(v);
    size_t n=json_string_length(v);
    for(size_t i=0;i<n;){
        uint32_t cp=p[i++];unsigned more=0;
        if(cp>=0x80U){
            if(cp>=0xc2U&&cp<=0xdfU){cp&=0x1fU;more=1;}
            else if(cp>=0xe0U&&cp<=0xefU){cp&=0x0fU;more=2;}
            else if(cp>=0xf0U&&cp<=0xf4U){cp&=7U;more=3;}
            else return false;
            if(more>n-i)return false;
            for(unsigned j=0;j<more;j++){
                unsigned char c=p[i++];if((c&0xc0U)!=0x80U)return false;
                cp=(cp<<6)|(c&0x3fU);
            }
            if((more==1&&cp<0x80U)||(more==2&&cp<0x800U)||(more==3&&cp<0x10000U)||
               cp>0x10ffffU||(cp>=0xd800U&&cp<=0xdfffU))return false;
        }
        if((cp<32U&&cp!=9U&&cp!=10U&&cp!=13U)||(cp>=127U&&cp<=159U)||
           cp==0x061cU||cp==0x200eU||cp==0x200fU||
           (cp>=0x202aU&&cp<=0x202eU)||(cp>=0x2066U&&cp<=0x2069U))return false;
        if(cp==13U&&(i==n||p[i]!='\n'))return false;
    }
    return true;
}
static const char *const mail_week[]={"Sun","Mon","Tue","Wed","Thu","Fri","Sat"};
static const char *const mail_month[]={"Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"};
static bool mail_leap(unsigned y){return y%4U==0&&(y%100U!=0||y%400U==0);}
static unsigned mail_days(unsigned y,unsigned m){
    static const unsigned counts[]={31,28,31,30,31,30,31,31,30,31,30,31};
    return counts[m]+(m==1&&mail_leap(y)?1U:0U);
}
static bool mail_number(const char *s,size_t n,unsigned *out){
    unsigned v=0;
    for(size_t i=0;i<n;i++){if(s[i]<'0'||s[i]>'9')return false;v=v*10U+(unsigned)(s[i]-'0');}
    *out=v;return true;
}
static bool mail_checked_date(const char *s){
    if(!s||strlen(s)!=31||s[3]!=','||s[4]!=' '||s[7]!=' '||s[11]!=' '||
       s[16]!=' '||s[19]!=':'||s[22]!=':'||s[25]!=' '||strcmp(s+26,"+0000"))return false;
    unsigned w=0,m=0,d,y,h,min,sec;
    while(w<7&&memcmp(s,mail_week[w],3))w++;
    while(m<12&&memcmp(s+8,mail_month[m],3))m++;
    if(w==7||m==12||!mail_number(s+5,2,&d)||!mail_number(s+12,4,&y)||
       !mail_number(s+17,2,&h)||!mail_number(s+20,2,&min)||!mail_number(s+23,2,&sec)||
       y==0||d==0||d>mail_days(y,m)||h>23||min>59||sec>59)return false;
    unsigned prev=y-1,days=365U*prev+prev/4U-prev/100U+prev/400U+d;
    for(unsigned i=0;i<m;i++)days+=mail_days(y,i);
    return days%7U==w;
}
static bool mail_date_now(char out[MAIL_DATE]){
    struct timespec ts;struct tm utc;
    if(clock_gettime(CLOCK_REALTIME,&ts)<0||!gmtime_r(&ts.tv_sec,&utc)||
       utc.tm_year< -1899||utc.tm_year>8099||utc.tm_mon<0||utc.tm_mon>11||
       utc.tm_wday<0||utc.tm_wday>6)return mail_fail();
    int n=snprintf(out,MAIL_DATE,"%s, %02d %s %04d %02d:%02d:%02d +0000",
        mail_week[utc.tm_wday],utc.tm_mday,mail_month[utc.tm_mon],utc.tm_year+1900,
        utc.tm_hour,utc.tm_min,utc.tm_sec);
    return n==31&&mail_checked_date(out)?true:mail_fail();
}
static bool mail_hash(const void *data,size_t n,const char *salt,char out[65]){
    EVP_MD_CTX *ctx=EVP_MD_CTX_new();if(!ctx)return osfail();
    unsigned char d[EVP_MAX_MD_SIZE],prefix[16];unsigned len=0;bool ok=false;
    if(EVP_DigestInit_ex(ctx,EVP_sha256(),NULL)!=1)goto done;
    if(salt){
        if(!good_hex(salt,32))goto done;
        for(size_t i=0;i<16;i++)prefix[i]=(unsigned char)((unhex((unsigned char)salt[2*i])<<4)|unhex((unsigned char)salt[2*i+1]));
        if(EVP_DigestUpdate(ctx,prefix,sizeof prefix)!=1)goto done;
    }
    if(EVP_DigestUpdate(ctx,data,n)!=1||EVP_DigestFinal_ex(ctx,d,&len)!=1||len!=32U)goto done;
    hex_out(d,32,out);ok=true;
done: EVP_MD_CTX_free(ctx);return ok?true:osfail();
}
static bool mail_copy(json_t *dst,const char *key,json_t *src,const char *src_key){
    json_t *v=json_object_get(src,src_key);
    return v&&json_object_set(dst,key,v)==0?true:osfail();
}
static bool mail_review(json_t *draft,json_t *body,const char *salt,char out[65]){
    if(!mail_text(body))return mail_fail();
    json_t *r=json_object();char *data=NULL;size_t n=0;bool ok=false;
    if(!r){osfail();goto done;}
    if(!mail_copy(r,"id",draft,"id")||!mail_copy(r,"from",draft,"from")||
       !mail_copy(r,"to",draft,"to")||!mail_copy(r,"date",draft,"date")||
       json_object_set(r,"body",body)<0)goto done;
    data=canonical(r,&n);if(data)ok=mail_hash(data,n,salt,out);
done: free(data);json_decref(r);return ok?true:mail_fail();
}
/* Maximum 2*LIMIT normalized bytes, 4*ceil(n/3) base64 bytes, 76-column
 * wraps. EVP writes a final NUL so allocate e+1. Wire length excludes it.
 * Call only with validated canonical state. */
static bool mail_render(const char *rid,struct mail_state *s,json_t *body,unsigned char **out,size_t *length){
    *out=NULL;*length=0;
    if(!uuid_ok(rid)||!mail_text(body))return mail_fail();
    unsigned char *text=NULL,*encoded=NULL,*wire=NULL;bool ok=false;
    text=malloc(2U*LIMIT);if(!text){osfail();goto done;}
    const unsigned char *p=(const unsigned char *)json_string_value(body);
    size_t n=json_string_length(body),t=0;
    for(size_t i=0;i<n;i++){
        if(p[i]=='\r'){text[t++]='\r';text[t++]='\n';i++;}
        else if(p[i]=='\n'){text[t++]='\r';text[t++]='\n';}
        else text[t++]=p[i];
    }
    size_t e=4U*((t+2U)/3U);
    encoded=malloc(e+1U);if(!encoded){osfail();goto done;}
    int got=EVP_EncodeBlock(encoded,text,(int)t);
    if(got<0||(size_t)got!=e){mail_fail();goto done;}
    char header[MAIL_HEADER];
    int h=snprintf(header,sizeof header,
        "From: %s\r\nTo: %s\r\nSubject: Dot CLI request %s\r\nDate: %s\r\nMessage-ID: %s\r\n"
        "MIME-Version: 1.0\r\nContent-Type: text/plain; charset=\"utf-8\"\r\nContent-Transfer-Encoding: base64\r\n\r\n",
        s->from,s->to,rid,s->date,s->generated);
    if(h<0||(size_t)h>=sizeof header){mail_fail();goto done;}
    size_t cap=(size_t)h+e+2U*((e+75U)/76U);
    wire=malloc(cap);if(!wire){osfail();goto done;}
    memcpy(wire,header,(size_t)h);size_t at=(size_t)h;
    for(size_t i=0;i<e;){
        size_t k=e-i<76U?e-i:76U;
        memcpy(wire+at,encoded+i,k);at+=k;i+=k;
        wire[at++]='\r';wire[at++]='\n';
    }
    if(at!=cap){mail_fail();goto done;}
    *out=wire;*length=cap;wire=NULL;ok=true;
done: free(wire);free(encoded);free(text);return ok;
}
static bool mail_wire_digest(const char *rid,struct mail_state *s,json_t *body,char out[65]){
    unsigned char *wire=NULL;size_t n=0;
    if(!mail_render(rid,s,body,&wire,&n))return false;
    bool ok=mail_hash(wire,n,NULL,out);free(wire);return ok;
}
static void mail_state_free(struct mail_state *s){
    json_decref(s->draft);json_decref(s->denied);json_decref(s->prepared);
    json_decref(s->binding);json_decref(s->reply);memset(s,0,sizeof *s);
}
static bool mail_load_draft(const char *id,struct mail_state *s){
    const char *from=mail_field(s->draft,"from"),*to=mail_field(s->draft,"to");
    s->date=mail_field(s->draft,"date");s->digest=mail_field(s->draft,"digest");s->salt=mail_field(s->draft,"salt");
    json_t *count=json_object_get(s->draft,"bytes");
    if(!shape(s->draft,id,"mail-draft",6)||!mail_mailbox(from,s->from)||!mail_mailbox(to,s->to)||
       strcmp(from,s->from)||strcmp(to,s->to)||!strcmp(from,to)||!mail_checked_date(s->date)||
       !good_hex(s->digest,64)||!good_hex(s->salt,32)||!json_is_integer(count)||
       json_integer_value(count)<1||json_integer_value(count)>LIMIT||!mail_generated(id,s->generated))return mail_fail();
    s->bytes=(size_t)json_integer_value(count);s->thread=s->generated;return true;
}
static bool mail_load(int fd,const char *id,struct mail_state *s){
    if(!get_record(fd,id,"mail-draft",false,&s->draft)||!mail_load_draft(id,s)||
       !get_record(fd,id,"mail-denied",true,&s->denied)||!get_record(fd,id,"mail-prepared",true,&s->prepared)||
       !get_record(fd,id,"mail-sent-binding",true,&s->binding)||!get_record(fd,id,"mail-reply",true,&s->reply))return false;
    if(s->denied&&(!shape(s->denied,id,"mail-denied",1)||
       !same_text(json_object_get(s->denied,"request_digest"),s->digest)||s->prepared||s->binding||s->reply))return mail_fail();
    char h[65];json_t *prepared_body=json_object_get(s->prepared,"body");
    if(s->prepared&&(!shape(s->prepared,id,"mail-prepared",3)||
       !same_text(json_object_get(s->prepared,"request_digest"),s->digest)||
       !mail_text(prepared_body)||json_string_length(prepared_body)!=s->bytes||
       !mail_review(s->draft,prepared_body,s->salt,h)||CRYPTO_memcmp(h,s->digest,64)||
       !mail_wire_digest(id,s,prepared_body,h)||!same_text(json_object_get(s->prepared,"message_digest"),h)))return mail_fail();
    if(s->binding){
        const char *thread=mail_field(s->binding,"message_id");
        if(!s->prepared||!shape(s->binding,id,"mail-sent-binding",4)||
           !same_text(json_object_get(s->binding,"request_digest"),s->digest)||
           !jhex(json_object_get(s->binding,"source_digest"),64)||
           !hash_body(prepared_body,NULL,h)||!same_text(json_object_get(s->binding,"body_digest"),h)||
           !mail_bound_id(thread,s->generated))return mail_fail();
        s->thread=thread;
    }
    if(s->reply){
        json_t *body=json_object_get(s->reply,"body");
        const char *mid=mail_field(s->reply,"message_id");
        if(!s->prepared||!shape(s->reply,id,"mail-reply",s->binding?6U:5U)||
           !same_text(json_object_get(s->reply,"request_digest"),s->digest)||
           !jhex(json_object_get(s->reply,"source_digest"),64)||!mail_text(body)||
           !hash_body(body,NULL,h)||!same_text(json_object_get(s->reply,"body_digest"),h)||
           !mail_message_id(mid)||!strcmp(mid,s->generated)||!strcmp(mid,s->thread)||
           (s->binding&&!same_text(json_object_get(s->reply,"request_message_id"),s->thread)))return mail_fail();
    }
    return true;
}
static json_t *mail_base(const char *status){
    json_t *v=base(status);
    if(!v||!set_str(v,"transport",MAIL_TRANSPORT)){json_decref(v);return NULL;}
    return v;
}
static json_t *mail_capabilities(void){
    json_t *v=mail_base("capabilities");if(!v)return NULL;
    if(!set_new(v,"prepare_rfc5322",json_true())||
       !set_new(v,"selected_reply_import",json_true())||!set_new(v,"selected_sent_binding",json_true())||
       !set_new(v,"mail_client_invocation",json_false())||!set_new(v,"email_transport",json_false())||
       !set_new(v,"mailbox_access",json_false())||!set_new(v,"automatic_send",json_false())||
       !set_new(v,"direct_dot_api",json_false())){json_decref(v);return NULL;}
    return v;
}
static json_t *mail_status(const char *id,struct mail_state *s){
    const char *status=s->denied?"denied":s->reply?"reply_imported":s->binding?"selected_sent_bound":s->prepared?"prepared_not_sent":"draft";
    json_t *v=mail_base(status);char subject[64];
    int n=snprintf(subject,sizeof subject,"Dot CLI request %s",id);
    if(!v||n<=0||(size_t)n>=sizeof subject||!set_str(v,"id",id)||!set_str(v,"request_digest",s->digest)||
       !set_str(v,"from",s->from)||!set_str(v,"to",s->to)||!set_str(v,"subject",subject)||
       !set_str(v,"message_id",s->thread))goto bad;
    if(s->prepared&&!mail_copy(v,"message_digest",s->prepared,"message_digest"))goto bad;
    if(s->binding&&(!set_str(v,"generated_message_id",s->generated)||
       !mail_copy(v,"sent_source_digest",s->binding,"source_digest")||!mail_copy(v,"sent_body_digest",s->binding,"body_digest")))goto bad;
    if(s->reply&&(!mail_copy(v,"reply",s->reply,"body")||!mail_copy(v,"body_digest",s->reply,"body_digest")||
       !mail_copy(v,"source_digest",s->reply,"source_digest")||!mail_copy(v,"reply_message_id",s->reply,"message_id")))goto bad;
    return v;
bad: json_decref(v);return NULL;
}
static void mail_out_free(struct mail_out *o){json_decref(o->json);free(o->wire);memset(o,0,sizeof *o);}
#include "dot_mail_sent.inc"
#include "dot_mail_reply.inc"

static bool mail_parse(int argc,char **argv,int i,struct mail_args *a,bool machine){
    if(i+1==argc&&!strcmp(argv[i],"capabilities")){a->action="capabilities";return true;}
    if(i+2>=argc||strcmp(argv[i],"--outbox"))return mail_fail();
    a->path=argv[i+1];a->action=argv[i+2];a->seconds=30;i+=3;
    if(!strcmp(a->action,"init")||!strcmp(a->action,"capabilities"))return i==argc?true:mail_fail();
    if(!strcmp(a->action,"draft")){
        while(i<argc){
            if(i+1>=argc)return mail_fail();
            if(!strcmp(argv[i],"--from")&&!a->from)a->from=argv[i+1];
            else if(!strcmp(argv[i],"--to")&&!a->to)a->to=argv[i+1];
            else return mail_fail();
            i+=2;
        }
        char from[MAIL_ADDRESS],to[MAIL_ADDRESS];
        return mail_mailbox(a->from,from)&&mail_mailbox(a->to,to)&&strcmp(from,to)?true:mail_fail();
    }
    bool prepare=!strcmp(a->action,"prepare"),export=!strcmp(a->action,"export"),follow=!strcmp(a->action,"follow");
    bool bind=!strcmp(a->action,"bind-sent")||!strcmp(a->action,"import-reply");
    bool inspect=!strcmp(a->action,"inspect-sent")||!strcmp(a->action,"inspect-reply");
    if(!prepare&&!export&&!follow&&!bind&&!inspect&&strcmp(a->action,"compose")&&strcmp(a->action,"show")&&strcmp(a->action,"deny"))return mail_fail();
    if(i>=argc||!uuid_ok(argv[i]))return mail_fail();
    a->id=argv[i++];bool timing=false;
    while(i<argc){
        if((prepare||export||bind)&&!a->confirm&&!strcmp(argv[i],"--confirm")){a->confirm=true;i++;}
        else if(prepare&&!a->digest&&!strcmp(argv[i],"--request-digest")&&i+1<argc){
            a->digest=argv[i+1];if(!good_hex(a->digest,64))return mail_fail();i+=2;
        }else if(bind&&!a->source_digest&&!strcmp(argv[i],"--source-digest")&&i+1<argc){
            a->source_digest=argv[i+1];if(!good_hex(a->source_digest,64))return mail_fail();i+=2;
        }else if(follow&&!timing&&!strcmp(argv[i],"--seconds")&&i+1<argc){
            const char *v=argv[i+1];if(*v=='+')v++;
            if(!*v||strlen(v)>2||!mail_number(v,strlen(v),&a->seconds)||a->seconds>60)return mail_fail();
            timing=true;i+=2;
        }else return mail_fail();
    }
    if(((prepare||export||bind)&&!a->confirm)||(prepare&&!a->digest)||(bind&&!a->source_digest))return mail_fail();
    if(export&&(machine||isatty(STDOUT_FILENO)))return fail("Export requires nonterminal stdout and no --json.");
    return true;
}
static bool mail_create_draft(int fd,const struct mail_args *a,json_t *body,struct mail_state *s,struct mail_out *out){
    char id[37],salt[33],date[MAIL_DATE],digest[65];unsigned char random[16];
    if(!mail_text(body)||!mail_mailbox(a->from,s->from)||!mail_mailbox(a->to,s->to)||!strcmp(s->from,s->to)||
       !make_uuid(id)||!random_bytes(random,sizeof random)||!mail_date_now(date))return mail_fail();
    hex_out(random,16,salt);s->draft=envelope(id,"mail-draft");
    if(!s->draft||!set_str(s->draft,"from",s->from)||!set_str(s->draft,"to",s->to)||
       !set_str(s->draft,"date",date)||!set_str(s->draft,"salt",salt)||
       !set_int(s->draft,"bytes",(json_int_t)json_string_length(body))||
       !mail_review(s->draft,body,salt,digest)||!set_str(s->draft,"digest",digest)||!mail_load_draft(id,s))return mail_fail();
    out->json=mail_status(id,s);
    if(!out->json||!set_int(out->json,"bytes",(json_int_t)s->bytes)||json_object_set(out->json,"preview",body)<0)return mail_fail();
    return publish(fd,id,"mail-draft",s->draft);
}
static bool mail_run_once(const struct mail_args *a,json_t *body,const struct mail_raw *raw,struct mail_out *out){
    if(!strcmp(a->action,"capabilities")){out->json=mail_capabilities();return out->json!=NULL;}
    int fd=inbox_open(a->path,!strcmp(a->action,"init"));if(fd<0)return false;
    struct mail_state s={0};bool ok=false;json_t *candidate=NULL;
    if(!strcmp(a->action,"init")){out->json=mail_base("initialized");ok=out->json!=NULL;goto done;}
    if(!strcmp(a->action,"draft")){ok=mail_create_draft(fd,a,body,&s,out);goto done;}
    if(!mail_load(fd,a->id,&s))goto done;
    if(!strcmp(a->action,"prepare")){
        char h[65];
        if(s.denied||!mail_text(body)||json_string_length(body)!=s.bytes||
           CRYPTO_memcmp(a->digest,s.digest,64)||!mail_review(s.draft,body,s.salt,h)||
           CRYPTO_memcmp(h,s.digest,64)||!mail_wire_digest(a->id,&s,body,h)){mail_fail();goto done;}
        candidate=envelope(a->id,"mail-prepared");
        if(!candidate||!set_str(candidate,"request_digest",s.digest)||!set_str(candidate,"message_digest",h)||
           json_object_set(candidate,"body",body)<0)goto done;
        if(s.prepared&&!json_equal(s.prepared,candidate)){mail_fail();goto done;}
        bool fresh=s.prepared==NULL;
        if(fresh)s.prepared=json_incref(candidate);
        out->json=mail_status(a->id,&s);
        ok=out->json&&(!fresh||publish(fd,a->id,"mail-prepared",candidate));
    }else if(!strcmp(a->action,"deny")){
        if(s.prepared){mail_fail();goto done;}
        bool fresh=s.denied==NULL;
        if(fresh){
            s.denied=envelope(a->id,"mail-denied");
            if(!s.denied||!set_str(s.denied,"request_digest",s.digest))goto done;
        }
        out->json=mail_status(a->id,&s);
        ok=out->json&&(!fresh||publish(fd,a->id,"mail-denied",s.denied));
    }else if(!strcmp(a->action,"compose")||!strcmp(a->action,"export")){
        if(!s.prepared||s.binding||s.reply){mail_fail();goto done;}
        if(!strcmp(a->action,"export"))ok=mail_render(a->id,&s,json_object_get(s.prepared,"body"),&out->wire,&out->len);
        else{
            out->json=mail_status(a->id,&s);
            ok=out->json&&mail_copy(out->json,"body",s.prepared,"body");
        }
    }else if(!strcmp(a->action,"inspect-sent")||!strcmp(a->action,"bind-sent")){
        candidate=mail_sent_record(a->id,&s,raw);
        if(!candidate)goto done;
        if(s.binding&&!json_equal(s.binding,candidate)){mail_fail();goto done;}
        if(!strcmp(a->action,"inspect-sent")){
            out->json=mail_sent_preview(a->id,&s,candidate);
            ok=out->json!=NULL;
        }else{
            const char *checksum=mail_field(candidate,"source_digest");
            if(!checksum||CRYPTO_memcmp(checksum,a->source_digest,64)){mail_fail();goto done;}
            bool fresh=s.binding==NULL;
            if(fresh){
                s.binding=json_incref(candidate);s.thread=mail_field(s.binding,"message_id");
            }
            out->json=mail_status(a->id,&s);
            ok=out->json&&(!fresh||publish(fd,a->id,"mail-sent-binding",candidate));
        }
    }else if(!strcmp(a->action,"inspect-reply")||!strcmp(a->action,"import-reply")){
        candidate=mail_reply_record(a->id,&s,raw);
        if(!candidate)goto done;
        if(s.reply&&!json_equal(s.reply,candidate)){mail_fail();goto done;}
        if(!strcmp(a->action,"inspect-reply")){
            out->json=mail_reply_preview(a->id,&s,candidate);
            ok=out->json!=NULL;
        }else{
            const char *checksum=mail_field(candidate,"source_digest");
            if(!checksum||CRYPTO_memcmp(checksum,a->source_digest,64)){mail_fail();goto done;}
            bool fresh=s.reply==NULL;
            if(fresh)s.reply=json_incref(candidate);
            out->json=mail_status(a->id,&s);
            ok=out->json&&(!fresh||publish(fd,a->id,"mail-reply",candidate));
        }
    }else if(!strcmp(a->action,"show")||!strcmp(a->action,"follow")){
        out->json=mail_status(a->id,&s);ok=out->json!=NULL;
    }else mail_fail();
done:
    json_decref(candidate);mail_state_free(&s);close(fd);
    if(!ok){mail_out_free(out);if(!error_msg)mail_fail();}
    return ok;
}
static bool mail_pending(json_t *v){
    return same_text(json_object_get(v,"state"),"prepared_not_sent")||same_text(json_object_get(v,"state"),"selected_sent_bound");
}
static int mail_entry(int argc,char **argv,int i,bool machine){
    struct mail_args a={0};struct mail_out out={0};struct mail_raw raw={0};json_t *body=NULL;int rc=1;
    // Closed output sink is a failed export, not an atomic write.
    struct sigaction sa={0};sa.sa_handler=SIG_IGN;
    if(sigemptyset(&sa.sa_mask)<0||sigaction(SIGPIPE,&sa,NULL)<0){osfail();goto done;}
    if(i+1==argc&&!strcmp(argv[i],"--help")){
        const char *help="Native local prepared-mail and selected-file import only; no send or mailbox access.\n"
            "Usage: dot-cli-c [--json] mail capabilities | mail --outbox ABS ACTION\n"
            "Actions: init | draft --from ADDRESS --to ADDRESS | prepare ID --request-digest HEX --confirm | deny ID | compose ID | export ID --confirm | show ID | follow ID [--seconds 0..60]\n"
            "Selected Sent: inspect-sent ID | bind-sent ID --source-digest HEX --confirm; raw selected file on stdin.\n"
            "Selected reply: inspect-reply ID | import-reply ID --source-digest HEX --confirm; raw selected file on stdin.\n"
            "Export: nonterminal stdout without --json.\n";
        if(fputs(help,stdout)==EOF||fflush(stdout)!=0){osfail();goto done;}
        return 0;
    }
    if(!mail_parse(argc,argv,i,&a,machine))goto done;
    if(!strcmp(a.action,"draft")||!strcmp(a.action,"prepare")){
        body=read_stdin();if(!body||!mail_text(body)){mail_fail();goto done;}
    }
    if(!strcmp(a.action,"inspect-sent")||!strcmp(a.action,"bind-sent")||
       !strcmp(a.action,"inspect-reply")||!strcmp(a.action,"import-reply")){
        if(!mail_raw_read(&raw))goto done;
    }
    if(!strcmp(a.action,"follow")){
        double start=now();if(start<0){osfail();goto done;}
        for(;;){
            if(!mail_run_once(&a,NULL,NULL,&out))goto done;
            double t=now();if(t<0){osfail();goto done;}
            if(!mail_pending(out.json)||t-start>=(double)a.seconds)break;
            mail_out_free(&out);pause_ms(100);
        }
        rc=mail_pending(out.json)?2:0;
    }else{
        if(!mail_run_once(&a,body,&raw,&out))goto done;
        rc=0;
    }
    if(out.wire){
        if(fwrite(out.wire,1,out.len,stdout)!=out.len||fflush(stdout)!=0){rc=1;fail("Export output failed; do not use partial bytes.");}
    }else if(!output(stdout,out.json)){rc=1;osfail();}
done:
    json_decref(body);mail_out_free(&out);mail_raw_free(&raw);
    if(rc==1){
        json_t *err=json_pack("{s:s,s:s}","error",error_msg?error_msg:MAIL_ERROR,"transport",MAIL_TRANSPORT);
        if(!output(stderr,err))fputs("{\"error\":\"Local mail error.\",\"transport\":\"mail-draft-import\"}\n",stderr);
        json_decref(err);
    }
    return rc;
}
