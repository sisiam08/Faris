"""Native particle-cloud visualization shared by Home and Assistant."""
from __future__ import annotations

import math
import random
import time
from array import array

from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtGui import (QColor, QMatrix4x4, QOpenGLContext, QPainter,
                          QPen, QRadialGradient)
from PySide6.QtWidgets import QApplication, QSizePolicy, QWidget

from faris.ui import theme as theme_mod

try:
    from PySide6.QtOpenGL import QOpenGLBuffer, QOpenGLShader, QOpenGLShaderProgram
    from PySide6.QtOpenGLWidgets import QOpenGLWidget
except ImportError:
    QOpenGLBuffer = QOpenGLShader = QOpenGLShaderProgram = None
    QOpenGLWidget = None

AI_STATES = ("idle", "listening", "processing", "speaking", "error", "offline")

STATE_LABELS = {
    "idle": ("IDLE", "Particle cloud stable — standing by"),
    "listening": ("LISTENING", "Microphone input armed and receiving"),
    "processing": ("PROCESSING", "Reasoning and streaming a reply"),
    "speaking": ("SPEAKING", "Voice output active — chain link engaged"),
    "error": ("ATTENTION", "Last request failed — check provider settings"),
    "offline": ("OFFLINE", "No AI provider configured — nothing is sent"),
}

DEFAULT_PARTICLES = 1200
MAX_SEGMENTS = 18
_CHAIN_INTERVAL = 0.11
_FADE_SECONDS = 0.85
_CAMERA = 3.2

_SPEC = {
    "idle":       {"speed": 1.00, "glow": 0.58, "pulse": 0.0},
    "listening":  {"speed": 1.25, "glow": 0.88, "pulse": 0.0},
    "processing": {"speed": 1.85, "glow": 0.96, "pulse": 0.34},
    "speaking":   {"speed": 1.45, "glow": 1.00, "pulse": 0.0},
    "error":      {"speed": 0.75, "glow": 0.72, "pulse": 0.0},
    "offline":    {"speed": 0.32, "glow": 0.26, "pulse": 0.0},
}

_REACTIVE = ("listening", "speaking")

_POINT_VERTEX = """
attribute vec3 a_center;
attribute vec2 a_corner;
attribute float a_size;
attribute float a_alpha;
uniform mat4 u_mvp;
uniform float u_scale;
uniform float u_dpr;
varying float v_alpha;
void main() {
    v_alpha = a_alpha;
    vec4 pos = u_mvp * vec4(a_center, 1.0);
    gl_Position = pos;
    // a_size is ~0.02-0.16. With u_scale=1.0 and u_dpr=1.0, 
    // offset will be 0.02-0.16 NDC (1-8% of screen).
    gl_Position.xy += a_corner * (a_size * 100.0);
}
"""

_POINT_FRAGMENT = """
uniform vec3 u_color;
varying vec2 v_corner;
varying float v_alpha;
void main() {
    float r = length(v_corner);
    float a = 1.0 - smoothstep(0.0, 1.0, r);
    a = pow(a, 2.2);
    gl_FragColor = vec4(u_color, v_alpha * a);
}
"""

_LINE_VERTEX = """
attribute vec3 a_pos;
attribute float a_alpha;
uniform mat4 u_mvp;
varying float v_alpha;
void main() {
    gl_Position = u_mvp * vec4(a_pos, 1.0);
    v_alpha = a_alpha;
}
"""

_LINE_FRAGMENT = """
uniform vec3 u_color;
varying float v_alpha;
void main() {
    gl_FragColor = vec4(u_color, v_alpha);
}
"""

_GL_CHECK = None


def _opengl_available() -> bool:
    global _GL_CHECK
    if _GL_CHECK is not None:
        return _GL_CHECK
    if QOpenGLWidget is None or QApplication.instance() is None:
        _GL_CHECK = False
        return False
    try:
        context = QOpenGLContext()
        _GL_CHECK = bool(context.create() and context.isValid())
    except Exception:  # noqa: BLE001
        _GL_CHECK = False
    return _GL_CHECK


class _CloudState:
    def __init__(self, count: int):
        self.count = max(16, int(count))
        self.point_count = self.count + 1
        rng = random.Random(0x46415249)
        self.base = array("f", [0.0] * (self.point_count * 3))
        self.phase = array("f", [0.0] * self.point_count)
        self.speed = array("f", [0.0] * self.point_count)
        self.sizes = array("f", [0.0] * self.point_count)
        self.points = array("f", [0.0] * (self.point_count * 3))
        self.styles = array("f", [0.0] * (self.point_count * 2))
        self.sizes[0] = 92.0
        self.styles[0] = 92.0
        self.styles[1] = 0.045
        for i in range(1, self.point_count):
            z = rng.uniform(-1.0, 1.0)
            theta = rng.uniform(0.0, 2.0 * math.pi)
            radial = math.sqrt(max(0.0, 1.0 - z * z))
            radius = (rng.random() ** (1.0 / 3.0)) * 0.72
            if i % 10 == 0:
                radius = 0.72 + rng.random() * 0.42
            k = i * 3
            self.base[k] = radial * math.cos(theta) * radius
            self.base[k + 1] = radial * math.sin(theta) * radius
            self.base[k + 2] = z * radius
            self.phase[i] = rng.uniform(0.0, 2.0 * math.pi)
            self.speed[i] = rng.uniform(0.18, 0.42)
            self.sizes[i] = rng.uniform(0.85, 2.15)
        self.state = "idle"
        self.level = 0.0
        self.chain: list[tuple[int, int, float]] = []
        self.chain_active = False
        self.chain_end = 0
        self.last_chain = 0.0
        self.fade_from = 0.0
        self.chain_vertices = array("f", [0.0] * (MAX_SEGMENTS * 2 * 3))
        self.chain_alpha = array("f", [0.0] * (MAX_SEGMENTS * 2))
        self.quad_centers = array("f", [0.0] * (self.point_count * 6 * 3))
        self.quad_corners = array("f", [0.0] * (self.point_count * 6 * 2))
        self.quad_sizes = array("f", [0.0] * (self.point_count * 6))
        self.quad_alphas = array("f", [0.0] * (self.point_count * 6))
        corners = ((-1.0, -1.0), (1.0, -1.0), (-1.0, 1.0),
                   (-1.0, 1.0), (1.0, -1.0), (1.0, 1.0))
        for i in range(self.point_count):
            base = i * 6
            for vertex, (cx, cy) in enumerate(corners):
                k = (base + vertex) * 2
                self.quad_corners[k] = cx
                self.quad_corners[k + 1] = cy
        self.rng = rng

    @property
    def chain_length(self) -> int:
        return len(self.chain)

    def set_state(self, state: str, now: float) -> None:
        if state == self.state:
            return
        if self.state == "speaking" and state != "speaking":
            self.chain_active = False
            self.fade_from = now
        if state == "speaking":
            self.chain.clear()
            self.chain_active = True
            self.chain_end = self.rng.randrange(1, self.point_count)
            self.last_chain = now - _CHAIN_INTERVAL
        self.state = state

    def set_level(self, level: float) -> None:
        self.level = max(0.0, min(1.0, float(level)))

    def advance(self, t: float, dt: float, energy: float) -> None:
        self._positions(t, energy)
        self._chain(t, dt, energy)

    def _positions(self, t: float, energy: float) -> None:
        spec = _SPEC[self.state]
        angle_y = t * 0.085 * spec["speed"]
        angle_x = t * 0.031 * spec["speed"]
        cy = math.cos(angle_y)
        sy = math.sin(angle_y)
        cx = math.cos(angle_x)
        sx = math.sin(angle_x)
        amp = 0.012 + 0.014 * energy
        glow = spec["glow"] * (0.72 + 0.28 * energy)
        p = self.points
        p[0] = 0.0
        p[1] = 0.0
        p[2] = 0.0
        for i in range(1, self.point_count):
            k = i * 3
            phase = self.phase[i]
            speed = self.speed[i]
            x = self.base[k] + math.sin(t * speed + phase) * amp
            y = self.base[k + 1] + math.sin(t * speed * 1.13 + phase * 1.7) * amp
            z = self.base[k + 2] + math.sin(t * speed * 0.91 + phase * 2.3) * amp
            rx = x * cy + z * sy
            rz = -x * sy + z * cy
            ry = y * cx - rz * sx
            rz2 = y * sx + rz * cx
            p[k] = rx
            p[k + 1] = ry
            p[k + 2] = rz2
            s = i * 2
            self.styles[s] = self.sizes[i]
            self.styles[s + 1] = max(0.02, min(0.92, glow * (0.42 + 0.58 * energy)))
        self.styles[1] = max(0.02, min(0.16, 0.05 * glow))
        self._fill_quads()

    def _fill_quads(self) -> None:
        points = self.points
        styles = self.styles
        centers = self.quad_centers
        sizes = self.quad_sizes
        alphas = self.quad_alphas
        for i in range(self.point_count):
            base = i * 6
            src = i * 3
            size = styles[i * 2]
            alpha = styles[i * 2 + 1]
            for vertex in range(6):
                dst = (base + vertex) * 3
                centers[dst] = points[src]
                centers[dst + 1] = points[src + 1]
                centers[dst + 2] = points[src + 2]
                sizes[base + vertex] = size
                alphas[base + vertex] = alpha

    def _chain(self, t: float, dt: float, energy: float) -> None:
        if self.chain_active and self.state == "speaking" and t - self.last_chain >= _CHAIN_INTERVAL:
            start = self.chain_end or self.rng.randrange(1, self.point_count)
            end = self.rng.randrange(1, self.point_count)
            if end == start:
                end = 1 + (end % (self.point_count - 1))
            self.chain.append((start, end, t))
            if len(self.chain) > MAX_SEGMENTS:
                self.chain.pop(0)
            self.chain_end = end
            self.last_chain = t
        if not self.chain_active:
            self.chain = [seg for seg in self.chain
                          if t - seg[2] <= _FADE_SECONDS]
        n = len(self.chain)
        vertices = self.chain_vertices
        alphas = self.chain_alpha
        points = self.points
        for index, (a, b, born) in enumerate(self.chain):
            age = t - born
            if self.chain_active:
                age_alpha = min(1.0, age / 0.25)
                alpha = (0.20 + 0.72 * ((index + 1) / max(1, n))) * age_alpha
            else:
                remaining = max(0.0, 1.0 - age / _FADE_SECONDS)
                alpha = remaining * (0.18 + 0.60 * ((index + 1) / max(1, n)))
            alpha *= 0.55 + 0.45 * energy
            for vertex, particle in enumerate((a, b)):
                k = vertex * 3
                src = particle * 3
                dst = (index * 2 + vertex) * 3
                vertices[dst] = points[src]
                vertices[dst + 1] = points[src + 1]
                vertices[dst + 2] = points[src + 2]
                alphas[index * 2 + vertex] = alpha
            del k
        for index in range(n, MAX_SEGMENTS):
            for vertex in range(2):
                alphas[index * 2 + vertex] = 0.0


class ParticleCloudMixin:
    stateChanged = Signal(str)

    def __init__(self, tokens=None, parent: QWidget | None = None, *,
                 variant: str = "core", particle_count: int = DEFAULT_PARTICLES):
        super().__init__(parent)
        self._tokens = tokens or theme_mod.DARK
        self._variant = "assistant" if variant == "assistant" else "core"
        self._model = _CloudState(particle_count)
        self._state = "idle"
        self._level = 0.0
        self._t = 0.0
        self._energy = 0.0
        self._animations_enabled = True
        self._last_tick: float | None = None
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)
        if self._variant == "core":
            self.setMinimumSize(360, 360)
        else:
            self.setMinimumSize(260, 200)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAccessibleName("FARIS particle intelligence cloud")
        self.setAccessibleDescription(STATE_LABELS["idle"][1])

    @property
    def state(self) -> str:
        return self._state

    @property
    def level(self) -> float:
        return self._level

    @property
    def particle_count(self) -> int:
        return self._model.count

    @property
    def chain_length(self) -> int:
        return self._model.chain_length

    def set_state(self, state: str) -> None:
        if state not in AI_STATES:
            state = "idle"
        if state == self._state:
            return
        self._state = state
        self._model.set_state(state, self._t)
        self._model.advance(self._t, 0.0, self._compute_energy())
        self.setAccessibleDescription(STATE_LABELS[state][1])
        self._update_timer()
        self.update()
        self.stateChanged.emit(state)

    def set_level(self, level: float) -> None:
        try:
            level = max(0.0, min(1.0, float(level)))
        except Exception:  # noqa: BLE001
            level = 0.0
        if abs(level - self._level) < 0.002 and level != 0.0:
            return
        self._level = level
        self._model.set_level(level)
        self._model.advance(self._t, 0.0, self._compute_energy())
        self.update()

    def set_tokens(self, tokens) -> None:
        self._tokens = tokens
        self.update()

    def set_animations_enabled(self, enabled: bool) -> None:
        self._animations_enabled = bool(enabled)
        self._update_timer()
        self.update()

    def animations_enabled(self) -> bool:
        return self._animations_enabled

    def is_animating(self) -> bool:
        return self._timer.isActive()

    def shutdown(self) -> None:
        self._timer.stop()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._update_timer()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)

    def _update_timer(self) -> None:
        should = self._animations_enabled and self.isVisible()
        if should:
            if not self._timer.isActive():
                self._last_tick = time.monotonic()
                self._timer.start()
        else:
            self._timer.stop()

    def _compute_energy(self) -> float:
        if self._state in _REACTIVE:
            return self._level
        if self._state == "processing":
            pulse = _SPEC[self._state]["pulse"]
            return max(0.0, pulse * (0.55 + 0.45 * math.sin(self._t * 1.7)))
        return 0.0

    def _tick(self) -> None:
        top = self.window()
        if not self._animations_enabled or not self.isVisible() or (top and top.isMinimized()):
            self._timer.stop()
            return
        now = time.monotonic()
        last = self._last_tick if self._last_tick is not None else now
        dt = max(0.0, min(0.1, now - last))
        self._last_tick = now
        self._t += dt * _SPEC[self._state]["speed"]
        self._energy = self._compute_energy()
        self._model.advance(self._t, dt, self._energy)
        self.update()

    def _colors(self) -> tuple[str, str]:
        if self._state == "error":
            return self._tokens.core_error_hi, self._tokens.core_error
        if self._state == "offline":
            return self._tokens.text_muted, self._tokens.core_offline
        if self._state == "listening":
            return self._tokens.core_hi, self._tokens.success
        if self._state == "speaking":
            return self._tokens.core_hi, self._tokens.accent_hover
        return self._tokens.core_hi, self._tokens.accent_2

    def _project(self, x: float, y: float, z: float, cx: float, cy: float,
                 radius: float) -> tuple[float, float, float]:
        depth = max(0.45, _CAMERA - z)
        scale = radius / depth
        return cx + x * scale, cy - y * scale, scale


class ParticleCloudFallback(ParticleCloudMixin, QWidget):
    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()
        if w < 20 or h < 20:
            p.end()
            return
        bright, mid = self._colors()
        cx, cy = w / 2.0, h / 2.0
        radius = min(w, h) * 0.34
        halo = QRadialGradient(cx, cy, radius * 1.6)
        glow = QColor(mid)
        glow.setAlpha(28)
        halo.setColorAt(0.0, glow)
        glow.setAlpha(0)
        halo.setColorAt(1.0, glow)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(halo)
        p.drawRect(0, 0, w, h)

        model = self._model
        points = model.points
        styles = model.styles
        color = QColor(bright)
        for i in range(1, model.point_count):
            k = i * 3
            x, y, scale = self._project(points[k], points[k + 1], points[k + 2],
                                        cx, cy, radius)
            size = max(0.7, styles[i * 2] * radius * 0.011 * scale)
            c = QColor(color)
            c.setAlpha(int(max(8, min(210, styles[i * 2 + 1] * 210))))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(c)
            p.drawEllipse(x - size, y - size, size * 2, size * 2)

        line_color = QColor(bright)
        for index in range(model.chain_length):
            alpha = model.chain_alpha[index * 2]
            if alpha <= 0.0:
                continue
            line_color.setAlpha(int(max(0, min(230, alpha * 230))))
            pen = QPen(line_color)
            pen.setWidthF(1.4)
            p.setPen(pen)
            a = (model.chain[index][0]) * 3
            b = (model.chain[index][1]) * 3
            x1, y1, _ = self._project(points[a], points[a + 1], points[a + 2],
                                      cx, cy, radius)
            x2, y2, _ = self._project(points[b], points[b + 1], points[b + 2],
                                      cx, cy, radius)
            p.drawLine(x1, y1, x2, y2)
        p.end()


class ParticleCloudGL(ParticleCloudMixin, QOpenGLWidget):
    def __init__(self, tokens=None, parent=None, *, variant="core",
                 particle_count=DEFAULT_PARTICLES):
        super().__init__(tokens, parent, variant=variant, particle_count=particle_count)
        self.setAutoFillBackground(False)
        self._gl_ready = False
        self._point_program = None
        self._line_program = None
        self._quad_center = None
        self._quad_corner = None
        self._quad_size = None
        self._quad_alpha = None
        self._line_pos = None
        self._line_alpha = None

    def initializeGL(self) -> None:  # noqa: N802
        gl = self.context().functions()
        gl.glEnable(0x0BE2)
        gl.glBlendFunc(0x0302, 1)
        gl.glDisable(0x0B71)
        gl.glClearColor(0.0, 0.0, 0.0, 0.0)
        self._point_program = self._program(_POINT_VERTEX, _POINT_FRAGMENT)
        self._line_program = self._program(_LINE_VERTEX, _LINE_FRAGMENT)
        model = self._model
        self._quad_center = self._buffer(model.quad_centers.tobytes(),
                                         len(model.quad_centers) * 4)
        self._quad_corner = self._buffer(model.quad_corners.tobytes(),
                                         len(model.quad_corners) * 4,
                                         dynamic=False)
        self._quad_size = self._buffer(model.quad_sizes.tobytes(),
                                       len(model.quad_sizes) * 4)
        self._quad_alpha = self._buffer(model.quad_alphas.tobytes(),
                                        len(model.quad_alphas) * 4)
        self._line_pos = self._buffer(bytes(len(self._model.chain_vertices) * 4),
                                      len(self._model.chain_vertices) * 4)
        self._line_alpha = self._buffer(bytes(len(self._model.chain_alpha) * 4),
                                        len(self._model.chain_alpha) * 4)
        self._gl_ready = bool(self._point_program and self._line_program)

    @staticmethod
    def _program(vertex: str, fragment: str):
        program = QOpenGLShaderProgram()
        if not program.addShaderFromSourceCode(QOpenGLShader.Vertex, vertex):
            return None
        if not program.addShaderFromSourceCode(QOpenGLShader.Fragment, fragment):
            return None
        if not program.link():
            return None
        return program

    @staticmethod
    def _buffer(data: bytes, size: int, *,
                kind=QOpenGLBuffer.Type.VertexBuffer, dynamic: bool = True):
        buffer = QOpenGLBuffer(kind)
        if not buffer.create():
            return None
        buffer.bind()
        buffer.setUsagePattern(QOpenGLBuffer.UsagePattern.DynamicDraw if dynamic
                               else QOpenGLBuffer.UsagePattern.StaticDraw)
        buffer.allocate(data, size)
        return buffer

    def paintGL(self) -> None:  # noqa: N802
        if not self._gl_ready:
            return
        gl = self.context().functions()
        dpr = max(1.0, float(self.devicePixelRatioF() or 1.0))
        gl.glViewport(0, 0, max(1, int(self.width() * dpr)),
                      max(1, int(self.height() * dpr)))
        gl.glClear(0x00004000)
        aspect = max(0.2, self.width() / max(1.0, float(self.height())))
        matrix = QMatrix4x4()
        matrix.perspective(55.0, aspect, 0.1, 100.0)
        matrix.translate(0.0, 0.0, -_CAMERA)

        bright, mid = self._colors()
        model = self._model
        self._quad_center.bind()
        self._quad_center.write(0, model.quad_centers.tobytes(),
                                len(model.quad_centers) * 4)
        self._quad_size.bind()
        self._quad_size.write(0, model.quad_sizes.tobytes(),
                              len(model.quad_sizes) * 4)
        self._quad_alpha.bind()
        self._quad_alpha.write(0, model.quad_alphas.tobytes(),
                               len(model.quad_alphas) * 4)
        program = self._point_program
        program.bind()
        program.setUniformValue("u_mvp", matrix)
        program.setUniformValue(program.uniformLocation("u_scale"), 1.2)
        program.setUniformValue(program.uniformLocation("u_dpr"), dpr)
        program.setUniformValue("u_color", QColor(bright))
        locations = []
        for name, buffer, size in (("a_center", self._quad_center, 3),
                                   ("a_corner", self._quad_corner, 2),
                                   ("a_size", self._quad_size, 1),
                                   ("a_alpha", self._quad_alpha, 1)):
            buffer.bind()
            loc = program.attributeLocation(name)
            program.enableAttributeArray(loc)
            program.setAttributeBuffer(loc, 0x1406, 0, size, 0)
            locations.append(loc)
        gl.glDrawArrays(0x0004, 0, model.point_count * 6)
        for loc in locations:
            program.disableAttributeArray(loc)
        program.release()

        if model.chain_length:
            self._line_pos.bind()
            self._line_pos.write(0, model.chain_vertices.tobytes(),
                                 len(model.chain_vertices) * 4)
            self._line_alpha.bind()
            self._line_alpha.write(0, model.chain_alpha.tobytes(),
                                   len(model.chain_alpha) * 4)
            program = self._line_program
            program.bind()
            program.setUniformValue("u_mvp", matrix)
            program.setUniformValue("u_color", QColor(mid))
            loc = program.attributeLocation("a_pos")
            program.enableAttributeArray(loc)
            program.setAttributeBuffer(loc, 0x1406, 0, 3, 0)
            loc2 = program.attributeLocation("a_alpha")
            program.enableAttributeArray(loc2)
            program.setAttributeBuffer(loc2, 0x1406, 0, 1, 0)
            gl.glDrawArrays(0x0001, 0, model.chain_length * 2)
            program.disableAttributeArray(loc)
            program.disableAttributeArray(loc2)
            program.release()

    def cleanupGL(self) -> None:  # noqa: N802
        for buffer in (self._quad_center, self._quad_corner, self._quad_size,
                       self._quad_alpha, self._line_pos, self._line_alpha):
            if buffer is not None:
                buffer.destroy()
        for program in (self._point_program, self._line_program):
            if program is not None:
                program.deleteLater()
        self._gl_ready = False
        super().cleanupGL()


def create_particle_cloud(tokens=None, parent: QWidget | None = None, *,
                          variant: str = "core",
                          particle_count: int = DEFAULT_PARTICLES) -> QWidget:
    cls = ParticleCloudGL if _opengl_available() else ParticleCloudFallback
    return cls(tokens, parent, variant=variant, particle_count=particle_count)
