"""Render our own single-mask, straight-alpha meshes after Core evaluation.

The framebuffer is premultiplied. This is not a screenshot of VTube Studio.
"""

import numpy as np

from .moc import require


class Preview:
    def __init__(self, model, images):
        import moderngl as gl

        require(all(m.size <= 1 for m in model.masks), "Unsupported compound clipping mesh")
        require(model.page.min() >= 0 and model.page.max() < len(images), "Missing atlas")
        self.model = model
        self.ctx = ctx = gl.create_standalone_context(require=330)
        self.program = ctx.program(
            vertex_shader="""
            #version 330
            in vec2 pos;
            in vec2 uv;
            out vec2 tex;
            uniform vec4 crop;
            void main(){
                vec2 v = (pos-crop.xy)/crop.zw;
                gl_Position = vec4(2.*v.x-1., 1.-2.*v.y, 0., 1.);
                tex = vec2(uv.x, 1.-uv.y);
            }""",
            fragment_shader="""
            #version 330
            uniform sampler2D page;
            uniform sampler2D mask;
            uniform bool clipInk;
            uniform float opacity;
            in vec2 tex;
            out vec4 color;
            void main(){
                vec4 ink = texture(page, tex);
                float a = ink.a*opacity;
                if (clipInk) a *= texelFetch(mask, ivec2(gl_FragCoord.xy), 0).a;
                color = vec4(ink.rgb*a, a);
            }""",
        )
        self.program["mask"].value = 1
        self.atlases = [ctx.texture((im.shape[1], im.shape[0]), 4, im.tobytes()) for im in images]
        self.surfaces = []
        self.buffers = []
        for uv, tri in zip(model.uv, model.tris, strict=True):
            points = ctx.buffer(reserve=len(uv) * 8, dynamic=True)
            coords = ctx.buffer(uv.astype("f4").tobytes())
            elements = ctx.buffer(tri.astype("u2").tobytes())
            self.buffers.extend((points, coords, elements))
            self.surfaces.append(
                (
                    points,
                    ctx.vertex_array(
                        self.program,
                        [(points, "2f", "pos"), (coords, "2f", "uv")],
                        index_buffer=elements,
                        index_element_size=2,
                    ),
                )
            )
        self.frame = self.clip = self.coverage = None
        ctx.enable_only(gl.BLEND)
        ctx.blend_func = gl.ONE, gl.ONE_MINUS_SRC_ALPHA

    def draw(self, values, box=None, size=None, bg=(0.0, 0.0, 0.0, 0.0), skip=()):
        size = tuple(size or self.model.size)
        if self.frame is None or self.frame.size != size:
            if self.frame is not None:
                self.free_frame()
            self.frame = self.ctx.simple_framebuffer(size, components=4)
            self.coverage = self.ctx.texture(size, 4)
            self.clip = self.ctx.framebuffer(color_attachments=[self.coverage])
        self.frame.use()
        self.frame.clear(*bg)
        self.program["crop"].value = tuple(box or (0.0, 0.0, *self.model.size))
        points, alphas, order = self.model.pose(values)

        def draw_one(i, opacity, clip):
            vb, va = self.surfaces[i]
            self.atlases[self.model.page[i]].use(0)
            vb.write(points[i].astype("f4").tobytes())
            self.program["clipInk"].value = clip
            self.program["opacity"].value = float(opacity)
            va.render()

        for i in np.argsort(order):
            if alphas[i] <= 0 or self.model.names[i] in skip:
                continue
            masks = self.model.masks[i]
            if len(masks):
                self.atlases[0].use(1)  # no sampling feedback
                self.clip.use()
                self.clip.clear()
                draw_one(masks[0], 1.0, False)
                self.frame.use()
                self.coverage.use(1)
            draw_one(i, alphas[i], bool(len(masks)))
        return (
            np.frombuffer(self.frame.read(components=4), np.uint8).reshape(size[1], size[0], 4)[::-1].copy()
        )

    def free_frame(self):
        self.clip.release()
        self.coverage.release()
        self.frame.release()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        if self.frame is not None:
            self.free_frame()
        for _, item in self.surfaces:
            item.release()
        for item in self.buffers + self.atlases + [self.program, self.ctx]:
            item.release()


def face_box(m, face, pose, factor=3.3):
    xy, _, _ = m.pose(pose)
    center = np.stack([xy[m.names.index("Eye" + s)].mean(0) for s in "RL"]).mean(0)
    side = face.span * factor
    return (center[0] - side * 0.5, center[1] - side * 0.45, side, side)
