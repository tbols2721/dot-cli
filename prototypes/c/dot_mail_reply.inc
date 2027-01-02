/* Strict selected-reply parser, private to the C CLI translation unit.
 * Bounded, immutable original raw bytes; normalized wire owns all spans.
 * No mailbox, network, HTML interpretation or independent identity trust. */
static bool mail_kind(const struct mail_headers *h,const char *expected){
    const char *value=NULL;
    if(!mail_header_get(h,"content-type",false,&value))return false;
    if(!value)return !strcmp(expected,"text/plain");
    struct mail_span type=mail_span_string(value);
    const unsigned char *end=memchr(type.p,';',type.n);
    if(end)type.n=(size_t)(end-type.p);
    return mail_span_ci(mail_trim(type),expected);
}
static bool mail_boundary(const struct mail_headers *h,struct mail_span *boundary){
    const char *version=NULL,*content=NULL,*cte=NULL;
    if(mail_header_has(h,"content-disposition")||mail_header_has(h,"content-id")||
       mail_header_has(h,"content-location")||
       !mail_header_get(h,"mime-version",false,&version)||(version&&strcmp(version,"1.0"))||
       !mail_header_get(h,"content-transfer-encoding",false,&cte)||
       (cte&&!mail_span_ci(mail_span_string(cte),"7bit"))||
       !mail_header_get(h,"content-type",true,&content))return mail_fail();
    struct mail_span type=mail_span_string(content);
    const unsigned char *semi=memchr(type.p,';',type.n);
    if(!semi)return mail_fail();
    size_t width=(size_t)(semi-type.p);
    if(!mail_span_ci(mail_trim((struct mail_span){type.p,width}),"multipart/alternative"))return mail_fail();
    struct mail_span param={semi+1,type.n-width-1};
    if(memchr(param.p,';',param.n))return mail_fail();
    const unsigned char *eq=memchr(param.p,'=',param.n);
    if(!eq)return mail_fail();
    size_t key_len=(size_t)(eq-param.p);
    if(!mail_span_ci(mail_trim((struct mail_span){param.p,key_len}),"boundary"))return mail_fail();
    struct mail_span value=mail_trim((struct mail_span){eq+1,param.n-key_len-1});
    bool quoted=value.n&&value.p[0]=='"';
    if(quoted){
        if(value.n<2||value.p[value.n-1]!='"')return mail_fail();
        value.p++;value.n-=2;
    }
    if(!value.n||value.n>70U)return mail_fail();
    for(size_t i=0;i<value.n;i++){
        unsigned char c=value.p[i];
        if(!mail_ascii_alnum(c)&&!strchr("'()+_,./:=?-",c))return mail_fail();
        if(!quoted&&(c==39U||strchr("()<>@,;:\\\"/[]?=",c)))return mail_fail();
    }
    *boundary=value;return true;
}
static bool mail_delimiter(struct mail_span line,struct mail_span boundary,bool closing){
    size_t expected=boundary.n+(closing?4U:2U);
    return line.n==expected&&line.p[0]=='-'&&line.p[1]=='-'&&
        !memcmp(line.p+2,boundary.p,boundary.n)&&
        (!closing||(line.p[expected-2]=='-'&&line.p[expected-1]=='-'));
}
/* One bounded scan; two borrowed part ranges, no recursion, no copies,
 * no unbounded vector. Remove only the newline directly before each
 * boundary, preserving all other leading/trailing text bytes. */
static bool mail_alternatives(struct mail_span body,struct mail_span boundary,struct mail_span parts[2]){
    size_t pos=0,start=0,count=0;bool active=false,closed=false;
    while(pos<body.n){
        size_t stop=pos;
        while(stop<body.n&&body.p[stop]!='\n')stop++;
        struct mail_span line={body.p+pos,stop-pos};
        bool ending=mail_delimiter(line,boundary,true),opening=mail_delimiter(line,boundary,false);
        if(ending||opening){
            if(closed)return mail_fail();
            if(active){
                if(count==2||pos<=start||body.p[pos-1]!='\n')return mail_fail();
                parts[count++]=(struct mail_span){body.p+start,pos-start-1};
            }
            if(ending){closed=true;active=false;}
            else{
                if(count==2||stop==body.n)return mail_fail();
                active=true;start=stop+1;
            }
        }else if(!active){
            for(size_t i=0;i<line.n;i++)if(line.p[i]!=' '&&line.p[i]!='\t')return mail_fail();
        }
        pos=stop+(stop<body.n?1U:0U);
    }
    return closed&&count==2?true:mail_fail();
}
static json_t *mail_reply_body(const struct mail_headers *h){
    if(mail_kind(h,"text/plain"))return mail_decode_plain_body(h);
    struct mail_span boundary={0},parts[2]={{0}};
    if(!mail_boundary(h,&boundary)||!mail_alternatives(h->body,boundary,parts))return NULL;
    struct mail_headers *item=calloc(1,sizeof *item);
    if(!item){osfail();return NULL;}
    json_t *plain=NULL;bool html=false,ok=false;
    for(size_t p=0;p<2;p++){
        memset(item,0,sizeof *item);
        if(!mail_headers_parse(parts[p].p,parts[p].n,item))goto done;
        for(size_t k=0;k<item->count;k++){
            struct mail_span name=item->fields[k].name;
            if(!mail_span_ci(name,"content-type")&&!mail_span_ci(name,"mime-version")&&
               !mail_span_ci(name,"content-transfer-encoding")){mail_fail();goto done;}
        }
        if(mail_kind(item,"text/plain")&&!plain){
            plain=mail_decode_plain_body(item);
            if(!plain)goto done;
        }else if(mail_kind(item,"text/html")&&!html){
            bool ascii=false;const char *cte=NULL;
            if(!mail_charset(item,"text/html",&ascii,&cte))goto done;
            struct mail_span encoding=mail_span_string(cte);
            if(!mail_span_ci(encoding,"7bit")&&!mail_span_ci(encoding,"8bit")&&
               !mail_span_ci(encoding,"base64")&&!mail_span_ci(encoding,"quoted-printable")){mail_fail();goto done;}
            /* Only raw forbidden C0/DEL bytes refused; no claim about
             * encoded HTML validity. Never decode/interpret/store HTML. */
            for(size_t i=0;i<item->body.n;i++){
                unsigned char c=item->body.p[i];
                if((c<32U&&c!='\t'&&c!='\n')||c==127U){mail_fail();goto done;}
            }
            html=true;
        }else{mail_fail();goto done;}
    }
    ok=html&&plain;
done:
    free(item);
    if(!ok){json_decref(plain);plain=NULL;if(!error_msg)mail_fail();}
    return plain;
}
static json_t *mail_reply_record(const char *id,struct mail_state *s,const struct mail_raw *raw){
    if(!s->prepared){mail_fail();return NULL;}
    unsigned char *wire=NULL;size_t n=0;
    struct mail_headers *h=NULL;
    json_t *selected=NULL,*record=NULL;
    const char *subject=NULL,*mid=NULL,*replyto=NULL,*references=NULL;
    char expect[64],source[65],body_digest[65];bool ok=false;
    int size=snprintf(expect,sizeof expect,"Re: Dot CLI request %s",id);
    if(size<0||(size_t)size>=sizeof expect||!mail_wire(raw,&wire,&n))goto done;
    h=calloc(1,sizeof *h);if(!h){osfail();goto done;}
    if(!mail_headers_parse(wire,n,h))goto done;
    for(size_t i=0;i<h->count;i++){
        struct mail_span name=h->fields[i].name;
        if(mail_span_ci(name,"cc")||mail_span_ci(name,"bcc")||
           mail_span_prefix_ci(name,"resent-")){mail_fail();goto done;}
    }
    if(!mail_header_address(h,"from",s->to,true)||!mail_header_address(h,"to",s->from,true)||
       !mail_header_address(h,"sender",s->to,false)||!mail_header_address(h,"reply-to",s->to,false)||
       !mail_header_get(h,"subject",true,&subject)||strcmp(subject,expect)||
       !mail_header_get(h,"in-reply-to",true,&replyto)||strcmp(replyto,s->thread)||
       !mail_header_get(h,"references",false,&references)||(references&&strcmp(references,s->thread))||
       !mail_header_get(h,"message-id",true,&mid)||!mail_bound_id(mid,s->generated)||
       !strcmp(mid,s->generated)||!strcmp(mid,s->thread)){mail_fail();goto done;}
    selected=mail_reply_body(h);
    if(!selected||!mail_hash(raw->data,raw->len,NULL,source)||!hash_body(selected,NULL,body_digest))goto done;
    record=envelope(id,"mail-reply");
    if(!record||!set_str(record,"request_digest",s->digest)||!set_str(record,"message_id",mid)||
       !set_str(record,"source_digest",source)||!set_str(record,"body_digest",body_digest)||
       json_object_set(record,"body",selected)<0||
       (s->binding&&!set_str(record,"request_message_id",s->thread)))goto done;
    ok=true;
done:
    json_decref(selected);free(h);free(wire);
    if(!ok){json_decref(record);record=NULL;if(!error_msg)mail_fail();}
    return record;
}
static json_t *mail_reply_preview(const char *id,struct mail_state *s,json_t *candidate){
    json_t *v=mail_base("selected_reply_preview");
    if(!v||!set_str(v,"id",id)||!set_str(v,"request_digest",s->digest)||
       !mail_copy(v,"source_digest",candidate,"source_digest")||
       !mail_copy(v,"body_digest",candidate,"body_digest")||
       !mail_copy(v,"reply_message_id",candidate,"message_id")||
       !set_str(v,"request_message_id",s->thread)||!mail_copy(v,"preview",candidate,"body")){
        json_decref(v);return NULL;
    }
    return v;
}
