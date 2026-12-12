"""侧栏麦穗。用贝塞尔曲线勾出叶片与麦粒，按目标尺寸抗锯齿。"""
from math import hypot, sin, pi
from random import Random

from PIL import Image, ImageChops, ImageDraw


def wheat(width, height):
    rng = Random(117)
    scale = min(5, max(3, round(width / 100)))
    paper = Image.new("RGBA", (270 * scale, 316 * scale))
    draw = ImageDraw.Draw(paper)
    umber, copper, gold, light, gleam = "#87451b", "#bd6f26", "#eaa143", "#ffd176", "#ffebac"

    def curve(a, b, c, d, n=40):
        return [(u**3*a[0] + 3*u*u*t*b[0] + 3*u*t*t*c[0] + t**3*d[0],
                 u**3*a[1] + 3*u*u*t*b[1] + 3*u*t*t*c[1] + t**3*d[1])
                for i in range(n+1) for t in (i/n,) for u in (1-t,)]

    def pen(points, weight, ink, taper=0.0):
        left, right = [], []
        last = len(points)-1
        for i, (x, y) in enumerate(points):
            x0, y0 = points[max(0, i-1)]
            x1, y1 = points[min(last, i+1)]
            dx, dy = x1-x0, y1-y0
            r = weight * (.5 - taper*i/last) * rng.uniform(.92, 1.07) / (hypot(dx, dy) or 1)
            left.append((round((x-dy*r)*scale), round((y+dx*r)*scale)))
            right.append((round((x+dy*r)*scale), round((y-dx*r)*scale)))
        draw.polygon(left + right[::-1], fill=ink)

    def bowed(start, end, bend, n=16):
        x,y = start
        dx,dy = end[0]-x, end[1]-y
        k = bend / hypot(dx,dy)
        return curve(start, (x+dx*.33-dy*k,y+dy*.33+dx*k),
                     (x+dx*.72-dy*k,y+dy*.72+dx*k), end, n)

    def stem(points, weight):
        pen(points, weight, copper, .25)
        pen([(x-.4,y-.25) for x,y in points], weight*.56, light, .28)

    def blade(points, w, grain=False, ribbed=False):
        # 两侧宽度沿弧长变化。麦粒饱满，草叶靠近梢部逐渐收尖。
        n = len(points)-1
        ribs = []
        for i, (x,y) in enumerate(points):
            a,b = points[max(0,i-1)], points[min(n,i+1)]
            dx,dy = b[0]-a[0],b[1]-a[1]
            t = i/n
            radius = w*.5 * sin(t*pi)**(.73 if grain else 1.05)
            r = radius * (1.18-.36*t if grain else .76+.48*t) / hypot(dx,dy)
            ribs.append((-dy*r,dx*r))

        def edge(k):
            return [(x+k*dx,y+k*dy) for (x,y),(dx,dy) in zip(points,ribs)]

        def fill(lo,hi,color):
            draw.polygon([(round(x*scale),round(y*scale))
                          for x,y in edge(lo)+edge(hi)[::-1]],fill=color)

        fill(-1,1,umber)
        if grain:
            fill(-.91,.78, gold)
            fill(-.65,-.16, rng.choice([light, light, gleam]))
            pen(edge(.09)[3:-2],.78,copper,.22)
            pen(edge(.45)[1:-4],.73,light,.4)
            pen(edge(-.84)[1:-3],.48,gleam,.3)
            pen(edge(.87)[1:-2],.57,light,.28)
        elif ribbed:
            fill(-.89,-.37,copper)
            for side in (-1,1):
                out=edge(side*.92)
                for i in range(rng.randint(1,3),n-6,3):
                    pen([points[i],out[i+rng.randint(4,6)]],rng.uniform(1.15,2.3),gold,.22)
            pen(points,1.1,light,.34)
            pen(edge(-1),.92,light,.2)
            pen(edge(1),.75,gold,.17)
        else:
            for k,ink,size in [(-1,light,1.15),(-.62,gold,.68),(-.09,light,1.3),
                               (.27,copper,.9),(.73,gold,.85),(1,light,.76)]:
                pen(edge(k),size,ink,.27)
            pen(edge(-.3)[10:30],.6,gleam,.1)

    def ear(rows):
        for x,y,a,b,w,bend,awn in rows:
            points = bowed((x,y),(a,b),bend)
            dx,dy = a-x,b-y
            k = awn/hypot(dx,dy)
            tip=(a+dx*k+1.5,b+dy*k+rng.uniform(-2,2))
            pen(bowed(points[-4],tip,bend*.26),.69,gold,.46)
            blade(points,w,grain=True)

    # 下方的两枝细叶。
    stem(curve((-6,318),(9,280),(45,263),(105,261)),1.9)
    stem(curve((0,306),(1,274),(7,235),(32,205)),1.5)
    for a,b,w,bend in [
        ((16,229),(53,181),12,-3), ((4,262),(32,232),8,-1),
        ((5,260),(-4,214),9,4), ((1,287),(11,265),4,-.8),
        ((18,286),(49,297),7,-5), ((30,278),(59,242),7,2),
        ((53,268),(88,284),9,-1), ((57,267),(101,232),9,-2),
        ((84,262),(153,258),15,-2.3)]:
        blade(bowed(a,b,bend,32),w,ribbed=True)

    # 三片弯曲的长叶与两根麦秆。
    blade(curve((46,241),(80,193),(87,142),(65,101)),8.6)
    blade(curve((49,236),(94,205),(154,165),(200,210)),7.6)
    blade(curve((86,184),(120,132),(88,84),(148,37)),11.2)
    stem(curve((-6,320),(42,238),(91,178),(168,78)),2.7)
    stem(curve((42,247),(62,212),(103,184),(134,161)),2.1)

    # 依次为穗粒根、尖、宽、弧度和芒长。
    pen(curve((125,169),(151,148),(188,135),(221,136)),1.4,gold,.29)
    ear([(127,168,141,146,7,-2,7), (127,169,149,168,6.7,2,8),
         (139,158,157,139,7.8,-2,10), (139,159,166,161,7,1.2,8),
         (152,151,174,132,8.1,-2,10), (152,152,178,154,7.5,-1,9),
         (166,145,190,129,7.9,-2,9), (167,146,192,149,7.1,-.7,7),
         (182,141,205,128,7.2,-1,8), (181,141,206,147,7.7,-.9,9),
         (196,137,218,130,6.4,-1,13), (196,137,219,147,7.4,-1.1,12),
         (209,136,231,137,7.3,-1.5,17)])
    pen(curve((156,93),(183,61),(207,33),(232,17)),1.6,gold,.29)
    ear([(158,90,166,64,7.7,-2,10), (158,92,183,79,8.2,2,11),
         (168,78,177,51,8.5,-1,12), (170,79,197,67,8.1,.1,9),
         (180,65,188,39,7.8,-.9,10), (181,66,208,53,8.2,1.2,12),
         (191,52,201,28,8.4,-1,9), (193,52,219,41,7.8,1,11),
         (202,41,212,19,7.3,-1.3,13), (203,41,230,30,7,.8,10),
         (213,31,225,13,6.4,-1,10), (214,31,238,22,6.1,-.4,11),
         (224,22,244,9,7.5,-.6,16)])

    art = paper.resize((width,height),Image.Resampling.LANCZOS)
    grain = Image.frombytes("L",art.size,rng.randbytes(width*height))
    art.putalpha(ImageChops.multiply(art.getchannel("A"),grain.point(lambda v: 202+v*.208)))
    return art
