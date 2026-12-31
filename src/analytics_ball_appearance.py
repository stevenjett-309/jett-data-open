"""Verify ball-shaped regions against measured colour and scale in one shot.

No frame is retained. A profile is a search cue, not a detection. In particular
the position of a person, a previous ball or a predicted path is never output.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from statistics import median


@dataclass(frozen=True)
class Profile:
    color: tuple
    diameter: float
    distinctive: bool


def learn(samples, width, height):
    """Require repeat model observations before searching near players.

    One vote per time. Ignore ambiguous frames and isolated high scores.
    For a neutral/white ball restrict the search to recent detector boxes.
    """
    votes = []
    for frame in samples:
        boxes = [p for p in frame["ball"] if p["score"] >= .22 and "tone" in p]
        if len(boxes) != 1:
            continue
        p, = boxes
        l,t,r,b = p["box"]
        w,h = (r-l)*width,(b-t)*height
        if min(w,h) < 4 or min(w,h) < .60*max(w,h) or max(w,h) > .16*min(width,height):
            continue
        votes.append((frame["t"],p["score"],p["tone"],(w+h)/2,
                      ((l+r)*width/2,(t+b)*height/2)))
    if len(votes)<2:
        return None
    # Bound work on a long clip. Use the strongest observations to find
    # one consensus colour instead of blending two different objects.
    def consistent(p,q):
        return (max(abs(a-b) for a,b in zip(p[2],q[2])) <= 30
                and max(p[3],q[3]) <= 1.5*min(p[3],q[3]))
    anchors = sorted(votes,key=lambda p:-p[1])[:12]
    group = max(([q for q in votes if consistent(p,q)] for p in anchors),key=len)
    def adjacent(a,b):
        dt = b[0]-a[0]
        return (0 < dt <= .36 and max(a[1],b[1])>=.30 and consistent(a,b)
                and math.dist(a[4],b[4]) <= min(a[3],b[3])*(1+160*dt))
    if len(group)*2 <= len(votes) or not any(adjacent(a,b) for a,b in zip(group,group[1:])):
        return None
    tone = tuple(round(median(channel)) for channel in zip(*(p[2] for p in group)))
    return Profile(tone,median(p[3] for p in group),max(tone)-min(tone)>=42 and len(group)>=3)


def regions(image, profile, people, nearby):
    """Find a measured contour even if the ball barely moves against a shirt."""
    import cv2
    import numpy as np

    h,w = image.shape[:2]
    size = profile.diameter
    anchors = [((l+r)*w/2,(t+b)*h/2) for obj in nearby if obj["score"] >= .22
               for l,t,r,b in [obj["box"]]]
    if not profile.distinctive and not anchors:
        return []
    players = [(l*w,t*h,r*w,b*h) for p in people if p["score"]>=.36
               for l,t,r,b in [p["box"]] if (b-t)*h >= 3*size]
    if not anchors and not players:
        return []
    # A white ball cannot be distinguished from lines, shoes and white kits
    # by hue alone. Only inspect a small neighbourhood of a measured box.
    if profile.distinctive:
        crops = [(0,0,w,h)]
    else:
        r = 2.5*size
        crops = [(max(0,int(x-r)),max(0,int(y-r)),min(w,int(x+r)),min(h,int(y+r)))
                 for x,y in anchors[:3]]
    delta = 24 if profile.distinctive else 23
    lo = tuple(max(0,n-delta) for n in profile.color)
    hi = tuple(min(255,n+delta) for n in profile.color)
    kernel = np.ones((3,3),np.uint8)
    # Remove thin connections to fingers, sleeves or field lines. Check the
    # original mask below so the operation itself cannot manufacture a ball.
    width = 2*min(8,round(size*.23))+1
    opening = cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(width,width))
    found = []
    for x0,y0,x1,y1 in crops:
        mask = cv2.inRange(image[y0:y1,x0:x1],lo,hi)
        original = mask
        if size>=10:
            mask = cv2.morphologyEx(mask,cv2.MORPH_CLOSE,kernel)
            mask = cv2.morphologyEx(mask,cv2.MORPH_OPEN,opening)
        outlines,_ = cv2.findContours(mask,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
        for outline in outlines:
            x,y,dx,dy = cv2.boundingRect(outline)
            diameter = (dx+dy)/2
            if not .65*size <= diameter <= 1.45*size or min(dx,dy) < .68*max(dx,dy):
                continue
            if not (0 < x < x1-x0-dx and 0 < y < y1-y0-dy):
                continue
            u,v = x0+x+dx/2,y0+y+dy/2
            near = any(math.hypot(u-a,v-b) <= 1.15*size for a,b in anchors)
            if not near and (not profile.distinctive or not any(
                a-.85*(c-a) <= u <= c+.85*(c-a) and t+.16*(b-t) <= v <= b+.25*size
                for a,t,c,b in players
            )):
                continue
            area = cv2.contourArea(outline)
            roundness = 4*math.pi*area/max(1,cv2.arcLength(outline,True)**2)
            if roundness < .62 or not .56 <= area/max(1,(dx-1)*(dy-1)) <= .94:
                continue
            # The centre must be filled. A hoop, logo or hollow patch is
            # poor evidence even when its outer silhouette is circular.
            core = original[y+dy//4:y+dy-dy//4,x+dx//4:x+dx-dx//4]
            if cv2.countNonZero(core)<.74*core.size:
                continue
            separated = 0
            for sx,sy in _RING:
                a,b = int(x+dx/2+sx*diameter),int(y+dy/2+sy*diameter)
                if 0<=a<x1-x0 and 0<=b<y1-y0 and not original[b,a]:
                    separated += 1
            if separated < 12:
                continue
            score = .5*min(1,roundness/.9)+.3*min(dx,dy)/max(dx,dy)+.2*min(diameter/size,size/diameter)
            if score >= .8:
                found.append((score,((x0+x)/w,(y0+y)/h,(x0+x+dx)/w,(y0+y+dy)/h)))
    return sorted(found,reverse=True)[:8]


_RING = [(math.cos(i*math.pi/8)*.68,math.sin(i*math.pi/8)*.68) for i in range(16)]


def fragments(image,profile,people,nearby):
    """Small patches near players. These are not ball centres or full boxes."""
    import cv2
    import numpy as np

    h,w = image.shape[:2]
    size = profile.diameter
    if size<8:
        return []
    players = [(l*w,t*h,r*w,b*h) for obj in people if obj["score"]>=.36
               for l,t,r,b in [obj["box"]] if (b-t)*h>=3*size]
    anchors = [((l+r)*w/2,(t+b)*h/2) for obj in nearby if obj["score"]>=.3
               for l,t,r,b in [obj["box"]]]
    if not players or (not profile.distinctive and not anchors):
        return []
    # A narrower colour band than for complete, round silhouettes. Opening
    # removes fine connections but never expands the observed colour mask.
    lo = tuple(max(0,n-18) for n in profile.color)
    hi = tuple(min(255,n+18) for n in profile.color)
    mask = cv2.inRange(image,lo,hi)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(3,3))
    mask = cv2.morphologyEx(mask,cv2.MORPH_OPEN,kernel)
    contours,_ = cv2.findContours(mask,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
    found = []
    for c in contours:
        x,y,dx,dy = cv2.boundingRect(c)
        if not (.35*size<=max(dx,dy)<=1.32*size and min(dx,dy)>=max(3,.23*size)):
            continue
        area = cv2.contourArea(c)
        if not max(.055*size**2,.30*dx*dy)<=area<=.86*size**2:
            continue
        u,v = x+dx/2,y+dy/2
        if not any(l-size<=u<=r+size and t<=v<=b+size for l,t,r,b in players):
            continue
        if not profile.distinctive and not any(math.hypot(u-a,v-b)<size for a,b in anchors):
            continue
        found.append((x/w,y/h,(x+dx)/w,(y+dy)/h))
    return found if len(found)<=24 else []


def support_fragments(rows,profile,patches,votes,edges):
    """Recheck both sides of a break using only original full observations.

    A short direction estimate limits the search, never the output. No patch
    can seed another search. Never report a forecast or a disputed patch.
    """
    size = profile.diameter
    additions = [set() for _ in rows]
    for step in (1,-1):
        for end,current in enumerate(votes):
            prev = end-step
            if (not 0<=prev<len(rows) or not 0<=end+step<len(rows)
                    or votes[end+step] or len(current)!=1 or len(votes[prev])!=1):
                continue
            a, = votes[prev]
            b, = current
            if ((a,b) if step>0 else (b,a)) not in edges[max(prev,end)]:
                continue
            if any(p.method=="stationary" or not .60*size<=p.size<=1.45*size or
                   max(abs(u-v) for u,v in zip(p.color,profile.color))>40 for p in (a,b)):
                continue
            dt = rows[end][0]-rows[prev][0]
            vx,vy = (b.x-a.x)/dt,(b.y-a.y)/dt
            # Fragments are for catches and near-body occlusion. Fast
            # streaks require the separate motion evidence check.
            if math.hypot(vx,vy)>36*size:
                continue
            found = {}
            last = end
            for offset in range(1,10):
                j = end+step*offset
                if not 0<=j<len(rows) or votes[j]:
                    break
                elapsed = rows[j][0]-rows[end][0]
                if abs(elapsed)>.305 or (offset>1 and abs(rows[j][0]-rows[last][0])>.115):
                    break
                matches = [p for p in patches[j] if
                           math.hypot(p.x-b.x-vx*elapsed,p.y-b.y-vy*elapsed)
                           <=size*(.56+1.35*abs(elapsed)+6*elapsed**2)]
                if len(matches)>1:
                    break
                if matches:
                    found[j] = matches[0]
                    last = j
            # Behind an empty interval require a second coherent patch.
            # They cannot make an edge back to the previous observation.
            for j,p in found.items():
                if abs(j-end)==1 or any(
                        k in found and math.hypot(p.x-found[k].x-vx*(rows[j][0]-rows[k][0]),
                                                  p.y-found[k].y-vy*(rows[j][0]-rows[k][0]))<.55*size
                        for k in (j-1,j+1)):
                    additions[j].add(p)

    for i,extra in enumerate(additions):
        if len(extra)!=1:
            continue
        p, = extra
        votes[i].add(p)
        if i and len(votes[i-1])==1:
            previous, = votes[i-1]
            if (previous.method=="partial" and rows[i][0]-rows[i-1][0]<=.18
                    and math.hypot(previous.x-p.x,previous.y-p.y)<=1.5*size):
                edges[i].add((previous,p))
