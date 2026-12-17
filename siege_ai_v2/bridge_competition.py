"""Compare both ends of a proposed anonymous bridge with nearby alternatives."""
from math import hypot


def mismatch(left,right,i,j):
    # Compare velocity on each observed flank with displacement across the gap.
    span=j-i
    def error(a,b,k,step):
        c,d=k+2*step,k+step
        n=2 if c in a else 1
        z=c if n==2 else d
        origin=a[k]
        return hypot(*((y-x+(p-x)*span/n)*s for x,y,p,s in zip(origin,b,a[z],(105/194,68/106))))
    return (error(left,right[j],i,-1)+error(right,left[i],j,1))/2


def wins(left,right,i,j,starts,ends,margin=.75):
    value=mismatch(left,right,i,j)
    for a in starts:
        if a is left or i-1 not in a:continue
        if mismatch(a,right,i,j)<=value+margin:return False
    for b in ends:
        if b is right or j+1 not in b:continue
        if mismatch(left,b,i,j)<=value+margin:return False
    return True
