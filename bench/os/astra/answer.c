int64_t pick(int64_t mask,int64_t start,int64_t a,int64_t b){
 for(int i=0;i<4;i++){int bit=1<<((start+i)&3);if(mask&bit)return bit;}return 0;
}
int64_t pages(int64_t used,int64_t own,int64_t bit,int64_t free){
 if(bit!=1&&bit!=2&&bit!=4&&bit!=8)return own;
 return free==1?own&~bit:own|(bit&~used);
}
int64_t recover(int64_t a,int64_t b,int64_t x,int64_t y){
 if(!(a&32768))return b&32768?b:0;
 int d=((b>>8)+128-(a>>8))%128;
 return (b&32768)&&d>0&&d<64?b:a;
}
int64_t packet(int64_t kind,int64_t seq,int64_t data,int64_t check){
 return kind>=1&&kind<=3&&check==(kind^seq^data)?256*kind+data:0;
}
int64_t cas(int64_t pair,int64_t key,int64_t old,int64_t new){
 if(key!=0&&key!=1)return pair;
 int s=8*key;
 return ((pair>>s)&255)==old?pair^((old^new)<<s):pair;
}
int64_t upgrade(int64_t live,int64_t next,int64_t ok,int64_t cost){
 return next>live&&ok==7&&cost<100?next:live;
}
