func median(a,b,c int64)int64{return min(max(a,b),max(min(a,b),c))}
func divide(a,b,f int64)int64{if b==0||a==-1<<63&&b==-1{return f};return a/b}
func series(a,d,n int64)(s int64){for ;n>0;n--{s+=max(-100,min(100,a));a+=d};return}
