def median(a,b,c):return sorted((a,b,c))[1]
def divide(a,b,f):return f if not b or a==-2**63 and b==-1 else -(-a//b) if a^b<0 else a//b
def series(a,d,n):return sum(max(-100,min(100,a+i*d)) for i in range(n))
