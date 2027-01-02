/* Native C selected-Sent RFC subset. In the same private C translation
 * unit as preparation and storage. Shared bounded wire/text primitives; no transport.
 * Only explicit bounded stdin bytes are read; the original buffer stays
 * immutable for its source digest. No raw mail or diagnostics persisted. */
enum { MAIL_RAW_LIMIT=256*1024, MAIL_HEADER_LIMIT=16*1024,
       MAIL_LINE_LIMIT=998, MAIL_LINES=128, MAIL_FIELDS=64 };
struct mail_raw {unsigned char *data;size_t len;};
struct mail_span {const unsigned char *p;size_t n;};
struct mail_header {struct mail_span name;size_t offset;};
struct mail_headers {
    struct mail_header fields[MAIL_FIELDS];
    size_t count,used;
    char values[MAIL_HEADER_LIMIT+MAIL_FIELDS+1];
    struct mail_span body;
};
static void mail_raw_free(struct mail_raw *r){free(r->data);memset(r,0,sizeof *r);}
static bool mail_raw_read(struct mail_raw *r){
    r->data=malloc(MAIL_RAW_LIMIT+1U);if(!r->data)return osfail();
    while(r->len<=MAIL_RAW_LIMIT){
        ssize_t got=read(STDIN_FILENO,r->data+r->len,MAIL_RAW_LIMIT+1U-r->len);
        if(got<0&&errno==EINTR)continue;
        if(got<0)return osfail();
        if(!got)break;
        r->len+=(size_t)got;
    }
    return r->len&&r->len<=MAIL_RAW_LIMIT?true:mail_fail();
}
static bool mail_wire(const struct mail_raw *r,unsigned char **out,size_t *len){
    *out=NULL;*len=0;
    if(!r||!r->data||!r->len||r->len>MAIL_RAW_LIMIT)return mail_fail();
    unsigned char *p=malloc(r->len);if(!p)return osfail();
    bool crlf=memchr(r->data,'\r',r->len)!=NULL;
    size_t j=0;
    for(size_t i=0;i<r->len;i++){
        unsigned char b=r->data[i];
        if(b=='\r'){
            if(i+1>=r->len||r->data[i+1]!='\n'){free(p);return mail_fail();}
            p[j++]='\n';i++;
        }else if(crlf&&b=='\n'){free(p);return mail_fail();}
        else p[j++]=b;
    }
    *out=p;*len=j;return true;
}
static bool mail_span_ci(struct mail_span value,const char *s){
    size_t n=strlen(s);
    if(value.n!=n)return false;
    for(size_t i=0;i<n;i++)if(mail_lower(value.p[i])!=mail_lower((unsigned char)s[i]))return false;
    return true;
}
static bool mail_span_prefix_ci(struct mail_span value,const char *prefix){
    size_t n=strlen(prefix);
    if(value.n<n)return false;
    struct mail_span part={value.p,n};return mail_span_ci(part,prefix);
}
static struct mail_span mail_span_string(const char *s){
    return (struct mail_span){(const unsigned char *)s,strlen(s)};
}
static struct mail_span mail_trim(struct mail_span s){
    while(s.n&&(s.p[0]==' '||s.p[0]=='\t')){s.p++;s.n--;}
    while(s.n&&(s.p[s.n-1]==' '||s.p[s.n-1]=='\t'))s.n--;
    return s;
}
/* Bounded per-message arena. Field names borrow spans in normalized wire;
 * field values are copied and NUL terminated in the arena. A fold replaces
 * only the last value's terminator and appends the complete physical line,
 * retaining whitespace. No header pointer lives beyond the containing wire. */
static bool mail_header_append(struct mail_headers *h,struct mail_span value,bool fold){
    if(fold){if(!h->used||!h->count)return mail_fail();h->used--;}
    if(h->used>=sizeof h->values||value.n>=sizeof h->values-h->used)return mail_fail();
    memcpy(h->values+h->used,value.p,value.n);h->used+=value.n;
    h->values[h->used++]='\0';return true;
}
static bool mail_headers_parse(const unsigned char *wire,size_t n,struct mail_headers *h){
    if(n<3)return mail_fail();
    size_t end=0;
    // At most 16 KiB of header; still require actual separator and nonempty header.
    while(end+1<n&&end<=MAIL_HEADER_LIMIT&&!(wire[end]=='\n'&&wire[end+1]=='\n'))end++;
    if(!end||end>MAIL_HEADER_LIMIT||end+1>=n)return mail_fail();
    h->body=(struct mail_span){wire+end+2,n-end-2};
    size_t pos=0,lines=0;
    while(pos<end){
        size_t stop=pos;while(stop<end&&wire[stop]!='\n')stop++;
        size_t width=stop-pos;
        if(++lines>MAIL_LINES||!width||width>MAIL_LINE_LIMIT)return mail_fail();
        struct mail_span line={wire+pos,width};
        for(size_t i=0;i<width;i++){
            unsigned char c=line.p[i];if(c>=127U||(c<32U&&c!='\t'))return mail_fail();
        }
        if(line.p[0]==' '||line.p[0]=='\t'){
            if(!mail_header_append(h,line,true))return false;
        }else{
            const unsigned char *colon=memchr(line.p,':',line.n);
            if(!colon||colon==line.p||h->count==MAIL_FIELDS)return mail_fail();
            size_t name_len=(size_t)(colon-line.p);
            for(size_t i=0;i<name_len;i++)if(!mail_ascii_alnum(line.p[i])&&line.p[i]!='-')return mail_fail();
            h->fields[h->count++]=(struct mail_header){{line.p,name_len},h->used};
            struct mail_span value={colon+1,line.n-name_len-1};
            while(value.n&&(value.p[0]==' '||value.p[0]=='\t')){value.p++;value.n--;}
            if(!mail_header_append(h,value,false))return false;
        }
        pos=stop+1;
    }
    return h->count?true:mail_fail();
}
static bool mail_header_get(const struct mail_headers *h,const char *key,bool required,const char **out){
    *out=NULL;
    for(size_t i=0;i<h->count;i++)if(mail_span_ci(h->fields[i].name,key)){
        if(*out)return mail_fail(); /* controlled singleton */
        *out=h->values+h->fields[i].offset;
    }
    return *out||!required?true:mail_fail();
}
static bool mail_header_has(const struct mail_headers *h,const char *key){
    for(size_t i=0;i<h->count;i++)if(mail_span_ci(h->fields[i].name,key))return true;
    return false;
}
static bool mail_address(const char *s,char out[MAIL_ADDRESS]){
    if(!s)return false;
    struct mail_span field=mail_trim(mail_span_string(s));
    const unsigned char *lt=memchr(field.p,'<',field.n);
    struct mail_span addr=field;
    if(lt){
        size_t name=(size_t)(lt-field.p);
        for(size_t i=0;i<name;i++){
            unsigned char c=field.p[i];
            if(!mail_ascii_alnum(c)&&c!=' '&&c!='_'&&c!='-')return false;
        }
        if(field.n<=name+2||field.p[field.n-1]!='>')return false;
        addr=(struct mail_span){lt+1,field.n-name-2};
    }
    if(!addr.n||addr.n>=MAIL_ADDRESS)return false;
    char bounded[MAIL_ADDRESS];
    memcpy(bounded,addr.p,addr.n);bounded[addr.n]='\0';
    return mail_mailbox(bounded,out);
}
static bool mail_header_address(const struct mail_headers *h,const char *key,
                                const char *expect,bool required){
    const char *value=NULL;char canonical_address[MAIL_ADDRESS];
    if(!mail_header_get(h,key,required,&value))return false;
    if(!value)return true;
    return mail_address(value,canonical_address)&&!strcmp(canonical_address,expect)?true:mail_fail();
}
static bool mail_charset(const struct mail_headers *h,const char *kind,bool *ascii,const char **cte){
    const char *version=NULL,*content=NULL;
    if(mail_header_has(h,"content-disposition")||mail_header_has(h,"content-id")||
       mail_header_has(h,"content-location")||
       !mail_header_get(h,"mime-version",false,&version)||(version&&strcmp(version,"1.0"))||
       !mail_header_get(h,"content-type",false,&content)||
       !mail_header_get(h,"content-transfer-encoding",false,cte))return mail_fail();
    *ascii=true;
    if(!*cte)*cte="7bit";
    if(!content)return !strcmp(kind,"text/plain")?true:mail_fail();
    struct mail_span type=mail_span_string(content);
    const unsigned char *semi=memchr(type.p,';',type.n);
    if(!semi)return mail_span_ci(mail_trim(type),kind)?true:mail_fail();
    size_t type_len=(size_t)(semi-type.p);
    struct mail_span type_part={type.p,type_len},param={semi+1,type.n-type_len-1};
    if(!mail_span_ci(mail_trim(type_part),kind)||memchr(param.p,';',param.n))return mail_fail();
    const unsigned char *eq=memchr(param.p,'=',param.n);
    if(!eq)return mail_fail();
    size_t key_len=(size_t)(eq-param.p);
    struct mail_span key={param.p,key_len},value={eq+1,param.n-key_len-1};
    if(!mail_span_ci(mail_trim(key),"charset"))return mail_fail();
    value=mail_trim(value);
    if(value.n&&value.p[0]=='"'){
        if(value.n<2||value.p[value.n-1]!='"')return mail_fail();
        value.p++;value.n-=2;
    }
    if(mail_span_ci(value,"utf-8"))*ascii=false;
    else if(!mail_span_ci(value,"us-ascii"))return mail_fail();
    return true;
}
static bool mail_b64_char(unsigned char b){
    return mail_ascii_alnum(b)||b=='+'||b=='/';
}
static bool mail_decode_b64(struct mail_span input,unsigned char **out,size_t *len){
    *out=NULL;*len=0;
    unsigned char *compact=malloc(input.n+1U),*decoded=NULL,*encoded=NULL;
    size_t n=0;bool ok=false;
    if(!compact){osfail();goto done;}
    for(size_t i=0;i<input.n;i++)if(input.p[i]!='\n')compact[n++]=input.p[i];
    if(!n||n%4U){mail_fail();goto done;}
    size_t pad=compact[n-1]=='='?1U:0U;
    if(pad&&compact[n-2]=='=')pad++;
    for(size_t i=0;i<n-pad;i++)if(!mail_b64_char(compact[i])){mail_fail();goto done;}
    size_t cap=3U*(n/4U),actual=cap-pad;
    if(!actual||actual>LIMIT){mail_fail();goto done;}
    decoded=malloc(cap);encoded=malloc(n+1U);
    if(!decoded||!encoded){osfail();goto done;}
    int got=EVP_DecodeBlock(decoded,compact,(int)n);
    if(got<0||(size_t)got!=cap||EVP_EncodeBlock(encoded,decoded,(int)actual)!=(int)n||
       memcmp(encoded,compact,n)){mail_fail();goto done;}
    *out=decoded;*len=actual;decoded=NULL;ok=true;
done: free(compact);free(decoded);free(encoded);return ok;
}
static int mail_qp_nibble(unsigned char b){
    return b>='0'&&b<='9'?b-'0':b>='A'&&b<='F'?b-'A'+10:-1;
}
static bool mail_decode_qp(struct mail_span input,unsigned char **out,size_t *len){
    *out=NULL;*len=0;
    unsigned char *decoded=malloc(LIMIT);if(!decoded)return osfail();
    size_t n=0;
    for(size_t i=0;i<input.n;){
        unsigned char c=input.p[i++];
        if(c>=128U){free(decoded);return mail_fail();}
        if(c=='='){
            if(i<input.n&&input.p[i]=='\n'){i++;continue;}
            if(input.n-i<2){free(decoded);return mail_fail();}
            int a=mail_qp_nibble(input.p[i]),b=mail_qp_nibble(input.p[i+1]);
            if(a<0||b<0){free(decoded);return mail_fail();}
            c=(unsigned char)(16*a+b);i+=2;
        }
        if(n==LIMIT){free(decoded);return mail_fail();}
        decoded[n++]=c;
    }
    *out=decoded;*len=n;return true;
}
static json_t *mail_decode_plain_body(const struct mail_headers *h){
    bool ascii=false;const char *cte=NULL;
    if(!mail_charset(h,"text/plain",&ascii,&cte))return NULL;
    struct mail_span encoding=mail_span_string(cte),input=h->body;
    unsigned char *owned=NULL;const unsigned char *data=input.p;size_t n=input.n;
    json_t *v=NULL;
    if(mail_span_ci(encoding,"base64")){
        if(!mail_decode_b64(input,&owned,&n))goto done;
        data=owned;
    }else if(mail_span_ci(encoding,"quoted-printable")){
        if(!mail_decode_qp(input,&owned,&n))goto done;
        data=owned;
    }else if(mail_span_ci(encoding,"7bit"))ascii=true;
    else if(!mail_span_ci(encoding,"8bit")){mail_fail();goto done;}
    if(!n||n>LIMIT){mail_fail();goto done;}
    if(ascii)for(size_t i=0;i<n;i++)if(data[i]>=128U){mail_fail();goto done;}
    v=json_stringn((const char *)data,n);
    if(!v||!mail_text(v)){json_decref(v);v=NULL;mail_fail();}
done: free(owned);return v;
}
/* Bytewise CRLF-to-LF equivalence, plus exactly one final LF only if
 * the already-reviewed body has none. Both inputs passed mail_text. */
static int mail_next_text(const unsigned char *s,size_t n,size_t *i){
    if(*i==n)return -1;
    unsigned char c=s[(*i)++];
    if(c=='\r'){(*i)++;return '\n';}
    return c;
}
static bool mail_same_sent_text(json_t *expected,json_t *selected){
    if(!mail_text(expected)||!mail_text(selected))return false;
    const unsigned char *a=(const unsigned char *)json_string_value(expected);
    const unsigned char *b=(const unsigned char *)json_string_value(selected);
    size_t an=json_string_length(expected),bn=json_string_length(selected),ai=0,bi=0;
    int last=-1;
    while(ai<an){
        last=mail_next_text(a,an,&ai);
        if(last!=mail_next_text(b,bn,&bi))return false;
    }
    int extra=mail_next_text(b,bn,&bi);
    return extra<0||(last!='\n'&&extra=='\n'&&bi==bn);
}
static json_t *mail_sent_record(const char *id,struct mail_state *s,const struct mail_raw *raw){
    if(!s->prepared||(s->reply&&!s->binding)){mail_fail();return NULL;}
    unsigned char *wire=NULL;size_t n=0;
    struct mail_headers *h=NULL;
    json_t *selected=NULL,*record=NULL;
    const char *subject=NULL,*mid=NULL;
    char expect[64],source[65],body_digest[65];
    bool ok=false;
    int size=snprintf(expect,sizeof expect,"Dot CLI request %s",id);
    if(size<0||(size_t)size>=sizeof expect||!mail_wire(raw,&wire,&n))goto done;
    h=calloc(1,sizeof *h);if(!h){osfail();goto done;}
    if(!mail_headers_parse(wire,n,h))goto done;
    for(size_t i=0;i<h->count;i++){
        struct mail_span name=h->fields[i].name;
        if(mail_span_ci(name,"cc")||mail_span_ci(name,"bcc")||mail_span_ci(name,"in-reply-to")||
           mail_span_ci(name,"references")||mail_span_prefix_ci(name,"resent-")){mail_fail();goto done;}
    }
    if(!mail_header_address(h,"from",s->from,true)||!mail_header_address(h,"to",s->to,true)||
       !mail_header_address(h,"sender",s->from,false)||!mail_header_address(h,"reply-to",s->from,false)||
       !mail_header_get(h,"subject",true,&subject)||strcmp(subject,expect)||
       !mail_header_get(h,"message-id",true,&mid)||!mail_bound_id(mid,s->generated)){mail_fail();goto done;}
    selected=mail_decode_plain_body(h);
    json_t *prepared=json_object_get(s->prepared,"body");
    if(!selected||!mail_same_sent_text(prepared,selected)||
       !mail_hash(raw->data,raw->len,NULL,source)||!hash_body(prepared,NULL,body_digest)){mail_fail();goto done;}
    record=envelope(id,"mail-sent-binding");
    if(!record||!set_str(record,"request_digest",s->digest)||!set_str(record,"message_id",mid)||
       !set_str(record,"source_digest",source)||!set_str(record,"body_digest",body_digest))goto done;
    ok=true;
done:
    json_decref(selected);free(h);free(wire);
    if(!ok){json_decref(record);record=NULL;if(!error_msg)mail_fail();}
    return record;
}
static json_t *mail_sent_preview(const char *id,struct mail_state *s,json_t *candidate){
    char subject[64];int n=snprintf(subject,sizeof subject,"Dot CLI request %s",id);
    json_t *v=mail_base("selected_sent_preview");
    if(!v||n<0||(size_t)n>=sizeof subject||!set_str(v,"id",id)||!set_str(v,"request_digest",s->digest)||
       !set_str(v,"from",s->from)||!set_str(v,"to",s->to)||!set_str(v,"subject",subject)||
       !mail_copy(v,"message_id",candidate,"message_id")||!mail_copy(v,"source_digest",candidate,"source_digest")||
       !mail_copy(v,"body_digest",candidate,"body_digest")||!mail_copy(v,"preview",s->prepared,"body")){
        json_decref(v);return NULL;
    }
    return v;
}
