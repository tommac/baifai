fn pick(mask:i64,start:i64,_:i64,_:i64)->i64{
    for i in 0..4{
        let bit=1<<((start+i)%4);
        if mask&bit!=0{return bit}
    }
    0
}
fn pages(used:i64,own:i64,bit:i64,free:i64)->i64{
    if !matches!(bit,1|2|4|8){own}
    else if free==1{own&!bit}
    else{own|(bit&!used)}
}
fn recover(a:i64,b:i64,_:i64,_:i64)->i64{
    if b<32768{return if a<32768{0}else{a}}
    if a<32768||(1..64).contains(&(((b>>8)-(a>>8))&127)){b}else{a}
}
fn packet(kind:i64,seq:i64,data:i64,check:i64)->i64{
    if (1..=3).contains(&kind)&&check==(kind^seq^data){256*kind+data}else{0}
}
fn cas(pair:i64,key:i64,old:i64,new:i64)->i64{
    if key>1{return pair}
    let s=8*key;
    if (pair>>s)&255==old{pair^((old^new)<<s)}else{pair}
}
fn upgrade(live:i64,next:i64,ok:i64,cost:i64)->i64{
    if next>live&&ok==7&&cost<100{next}else{live}
}
