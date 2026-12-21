func pick(mask,start,a,b int64) int64 {
 for i:=int64(0);i<4;i++ {
  if v:=mask&(1<<((start+i)&3));v!=0{return v}
 }
 return 0
}
func pages(used,own,bit,free int64) int64 {
 switch bit {case 1,2,4,8:
  if free==1{return own&^bit}
  if used&bit==0{return own|bit}
 }
 return own
}
func recover(a,b,x,y int64) int64 {
 if b<32768 {if a<32768{return 0};return a}
 if d:=((b>>8)-(a>>8))&127;a<32768 || d>0&&d<64{return b}
 return a
}
func packet(kind,seq,data,check int64) int64 {
 if kind>=1&&kind<=3&&check==kind^seq^data{return 256*kind+data}
 return 0
}
func cas(pair,key,old,new int64) int64 {
 if key==0||key==1 {
  s:=8*key
  if pair>>s&255==old{return pair^((old^new)<<s)}
 }
 return pair
}
func upgrade(live,next,ok,cost int64) int64 {
 if next>live&&ok==7&&cost<100{return next}
 return live
}
