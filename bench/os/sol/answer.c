int64_t pick(int64_t m,int64_t s,int64_t a,int64_t b){
    for(int i=0;i<4;i++){
        int bit=1<<((s+i)&3);
        if(m&bit)return bit;
    }
    return 0;
}
int64_t pages(int64_t u,int64_t o,int64_t b,int64_t f){
    if(b!=1&&b!=2&&b!=4&&b!=8)return o;
    return f==1?o&~b:o|(b&~u);
}
int64_t recover(int64_t a,int64_t b,int64_t x,int64_t y){
    if(!(b&32768))return a&32768?a:0;
    if(!(a&32768))return b;
    int d=((b>>8)-(a>>8))&127;
    return d>0&&d<64?b:a;
}
int64_t packet(int64_t k,int64_t s,int64_t d,int64_t c){
    return k>=1&&k<=3&&c==(k^s^d)?256*k+d:0;
}
int64_t cas(int64_t p,int64_t k,int64_t o,int64_t n){
    if(k!=0&&k!=1)return p;
    int s=8*k;
    return ((p>>s)&255)==o?(p&~(255LL<<s))|(n<<s):p;
}
int64_t upgrade(int64_t l,int64_t n,int64_t o,int64_t c){
    return n>l&&o==7&&c<100?n:l;
}
