"""Independent random drift, with short-lived local pointer attraction."""
import math
import random

class Field:
    def __init__(self,count=210,rng=None):
        self.rng=rng or random.Random()
        self.points=[[self.rng.random(),self.rng.random(),self.rng.uniform(-.0008,.0008),self.rng.uniform(-.0008,.0008),self.rng.uniform(1,2.3)] for _ in range(count)]
        self.pointer=None;self.moved=-100
    def move(self,x,y,now):
        if self.pointer!=(x,y):self.moved=now
        self.pointer=(x,y)
    def step(self,width,height,now):
        result=[]
        for p in self.points:
            x,y,vx,vy,r=p
            vx=vx*.985+self.rng.uniform(-.00016,.00016)
            vy=vy*.985+self.rng.uniform(-.00016,.00016)
            if self.pointer and now-self.moved<1.2:
                dx,dy=self.pointer[0]-x*width,self.pointer[1]-y*height
                distance=math.hypot(dx,dy)
                if 14<distance<200:
                    force=.11*(1-distance/200)
                    vx+=dx/max(distance,1)*force/max(width,1)
                    vy+=dy/max(distance,1)*force/max(height,1)
            vx=max(-.0018,min(.0018,vx));vy=max(-.0018,min(.0018,vy))
            x=(x+vx)%1;y=(y+vy)%1
            p[:4]=[x,y,vx,vy];result.append((x*width,y*height,r))
        return result
