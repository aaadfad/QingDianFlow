"""离线绘制轻点流程图标。只使用 Pillow 和几何坐标，无外部素材。"""
from pathlib import Path
from random import Random

from PIL import Image, ImageChops, ImageDraw


SIZES = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)
INK = "#58260F"
PAPER = "#FFF3E0"
# 500 × 500 画布上的光标描边中心线。起点是箭尖，顺时针。
ARROW = ((83, 105), (314, 303), (239, 316), (290, 407),
         (232, 438), (180, 346), (115, 409))


def paper_grain(image):
    """用固定种子生成细微纤维起伏，保留透明度。"""
    n = image.width
    rng = Random(813)
    tile = Image.new("L", (30, 15))
    tones = (-4, -2, -1, 1, 2, 4, 0, 0, 0, 0)
    raw = [rng.choice(tones) for _ in range(tile.width*tile.height)]
    tile.putdata([128 + raw[i] + raw[i-1]//2 for i in range(len(raw))])
    luminance = Image.new("L", image.size)
    for y in range(0, n, tile.height):
        for x in range(0, n, tile.width):
            luminance.paste(tile, (x, y))
    rgb = ImageChops.add(image.convert("RGB"), luminance.convert("RGB"), offset=-128)
    rgb.putalpha(image.getchannel("A"))
    return rgb


def render(size):
    """每档独立绘制。小图加重描边，并把细连接线对齐像素中心。"""
    n = max(640, 10*size)
    def px(value):
        return round(value*n/500)
    def box(*coords):
        return tuple(map(px, coords))

    layer = Image.new("RGBA", (n, n))
    draw = ImageDraw.Draw(layer)
    large = size >= 40
    face = box(4, 3, 496, 491) if large else (0, 0, n-1, n-1)
    radius = px(112)
    if large:
        draw.rounded_rectangle(box(7, 11, 493, 498), radius, fill="#8F420035")
    # 琥珀色纸片。上沿有一道窄高光，底部略深。
    mask = Image.new("L", layer.size)
    ImageDraw.Draw(mask).rounded_rectangle(face, radius, fill=255)
    gradient = Image.new("RGB", (1, n))
    stops = [(0,(255,191,40)), (7,(255,173,5)), (135,(255,171,4)),
             (310,(255,165,3)), (475,(253,161,1)), (493,(235,133,0)), (500,(230,126,0))]
    for (a, first), (b, last) in zip(stops, stops[1:]):
        for row in range(px(a), px(b)):
            t = (row-px(a))/(px(b)-px(a))
            gradient.putpixel((0,row), tuple(round(x+(y-x)*t) for x,y in zip(first,last)))
    layer.paste(gradient.resize(layer.size), mask=mask)

    def dot(x, y, r, color):
        draw.ellipse(box(x-r,y-r,x+r,y+r), fill=color)

    # 三个圆形流程节点和折线。
    x0, x1, y0, y1 = 219, 389, 99, 245
    if size <= 32:
        def snap(v):
            return (int(v*size/500)+.5)*500/size
        x0, x1, y0, y1 = map(snap, (x0, x1, y0, y1))
    path = [(x0,y0), (x1,y0), (x1,y1)]
    draw.line([box(*p) for p in path], fill=INK, width=px(max(22, 490/size)))
    for x, y in path:
        dot(x,y,max(33.5, 41-size/4),INK)

    def cursor(dx,dy,fill,outline):
        points = [(x+dx,y+dy) for x,y in ARROW]
        vertices = [box(*p) for p in points]
        stroke = max(17, 485/size)
        draw.polygon(vertices, fill=fill)
        draw.line(vertices + vertices[:1], fill=outline, width=px(stroke))
        for x,y in points:
            dot(x,y,stroke/2,outline)

    if large:
        cursor(8,13,"#BF6804","#BF6804")
    cursor(0,0,PAPER,INK)
    # 大图直接平均覆盖面积，小图用双三次重采样柔化 1 像素线条。
    sampling = Image.Resampling.BOX if size >= 96 else Image.Resampling.BICUBIC
    image = layer.resize((size,size), sampling)
    if size >= 128:
        image = paper_grain(image)
    # 去除圆角外缘重采样产生的极低透明度残点。
    alpha = image.getchannel("A").point(lambda a: 0 if a < 5 else 255 if a > 250 else a)
    image.putalpha(alpha)
    image.paste((0,0,0,0), mask=alpha.point(lambda a: 0 if a else 255))
    return image


def main():
    target = Path(__file__).resolve().parents[1] / "qing.ico"
    frames = [render(size) for size in SIZES]
    frames[-1].save(target, format="ICO", sizes=[f.size for f in frames],
                    append_images=frames[:-1])
    with Image.open(target) as ico:
        assert ico.ico.sizes() == {f.size for f in frames}
        for f in frames:
            assert ico.ico.getimage(f.size).tobytes() == f.tobytes()
            assert all(f.getpixel((x,y))[3] == 0
                       for x in (0,f.width-1) for y in (0,f.height-1))
    print(f"{target.name}  {len(frames)} sizes  {target.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
