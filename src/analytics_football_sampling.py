"""Local, bounded high-rate windows for the low-preset football pass.

The cheap luminance test schedules measurements. It cannot report a ball.
The detector, shot boundary and ambiguity rules still apply to every result.
"""
from __future__ import annotations

from collections import deque
import math

from src.analytics_store import BALL_HZ

BURST_HZ = BALL_HZ["high"]


def enabled(sport, preset):
    return sport == "football" and preset == "low"


def _flashes(before, gray):
    """Find compact, newly bright regions. No full-frame colour segmentation."""
    import cv2

    h,w = gray.shape
    mask = cv2.threshold(cv2.subtract(gray,before),42,255,cv2.THRESH_BINARY)[1]
    contours,_ = cv2.findContours(mask,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
    spots = []
    for c in contours:
        x,y,dx,dy = cv2.boundingRect(c)
        if (min(dx,dy)<max(3,.40*max(dx,dy)) or max(dx,dy)>.075*min(h,w)
                or cv2.contourArea(c)<.44*(dx-1)*(dy-1)):
            continue
        size = (dx+dy)/2
        u,v = x+dx//2,y+dy//2
        r = int(size*1.12)
        if not (r<=u<w-r and r<=v<h-r):
            continue
        peak = int(gray[v,u])
        if peak<146 or peak-int(before[v,u])<44:
            continue
        ring = (int(gray[v-r,u]),int(gray[v+r,u]),int(gray[v,u-r]),int(gray[v,u+r]))
        if max(ring)>peak-27:
            continue
        # Tiny edges from socks and boots can form many unrelated pairs.
        # Require an isolated core, allowing for streaks on fast contacts.
        if size>=4:
            spots.append((u,v,size,peak,max(ring)-min(ring)))
        if len(spots)>16:
            return []
    return spots


def select(frames,stop,*,first_sample=None):
    """Select measurements from the frames already cleared by CameraGuard."""
    windows = _Windows(first_sample)
    for t,image in frames:
        if stop and round(t,3)>=stop["t"]:
            break
        yield from windows.push(t,image)
    yield from windows.drain()


class _Windows:
    """Use source timestamps for both the 6 Hz baseline and short bursts."""

    def __init__(self,first_sample):
        self.queue = deque()
        self.previous = None
        self.first_sample = first_sample
        self.previous_time = None
        self.spots = []
        self.until = -1.
        self.next_base = 0.

    def push(self,t,image):
        import cv2
        gray = cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
        base = t+.0005 >= self.next_base
        if base:
            hz = BALL_HZ["low"]
            self.next_base = (math.floor((t+.0005)*hz)+1)/hz
        # Include the beginning of the clip, where a stationary ball can
        # be visible for only a fraction of a second before the kick.
        if self.previous is None:
            from src.analytics_ball_stationary import regions
            first = self.first_sample
            people = first["player"] if first and first["t"]==round(t,3) else ()
            if any(clear for clear,_ in regions(image,people)):
                self.until = t+.27
        else:
            dt = t-self.previous_time
            spots = _flashes(self.previous,gray)
            # A distinct highlight on a uniform background can be the
            # first frame of an exposed, stationary ball. For busy scenes
            # require two flashes with plausible travel and similar scale.
            if dt<=1/BALL_HZ["low"] and _exposed(gray,self.spots,spots,dt):
                self.until = t+.29
            elif not base and t>self.until:
                # A ball can disappear without reappearing. Keep the first
                # dark frame after a clear highlight to end the visible run.
                base = any(peak>=205 and spread<=20 and size>=4.5
                           for _,_,size,peak,spread in _flashes(gray,self.previous))
            self.spots = spots
        self.previous,self.previous_time = gray,t
        self.queue.append((t,image,base))
        yield from self.drain(t-.16)

    def drain(self,through=math.inf):
        # Delay by at most a few frames, so the trigger also covers the
        # approach. Never synthesize intermediate frames or duplicate PTS.
        while self.queue and self.queue[0][0]<=through:
            t,image,base = self.queue.popleft()
            if base or t<=self.until:
                yield round(t,3),image


def _exposed(gray,previous,current,dt):
    for x,y,size,peak,spread in previous:
        if spread<=20 and size>=4.5 and peak>=205 and abs(int(gray[y,x])-peak)<28:
            return True
        for u,v,s,z,r in current:
            if (min(spread,r)<=35 and max(spread,r)<=60
                    and .60<=size/s<=1.65 and abs(peak-z)<54
                    and 1.2*s<=math.hypot(x-u,y-v)<=(1.15+190*dt)*(size+s)/2):
                return True
    return False


def split_merged(change,x,y,w,h):
    """Separate a bright core joined to a weak edge by mask closing."""
    import cv2
    import numpy as np

    roi = change[y-1:y+h+1,x-1:x+w+1]
    mask = cv2.threshold(roi,32,255,cv2.THRESH_BINARY)[1]
    mask = cv2.morphologyEx(mask,cv2.MORPH_CLOSE,np.ones((3,3),np.uint8),
                            borderType=cv2.BORDER_CONSTANT,borderValue=0)
    parts,_ = cv2.findContours(mask,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE,offset=(x-1,y-1))
    return parts
