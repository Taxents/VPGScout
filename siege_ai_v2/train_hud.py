"""Learn the joint indicator and plus template on the labelled ACG sequence only."""
def train_template():
    from .ball_data import read,frames
    from .ball_bench import stored
    import cv2,numpy as np
    a=read('contact-trial/baseline.json')['ball']
    from .ball_hud import TEMPLATE_PATH
    train=[3446,3459,3461,3533,3547,3548,3549,3550,3551,3552,3553,3556,3557,3581]
    crops={}
    for j,im in frames(2,[i-2880 for i in train]):
        i=j+2880
        x,y=a[i][:2]
        f=cv2.resize(stored(im),(960,540),interpolation=cv2.INTER_AREA)
        crops[i]=cv2.cvtColor(f[y-8:y+9,x-16:x+9],cv2.COLOR_BGR2GRAY).astype(np.float32)

    def align(t,c):
        _,_,_,(x,y)=cv2.minMaxLoc(cv2.matchTemplate(c,t,cv2.TM_CCOEFF_NORMED))
        return c[y:y+11,x:x+19]

    t=np.zeros((11,19),np.float32)
    cv2.fillConvexPoly(t,np.array([[1,2],[9,2],[5,9]],np.int32),-.56)
    cv2.fillConvexPoly(t,np.array([[3,3],[7,3],[5,7]],np.int32),1.)
    cv2.line(t,(11,5),(15,5),1.,1)
    cv2.line(t,(13,3),(13,7),1.,1)
    t=cv2.GaussianBlur(t,(5,5),.74)
    for _ in range(3):
        t=np.mean([align(t,crops[i]) for i in train],axis=0)
    np.save(TEMPLATE_PATH,t,allow_pickle=False)


if __name__=='__main__':train_template()
