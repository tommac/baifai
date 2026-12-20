int64_t median(int64_t a,int64_t b,int64_t c){
    if(a>b){int64_t t=a;a=b;b=t;}
    return c<a?a:c>b?b:c;
}
int64_t divide(int64_t a,int64_t b,int64_t f){
    return !b||(a==INT64_MIN&&b==-1)?f:a/b;
}
int64_t series(int64_t a,int64_t d,int64_t n){
    int64_t s=0;
    for(;n>0;--n,a+=d)s+=a<-100?-100:a>100?100:a;
    return s;
}
