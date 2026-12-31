"""Image-plane ball observations. No ground projection or predicted output.

Proposals come from the local sports-ball model and compact moving regions on
a fixed camera. A frame difference alone is not a ball. Look both ways in
time, check local contrast and scale, then require an unambiguous path.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import math
from statistics import median

from src import analytics_ball_appearance as appearance
from src import analytics_ball_stationary as stationary
from src import analytics_football_sampling as football
from src.analytics_geometry import CameraGuard
from src.analytics_store import BALL_HZ


@dataclass(frozen=True)
class Candidate:
    x: float
    y: float
    size: float
    score: float
    color: tuple
    method: str
    box: tuple
    blur_axis: tuple | None = None
    motion_match: bool = False  # Distinguish model + motion from model + appearance.


def _proposal(image, box, score, method):
    h, w = image.shape[:2]
    l, top, r, bottom = box
    x, y = (l+r)*w*.5, (top+bottom)*h*.5
    size = ((r-l)*w + (bottom-top)*h)*.5
    inset = max(1, round(.24*size))
    u, v = round(x), round(y)
    patch = image[max(0,v-inset):v+inset, max(0,u-inset):u+inset]
    color = tuple(float(n) for n in patch.mean(axis=(0,1)))
    return Candidate(x, y, size, score, color, method, tuple(box))


def _motion(before, image, after, people, sport, *, contacts=None):
    """Intersect changes around the current frame, not trails in the background."""
    import cv2
    import numpy as np

    h, w = image.shape[:2]
    diff = cv2.min(cv2.absdiff(image, before), cv2.absdiff(image, after))
    change = cv2.cvtColor(diff,cv2.COLOR_BGR2GRAY)
    mask = cv2.threshold(change,21,255,cv2.THRESH_BINARY)[1]
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3,3), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    boxes = [(l*w,t*h,r*w,b*h) for p in people if p["score"] >= .36
             for l,t,r,b in [p["box"]] if (b-t)*h >= max(9,.035*h)]
    scale = median(b-t for l,t,r,b in boxes) if boxes else None
    # Loose size gates relative to visible bodies. A distant ball can be only
    # a few pixels across. No fixed screen region or court colour is assumed.
    lo, hi = {"football":(.004,.055), "volleyball":(.006,.085),
              "basketball":(.008,.10)}[sport]
    minimum = max(3, min(w,h)*lo, .048*scale if scale else 0)
    maximum = min(min(w,h)*hi, max(12,.32*scale) if scale else 1e6)
    found = []
    # Retry only a rejected silhouette, once. Recovered parts must
    # pass the same scale, contrast, body and temporal checks.
    original = len(contours)
    queue = list(contours) if contacts is not None else contours
    for index,contour in enumerate(queue):
        x, y, dx, dy = cv2.boundingRect(contour)
        size = (dx+dy)*.5
        # A fast shot may smear along its direction of travel. A streak must
        # also agree with measured movement, checked later in _near().
        aspect = min(dx,dy)/max(dx,dy)
        blurred = size <= .045*min(w,h) and .35 <= aspect < .61
        if not minimum <= size <= maximum or (aspect < .61 and not blurred):
            continue
        if x<=0 or y<=0 or x+dx>=w or y+dy>=h:
            continue
        area = cv2.contourArea(contour)
        perimeter = cv2.arcLength(contour, True)
        roundness = 4*math.pi*area / max(1, perimeter**2)
        if area < .38*(dx-1)*(dy-1) or roundness < (.49 if blurred else .54):
            if contacts is not None and index<original and min(dx,dy)>=3:
                queue.extend(football.split_merged(change,x,y,dx,dy))
            continue
        cx, cy = x+dx/2, y+dy/2
        # Heads, hands and shoes move too. An overlapping model observation
        # can still support the ball where pure motion would be ambiguous.
        covered = any(l-.08*(r-l)<=cx<=r+.08*(r-l) and
                      t-.04*(b-t)<=cy<=b+.04*(b-t) for l,t,r,b in boxes)
        # Defer bright motion at the margin of a coarse player box.
        # A limb or boot must never start a trajectory on its own.
        if covered and (contacts is None or any(
                min(cx-l,r-cx,cy-t,b-cy)>1.3*size for l,t,r,b in boxes)):
            continue
        point = _proposal(image, (x/w,y/h,(x+dx)/w,(y+dy)/h), 0, "motion")
        # Compare the centre to a ring outside the candidate. Partial arcs
        # on a moving edge have similar colour on at least one side.
        ring = []
        for sx, sy in _RING:
            u, v = int(cx+sx*size), int(cy+sy*size)
            if 0 <= u < w and 0 <= v < h:
                ring.append(image[v,u])
        if len(ring) < 10:
            continue
        contrast = np.max(np.abs(np.asarray(ring) - point.color), axis=1)
        separation = float(np.mean(contrast >= 26))
        if separation < .72 or contrast.mean() < 35:
            continue
        blue, green, red = point.color
        warm = red > blue+20 and red > green+12
        bright = max(point.color) > 145
        if blurred and (not (bright or (sport=="basketball" and warm))
                        or separation < .86 or contrast.mean() < 55):
            continue
        if sport == "basketball" and not (warm or bright):
            continue
        grade = (.36*min(1, roundness/.9) + .22*min(dx,dy)/max(dx,dy)
                 + .24*separation + .18*min(1, float(contrast.mean())/85))
        axis = None
        if blurred:
            moments = cv2.moments(contour)
            angle = .5*math.atan2(2*moments["mu11"],moments["mu20"]-moments["mu02"])
            axis = (math.cos(angle), math.sin(angle))
        candidate = Candidate(cx,cy,size,grade,point.color,"motion",point.box,axis)
        if not covered:
            found.append(candidate)
        elif bright and grade>=.72:
            contacts.append(candidate)
    return sorted(found, key=lambda p: -p.score)[:12]


_RING = [(math.cos(i*math.pi/8)*.81, math.sin(i*math.pi/8)*.81) for i in range(16)]


def _combine(image, models, motion, people):
    """Retain the measured box. Never average two possible ball positions."""
    candidates = list(motion)
    for item in models:
        p = _proposal(image, item["box"], item["score"], "model")
        if p.size < 2:
            continue
        match = next((a for a in candidates if a.method == "motion" and
                      math.hypot(a.x-p.x,a.y-p.y) < .55*max(a.size,p.size)), None)
        if match:
            candidates.remove(match)
            p = replace(match,method="hybrid",motion_match=True)
        elif p.score < .35:
            h,w = image.shape[:2]
            if any(l*w<=p.x<=r*w and t*h<=p.y<=b*h
                   for obj in people for l,t,r,b in [obj["box"]]):
                continue
        candidates.append(p)
    return candidates


def _with_appearance(candidates, regions):
    """Fuse duplicate evidence once. Never let an appearance match move a detection."""
    if not regions:
        return candidates
    result = list(candidates)
    for p in regions:
        match = next((i for i,q in enumerate(result)
                      if math.hypot(q.x-p.x,q.y-p.y) < .55*max(q.size,p.size)), None)
        if match is None:
            result.append(p)
        elif result[match].method=="model" and result[match].score>=.22:
            result[match] = Candidate(p.x,p.y,p.size,p.score,p.color,"hybrid",p.box)
    return result


def _near(a,b,dt,sport):
    size = (a.size+b.size)*.5
    if not 0 < dt <= .22 or max(a.size,b.size) > min(a.size,b.size)*1.7:
        return False
    dx,dy = b.x-a.x,b.y-a.y
    distance = math.hypot(dx,dy)
    for axis in (a.blur_axis, b.blur_axis):
        if axis and (distance < .65*size or abs(dx*axis[0]+dy*axis[1]) < .8*distance):
            return False
    # Speed in ball diameters per second, allowing for perspective and blur.
    speed = {"basketball":95, "volleyball":165, "football":190}[sport]
    return (distance <= size*(1.15+dt*speed)
            and max(abs(u-v) for u,v in zip(a.color,b.color)) <= 88)


def _triple(a,b,c,dt,next_dt):
    size = (a.size+b.size+c.size)/3
    ratio = next_dt / dt
    dx, dy = c.x-b.x-(b.x-a.x)*ratio, c.y-b.y-(b.y-a.y)*ratio
    error = math.hypot(dx,dy)
    travel = math.hypot(c.x-a.x,c.y-a.y)
    if error > size*(.64+32*next_dt**2) + .13*travel:
        return False
    return travel >= .22*size or (min(a.score,b.score,c.score) >= .55 and
                                  all(p.method != "motion" for p in (a,b,c)))


# The detector, motion and appearance passes contribute at most 12+12+8
# proposals per frame. Allow even a fully connected first pair, but don't
# enumerate an exponential number of histories in a crowd of lookalikes.
_MAX_WINDOWS = 32 * 32


def _extend_windows(paths, previous, candidates, prior, dt, sport, burst):
    """Keep all equally long histories for each final pair of measurements."""
    windows = {}
    count = 0
    for b in previous:
        incoming = paths.get(b, {})
        for c in candidates:
            if not _near(b,c,dt,sport):
                continue
            prefixes = []
            longest = 0
            # All prefixes ending in (a,b) have the same length and share
            # this kinematic test. Their scores and methods may still differ.
            for a, histories in incoming.items():
                length = len(histories[0])
                if length < longest:
                    continue
                # At a rate transition, check the motion in reverse as well.
                if (burst and prior>2*dt and all(p.method=="motion" for p in (a,b,c))
                        and not _triple(c,b,a,dt,prior)):
                    continue
                if not _triple(a,b,c,prior,dt):
                    continue
                if length > longest:
                    longest = length
                    prefixes.clear()
                prefixes.extend(histories)
            count += max(1, len(prefixes))
            if count > _MAX_WINDOWS:
                # Never privilege whichever branch was enumerated first.
                return None
            windows.setdefault(c, {})[b] = [(*p,c) for p in prefixes] if prefixes else [(b,c)]
    return windows


def _supported(path, sport, prior, dt):
    """Evaluate each fork independently before adding votes for its boxes."""
    if len(path)==2:
        return all(p.method=="model" and p.score>=.55 for p in path)
    if all(p.method=="model" for p in path):
        return max(p.score for p in path)>=.35
    if any(p.method in ("model","hybrid") for p in path):
        return True
    if len(path)==3:
        # Only three samples may see a fast contact. Require long, aligned
        # steps plus either bright highlights or motion-aligned streaks.
        streaks = sum(p.blur_axis is not None for p in path)
        if streaks < 2 and (sport!="football" or min(max(p.color) for p in path)<165):
            return False
        a,b,c = path
        if (min(math.hypot(a.x-b.x,a.y-b.y), math.hypot(c.x-b.x,c.y-b.y)) < 3*b.size
                or math.hypot(c.x-b.x-(b.x-a.x)*dt/prior, c.y-b.y-(b.y-a.y)*dt/prior) > b.size):
            return False
    minimum = .75 if all(p.blur_axis for p in path) else .81
    if sum(p.score for p in path)/len(path) < minimum:
        return False
    # A ball against the body can move slowly. Still reject static lookalikes.
    travel = .48 if all(p.method=="appearance" for p in path) else 1.65
    return math.hypot(path[-1].x-path[0].x, path[-1].y-path[0].y) >= travel*path[-1].size


def _evidence(rows, sport, *, burst=False):
    """Only vote for measurements that belong to a consistent short window."""
    votes = [set() for _ in rows]
    edges = [set() for _ in rows]
    paths = {}
    for i, (t, candidates) in enumerate(rows):
        if not i:
            continue
        if paths is None:
            # The previous sample was too ambiguous. Start afresh here.
            paths = {}
            continue
        prev_t, previous = rows[i-1]
        dt = t-prev_t
        prior = prev_t-rows[i-2][0] if i >= 2 else 0.
        paths = _extend_windows(paths, previous, candidates, prior, dt, sport, burst)
        if paths is None:
            continue
        for incoming in paths.values():
            for b, alternatives in incoming.items():
                # After voting, only the last four observations can enter the
                # next window. Collapse identical suffixes once, not at a fork.
                if len(alternatives[0]) == 5:
                    incoming[b] = list(dict.fromkeys(p[-4:] for p in alternatives))
                for path in alternatives:
                    if not _supported(path, sport, prior, dt):
                        continue
                    for n, p in enumerate(reversed(path)):
                        votes[i-n].add(p)
                        if n:
                            edges[i-n+1].add((p,path[-n]))
    return votes,edges


def _occlusion_support(rows, sport, votes, edges):
    """Validate two measured pairs around a brief occlusion, never across it.

    A catch or block can split four useful frames into two runs of two.
    Both pairs must be unique and consistent on the actual sample clock.
    Add only the edges *within* each pair. No gap is filled or connected.
    """
    for i in range(2,len(rows)-2):
        if rows[i][1]:
            continue
        j = i+1
        if not rows[j][1]:
            j += 1
        if j+1>=len(rows) or rows[j][0]-rows[i-1][0] > .21:
            continue
        indices = (i-2,i-1,j,j+1)
        if any(len(rows[k][1]) != 1 for k in indices):
            continue
        a,b,c,d = (rows[k][1][0] for k in indices)
        if min(p.score for p in (a,b,c,d))<.82 or any(p.method=="model" for p in (a,b,c,d)):
            continue
        dt,gap,after = (rows[y][0]-rows[x][0] for x,y in zip(indices,indices[1:]))
        if not (_near(a,b,dt,sport) and _near(b,c,gap,sport) and _near(c,d,after,sport)):
            continue
        if not (_triple(a,b,c,dt,gap) and _triple(b,c,d,gap,after)):
            continue
        # Two almost stationary glints or a suddenly reversed path do not
        # provide enough evidence to rescue a short fragment.
        if (math.hypot(d.x-a.x,d.y-a.y)<2*max(b.size,c.size) or
                (b.x-a.x)*(d.x-c.x)+(b.y-a.y)*(d.y-c.y)<=0):
            continue
        for k,p in zip(indices,(a,b,c,d)):
            votes[k].add(p)
        edges[i-1].add((a,b))
        edges[j+1].add((c,d))


def _release_matches(rows,highlights,k,lead,a,b,dt,after,adjacent=()):
    """Check a newly visible ball touching a foot one frame before flight.

    A player box can overlap a newly released ball. Use only a measured
    patch that was absent in the preceding frame, with a consistent
    size, colour and direction derived from three full flight observations.
    """
    if (k<=0 or after>.06 or dt>.06 or rows[k][0]-rows[k-1][0]>.06
            or math.hypot(b.x-a.x,b.y-a.y)<1.3*b.size
            or any(q.method!="motion" and not q.motion_match for q in (lead,a,b))):
        return []
    def bright(i):
        # A coarse player mask can miss the boot by a few pixels. Apply
        # the same strict release test on both sides of its edge.
        points = list(highlights[i])
        if adjacent:
            points.extend(p for p in adjacent[i] if p.score>=.72 and max(p.color)>145)
        return points

    matches = []
    previous = bright(k-1)
    for p in bright(k):
        if (not .6<=p.size/b.size<=1.25 or not _near(b,p,after,"football")
                or max(abs(u-v) for u,v in zip(b.color,p.color))>40
                or any(math.hypot(q.x-p.x,q.y-p.y)<p.size for q in previous)):
            continue
        error = math.hypot(p.x-b.x-(b.x-a.x)*after/dt,p.y-b.y-(b.y-a.y)*after/dt)
        if error<=.4*b.size:
            matches.append(p)
    return matches


def _end_matches(points,a,b,dt,after,sport):
    """Find measured peaks near the end of a run, never return a prediction."""
    matches = []
    for p in points:
        if (p.score<.78 or p.method=="model" or not _near(b,p,after,sport)
                or not .70<=p.size/b.size<=1.35
                or max(abs(v-w) for v,w in zip(b.color,p.color))>48):
            continue
        offset = math.hypot(p.x-b.x-(b.x-a.x)*after/dt,p.y-b.y-(b.y-a.y)*after/dt)
        if offset<=.56*b.size:
            matches.append(p)
    return matches


def _verify_ends(rows, sport, votes, edges, release=(), adjacent=()):
    """Recheck measured peaks just outside an established run.

    At 30 Hz a slow apex may travel too little for a fresh motion-only
    sequence. A single missed proposal may also leave a short fragment.
    Use three trusted points to check nearby *observations* in either
    direction. Never chain beyond this short search or cross a dispute.
    """
    additions = [set() for _ in rows]
    def connected(i,j,a,b):
        return ((a,b) if i<j else (b,a)) in edges[max(i,j)]

    for step in (1,-1):
        for end in range(len(rows)):
            start = end-2*step
            if not (0<=start<len(rows) and 0<=end+step<len(rows)) or votes[end+step]:
                continue
            i,j = end-step,end
            if any(len(votes[k])!=1 for k in (start,i,j)):
                continue
            lead,a,b = (next(iter(votes[k])) for k in (start,i,j))
            if not (connected(start,i,lead,a) and connected(i,j,a,b)):
                continue
            if math.hypot(b.x-lead.x,b.y-lead.y)<.24*b.size:
                continue
            for distance in (1,2,3):
                k = end+step*distance
                if not 0<=k<len(rows) or votes[k] or abs(rows[k][0]-rows[end][0])>.14:
                    break
                dt = abs(rows[j][0]-rows[i][0])
                after = abs(rows[k][0]-rows[j][0])
                matches = _end_matches(rows[k][1],a,b,dt,after,sport)
                # A long comparison window can merge a fast ball with the
                # boot or keeper. Adjacent-frame evidence is only eligible
                # at the immediate edge of an independently observed run.
                if (not matches and adjacent and step==1 and distance==1 and dt<=.06 and after<=.06
                        and math.hypot(b.x-a.x,b.y-a.y)>=1.3*b.size
                        and all(q.method=="motion" or q.motion_match for q in (lead,a,b))):
                    matches = _end_matches(adjacent[k],a,b,dt,after,sport)
                    if len(matches)==1:
                        additions[k].add(matches[0])
                        edges[k].add((b,matches[0]))
                        break
                if not matches and release and step==-1 and distance==1:
                    matches = _release_matches(rows,release,k,lead,a,b,dt,after,adjacent)
                    if len(matches)==1:
                        additions[k].add(matches[0])
                        edges[j].add((matches[0],b))
                        break
                if not matches and abs(k-j)==1:
                    continue
                if len(matches)!=1:
                    break
                p, = matches
                additions[k].add(p)
                if k-j==step:
                    edges[max(j,k)].add((b,p) if step>0 else (p,b))
                i,j,a,b = j,k,b,p
    for current,new in zip(votes,additions):
        current.update(new)


def associate(rows, sport, model_times=(), *, still=(), profile=None, patches=(), contacts=(), adjacent=()):
    """Never connect through a missing frame, incompatible ID or disputed ball."""
    votes,edges = _evidence(rows,sport,burst=bool(contacts))
    _occlusion_support(rows,sport,votes,edges)
    # Sparse detector observations may have no motion proposal between them
    # (e.g. a held ball). Recheck them on their own clock without filling gaps.
    indices = [i for i,(t,_) in enumerate(rows) if t in model_times]
    if indices and len(indices)<len(rows):
        native = [(rows[i][0],[p for p in rows[i][1] if p.method in ("model","hybrid")]) for i in indices]
        native_votes, native_edges = _evidence(native,sport)
        for j,(i,v) in enumerate(zip(indices,native_votes)):
            votes[i].update(v)
            if j and i==indices[j-1]+1:
                edges[i].update(native_edges[j])
    _verify_ends(rows,sport,votes,edges,contacts,adjacent)
    if still:
        # A motion vote surrounded by incompatible alternatives has no
        # surviving path. Do not let this lone glint displace a still ball.
        for i,group in enumerate(votes):
            if len(group)!=1:
                continue
            p, = group
            if p.method!="motion":
                continue
            left = i>0 and len(votes[i-1])==1 and (next(iter(votes[i-1])),p) in edges[i]
            right = i+1<len(rows) and len(votes[i+1])==1 and (p,next(iter(votes[i+1]))) in edges[i+1]
            if not left and not right:
                group.clear()
        stationary.support(rows,still,votes,edges)
    if profile and patches:
        appearance.support_fragments(rows,profile,patches,votes,edges)
    chosen = [next(iter(v)) if len(v)==1 else None for v in votes]
    result = []
    identity = 0
    previous = None
    for i, ((t,_),p) in enumerate(zip(rows,chosen)):
        row = {"t":t}
        if p is not None:
            if previous is None or (previous,p) not in edges[i]:
                identity += 1
                if identity>1:
                    row["breakBefore"] = True
            row.update(box=[round(float(n), 6) for n in p.box], score=round(p.score,5),
                       method=p.method, trackId="B"+str(identity))
            previous = p
        else:
            previous = None
        result.append(row)
    return result


def observe(frames, raw, sport, preset, progress):
    """Read one extra sampling pass without running the person model twice."""
    guard = CameraGuard()
    samples = raw["samples"]
    by_time = {s["t"]:s["ball"] for s in samples}
    candidates = []
    profile = None
    checks = []
    patches = []
    still = []
    contacts = []
    adjacent = []
    burst = football.enabled(sport,preset)
    check_release = burst or (sport=="football" and preset=="high")
    # Compare two sampling intervals either side if possible. A slowly moving
    # ball can overlap most of its own silhouette one interval away.
    window = []
    radius = max(1, round(BALL_HZ[preset]/10))
    index = 0
    stop = raw["stop"]
    checked = -1.

    def guarded():
        # A small pan can move all the landmarks without a large change in
        # average brightness. Inspect the source clock before subsampling.
        # On an early cut the selector must still flush its pre-cut queue.
        nonlocal stop, checked
        for t,image in frames:
            stamp = round(t,3) if burst else t
            if stop and stamp>=stop["t"]:
                break
            reason = guard.update(image)
            if reason:
                stop = dict(t=stamp,reason=reason)
                break
            checked = stamp
            yield t,image

    def consume(i):
        nonlocal index
        t, image = window[i]
        # Do not borrow a player mask from a later, unchecked camera view.
        while (index+1<len(samples) and samples[index+1]["t"]<=checked
               and abs(samples[index+1]["t"]-t) < abs(samples[index]["t"]-t)):
            index += 1
        people = samples[index]["player"] if abs(samples[index]["t"]-t) <= 1/BALL_HZ[preset]+.04 else []
        moving = []
        if check_release:
            contacts.append([])
            if not burst:
                adjacent.append([])
        if 0<i<len(window)-1:
            before = window[max(i-radius,0)][1]
            after = window[min(i+radius,len(window)-1)][1]
            dense = check_release and max(t-window[i-1][0],window[i+1][0]-t)<=.06
            moving = _motion(before,image,after,people,sport,contacts=contacts[-1] if dense and burst else None)
            if dense and not burst:
                adjacent[-1] = _motion(window[i-1][1],image,window[i+1][1],people,sport,
                                       contacts=contacts[-1])
        candidates.append((t, _combine(image,by_time.get(t,()),moving,people)))
        if sport=="football":
            still.append([_proposal(image,box,.81 if clear else .58,"stationary")
                          for clear,box in stationary.regions(image,people)])
        if profile:
            nearby = samples[index]["ball"] if abs(samples[index]["t"]-t) <= .10 else ()
            checks.append([_proposal(image,box,score,"appearance")
                           for score,box in appearance.regions(image,profile,people,nearby)])
            patches.append([_proposal(image,box,.42,"partial")
                            for box in appearance.fragments(image,profile,people,nearby)])

    stream = guarded()
    if burst:
        stream = football.select(stream,stop,first_sample=samples[0])
    for t,image in stream:
        if not window:
            profile = appearance.learn(samples,image.shape[1],image.shape[0])
        window.append((t,image))
        if len(window)>radius:
            consume(len(window)-1-radius)
        if len(window)==2*radius+1:
            window.pop(0)
        progress(t)
    if not window:
        raise ValueError("未读取到追踪球所需的画面。")
    for i in range(max(0,len(window)-radius),len(window)):
        consume(i)
    # If the faster pass discovered an earlier cut, the profile might have
    # seen evidence from a different shot. Discard the entire appearance cue.
    if profile and stop == raw["stop"]:
        candidates = [(t,_with_appearance(points,extra))
                      for (t,points),extra in zip(candidates,checks)]
    else:
        profile = None
    return associate(candidates,sport,by_time,still=still,profile=profile,patches=patches,
                     contacts=contacts,adjacent=adjacent), stop
