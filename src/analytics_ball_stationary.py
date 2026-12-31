"""Still footballs on grass. Each stored box comes from its own image."""
from __future__ import annotations

import math
from statistics import median


def regions(image, people):
    """Separate pale compact highlights from pitch lines, shoes and flat spots.

    Only an isolated observation can seed a run. A shoe near an otherwise
    matching highlight can weaken it, but cannot start a run on its own.
    """
    import cv2
    import numpy as np

    h,w = image.shape[:2]
    bodies = [(l*w,t*h,r*w,b*h) for p in people if p["score"]>=.36
              for l,t,r,b in [p["box"]] if (b-t)*h>=max(9,.03*h)]
    scale = median(b-t for l,t,r,b in bodies) if bodies else None
    minimum = max(2.5,.003*min(h,w),.055*scale if scale else 0)
    maximum = min(.055*min(h,w),max(10,.25*scale) if scale else 1e6)
    gray = cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
    mask = cv2.bitwise_and(cv2.inRange(gray,193,255),
                           cv2.inRange(image,(127,155,150),(255,255,255)))
    contours,_ = cv2.findContours(mask,cv2.RETR_LIST,cv2.CHAIN_APPROX_SIMPLE)
    found = []
    # If two highlights are joined by a dimmer bridge, re-segment just
    # this small region at higher contrast. It cannot seed a run.
    parts = []
    for c in contours:
        x,y,dx,dy = cv2.boundingRect(c)
        if min(dx,dy)<3 or max(dx,dy)>2*maximum:
            continue
        if cv2.contourArea(c)<.42*(dx-1)*(dy-1):
            roi = cv2.bitwise_and(mask[y:y+dy,x:x+dx],
                                  cv2.inRange(gray[y:y+dy,x:x+dx],213,255))
            cores,_ = cv2.findContours(roi,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE,offset=(x,y))
            parts.extend((part,False) for part in cores)
        else:
            parts.append((c,True))
    for c,intact in parts:
        x,y,dx,dy = cv2.boundingRect(c)
        size = (dx+dy)/2
        if not minimum<=size<=maximum or min(dx,dy)<.60*max(dx,dy):
            continue
        area = cv2.contourArea(c)
        if area<.42*(dx-1)*(dy-1):
            continue
        u,v = x+dx/2,y+dy/2
        if min(u,w-u,v,h-v)<1.6*size:
            continue
        core = gray[y+dy//4:y+dy-dy//4,x+dx//4:x+dx-dx//4]
        peak = int(core.max())
        if peak<214 or core.mean()<201 or min(image[int(v),int(u)])<115:
            continue
        # Sample two rings. The outer one must be turf rather than a
        # grandstand, a jersey or the continuation of a painted line.
        grass = bright = 0
        for sx,sy in _RING:
            a,b = int(u+sx*size),int(v+sy*size)
            blue,green,red = map(int,image[b,a])
            grass += green>max(blue+15,red+6)
            bright += gray[b,a]>=190
        if grass<8 or bright>7:
            continue
        inside = any(l-.35*size<=u<=r+.35*size and t<=v<=b+.5*size
                     for l,t,r,b in bodies)
        by_shoes = any(l-size<=u<=r+size and abs(v-b)<max(.13*(b-t),size)
                       for l,t,r,b in bodies)
        # A flat, uniform painted disk alone is not sufficient. Look for
        # shading inside the silhouette or a shadow at the contact point.
        body = gray[y:y+dy,x:x+dx]
        shaded = np.count_nonzero((body>=193)&(body<=peak-12)) >= max(2,.10*dx*dy)
        foot = gray[y+dy:y+dy+max(1,dy//3),x:x+dx]
        shadow = int(foot.min())+24 < min(int(gray[int(v),int(u-size)]),
                                          int(gray[int(v),int(u+size)]))
        # Far-away players may be missing from the person detector. A
        # dark sock/leg directly above a white boot still breaks the turf.
        above = gray[int(v-1.55*size):int(v-.7*size),x:x+dx]
        sides = (int(gray[int(v),int(u-size)])+int(gray[int(v),int(u+size)]))/2
        clear_top = np.count_nonzero(above<sides-35)<=.10*above.size
        # A distant pale shirt above dark shorts can also look round.
        # Leave room immediately under the ball for its contact shadow.
        below = gray[int(v+.95*size):int(v+1.60*size),x:x+dx]
        clear_bottom = np.count_nonzero(below<sides-35)<=.15*below.size
        # A distant player's box can also cover free space in front of
        # them. Require almost uninterrupted grass in that case.
        strong = (intact and not by_shoes and clear_top and clear_bottom and grass>=(31 if inside else 21)
                  and bright==0 and (shaded or shadow)
                  and peak>=224 and min(dx,dy)>=max(4,.72*max(dx,dy))
                  and 4*math.pi*area>=.60*cv2.arcLength(c,True)**2)
        found.append((strong,(x/w,y/h,(x+dx)/w,(y+dy)/h)))
    # Busy scenes with many white specks are ambiguous. Do not pick one
    # by contour order.
    return found if len(found)<=16 else []


_RING = [(r*math.cos(i*math.pi/8),r*math.sin(i*math.pi/8))
         for r in (.91,1.48) for i in range(16)]


def _same(a,b):
    return (max(a.size,b.size)<=1.5*min(a.size,b.size)
            and math.hypot(a.x-b.x,a.y-b.y)<=max(1.25,.32*min(a.size,b.size))
            and max(abs(x-y) for x,y in zip(a.color,b.color))<=52)


def support(rows, observations, votes, edges):
    """Validate a stable spot over time without extrapolating any location."""
    supported = [set() for _ in rows]
    # Require a compact sequence of independent clear views. Then check
    # the same spot on BOTH sides, even when a player's feet are nearby.
    # A short absence may interrupt the evidence but never supplies a box.
    for i,points in enumerate(observations):
        for seed in points:
            if seed.score<.8:
                continue
            group = {i:seed}
            for step in (1,-1):
                prev = i
                for j in range(i+step,len(rows) if step>0 else -1,step):
                    if (abs(rows[j][0]-rows[prev][0])>.22
                            or abs(rows[j][0]-rows[i][0])>3):
                        break
                    matches = [p for p in observations[j] if _same(seed,p)]
                    if len(matches)>1:
                        break
                    if matches:
                        prev = j
                        group[j] = matches[0]
            clear = sorted(j for j,p in group.items() if p.score>=.8
                           and abs(rows[i][0]-rows[j][0])<=.5)
            if (len(clear)<3 or rows[clear[-1]][0]-rows[clear[0]][0]<.14
                    or len(group)<4 or rows[max(group)][0]-rows[min(group)][0]<.24
                    or len(group)<.8*(max(group)-min(group)+1)):
                continue
            # An object still visible while a different ball is moving is
            # likely a spare ball or a marking. Prefer the established run.
            if any(len(votes[j])==1 and not _same(p,next(iter(votes[j]))) for j,p in group.items()):
                continue
            for j,p in group.items():
                supported[j].add(p)
                # The outline can shrink to its bright core next to a boot.
                # Adjacent boxes verified against the same clear observation
                # can stay together even if their diameters differ.
                previous = group.get(j-1)
                if (previous and rows[j][0]-rows[j-1][0]<=.22 and
                        math.hypot(previous.x-p.x,previous.y-p.y)<=.40*seed.size):
                    edges[j].add((previous,p))

    for i,group in enumerate(supported):
        if len(group)!=1 or votes[i]:
            continue
        p, = group
        votes[i].add(p)
