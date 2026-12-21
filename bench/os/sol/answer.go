func pick(mask,start,a,b int64) int64 {
	for i:=start;i<start+4;i++ {
		v:=int64(1)<<(i&3)
		if mask&v!=0 { return v }
	}
	return 0
}

func pages(used,own,bit,free int64) int64 {
	switch bit {
	case 1,2,4,8:
		if free==1 { return own&^bit }
		return own|(bit&^used)
	}
	return own
}

func recover(a,b,x,y int64) int64 {
	if b&32768==0 { return a&-(a>>15) }
	if a&32768==0 { return b }
	d:=((b>>8)-(a>>8))&127
	if d>0&&d<64 { return b }
	return a
}

func packet(kind,seq,data,check int64) int64 {
	if kind>=1&&kind<=3&&check==kind^seq^data { return 256*kind+data }
	return 0
}

func cas(pair,key,old,new int64) int64 {
	if key==0||key==1 {
		s:=8*key
		if (pair>>s)&255==old { return (pair&^(255<<s))|(new<<s) }
	}
	return pair
}

func upgrade(live,next,ok,cost int64) int64 {
	if next>live&&ok==7&&cost<100 { return next }
	return live
}
