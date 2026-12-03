"""Evidence-only multi-view crown recovery; never insert rows from planting geometry."""
from dataclasses import dataclass, replace
from math import hypot

from PIL import Image

from .inference import duplicate, fuse, iou
from .survey import candidates, grid, select


@dataclass(frozen=True)
class Pass:
    name: str
    tile: int
    shift: tuple = (0, 0)
    model: str = 'base'
    mirror: bool = False


PASSES = (
    Pass('base1024', 1024),
    Pass('shift1024', 1024, (410, 410)),
    Pass('small768', 768),
    Pass('small640', 640),
    Pass('large1280', 1280),
    Pass('mirror1024', 1024, mirror=True),
    Pass('multi1024', 1024, model='multi'),
    Pass('multi768', 768, model='multi'),
    Pass('multi1280', 1280, model='multi'),
)


class Mirror:
    def __init__(self, detector): self.detector=detector
    def predict(self, image, size):
        width=image.width
        for d in self.detector.predict(image.transpose(Image.Transpose.FLIP_LEFT_RIGHT),size):
            x,y,r,b=d.box
            yield replace(d,box=(width-r,y,width-x,b))


def scan_pass(raster, size, detector, spec, threshold=.10, progress=lambda *_:None):
    """Retain raw candidates so calibration never repeats model inference."""
    tiles=list(grid(*size,spec.tile,.20,spec.shift))
    values,_=candidates(raster,Mirror(detector) if spec.mirror else detector,threshold,tiles,progress,spec.tile)
    return values,tiles


def selected(raw, tiles, threshold):
    return select([d for d in raw if d.score>=threshold],tiles)


def union_passes(passes, overlap=.55, center_ratio=.24):
    """A pass has independent view IDs; preserve same-pass neighboring crowns."""
    return fuse([replace(d,view=i) for i,items in enumerate(passes) for d in items],overlap,center_ratio)


def rescue(anchors, alternatives, *, support_score, solo_score, minimum=2, overlap=.50, center_ratio=.27):
    """Keep base detections; add actual detector candidates with independent support.

    Additional candidates are sorted by confidence, then matched in each other
    pass. A duplicate of a retained object is not a new tree. No trees are
    created from an assumed plantation grid or mask texture alone.
    """
    kept=[replace(d,view=0) for d in anchors]
    proposals=[(i,replace(d,view=i)) for i,items in enumerate(alternatives,1) for d in items if d.score>=support_score]
    cells={}
    occupied={}
    def at(d):
        x,y=d.center
        return int(x//128),int(y//128)
    for i,d in proposals:
        cells.setdefault(at(d),[]).append((i,d))
    def mark(d):
        x,y,r,b=d.box
        for i in range(int(x//128),int(r//128)+1):
            for j in range(int(y//128),int(b//128)+1):occupied.setdefault((i,j),[]).append(d)
    def neighbors(d):
        x,y,r,b=d.box;seen=set()
        for i in range(int(x//128),int(r//128)+1):
            for j in range(int(y//128),int(b//128)+1):
                for k in occupied.get((i,j),()):
                    if id(k) not in seen:seen.add(id(k));yield replace(k,view=-1)
    for d in kept:mark(d)
    for i,d in sorted(proposals,key=lambda pair:(-pair[1].score,pair[0],pair[1].box)):
        # Cross-pass candidate matching, class-agnostic: health class may vary.
        if any(duplicate(d,k,overlap,center_ratio) for k in neighbors(d)):continue
        cell=at(d);supported={i}
        for x in range(cell[0]-2,cell[0]+3):
            for y in range(cell[1]-2,cell[1]+3):
                for j,other in cells.get((x,y),()):
                    if j not in supported and duplicate(d,other,overlap,center_ratio):supported.add(j)
        if d.score>=solo_score or len(supported)>=minimum:kept.append(d);mark(d)
    return kept
