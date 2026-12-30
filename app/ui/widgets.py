# -*- coding: utf-8 -*-
"""공용 위젯·헬퍼"""
import os
from functools import lru_cache

from PySide6.QtCore import Qt, QSize, QRect, QRectF, QPoint, QPointF, Signal
from PySide6.QtGui import QPixmap, QImage, QIcon, QPainter, QPen, QColor, QFont, QFontDatabase
from PySide6.QtWidgets import (
    QApplication, QListWidget, QListWidgetItem, QAbstractItemView, QLabel, QListView,
    QHBoxLayout, QVBoxLayout, QFormLayout, QLineEdit, QPushButton, QFileDialog, QFrame, QWidget,
    QStyledItemDelegate, QStyleOptionViewItem, QSizePolicy,
)

from app.core import overlay as ov
from app.core.utils import collect_files, human, korean_font
from app.core.image_ops import open_image
from app.ui import theme
from app.ui.theme import bind_icon


# ── 변환 헬퍼 ──
def pix_to_qimage(pix):
    fmt = QImage.Format_RGBA8888 if pix.alpha else QImage.Format_RGB888
    return QImage(pix.samples, pix.width, pix.height, pix.stride, fmt).copy()


def pil_thumb_pixmap(im, size):
    im = im.copy()
    im.thumbnail((size, size))
    im = im.convert("RGBA")
    data = im.tobytes("raw", "RGBA")
    q = QImage(data, im.width, im.height, im.width * 4, QImage.Format_RGBA8888).copy()
    return QPixmap.fromImage(q)


def framed(pm, color=None):
    """페이지 썸네일 둘레에 1px 테두리 (흰 배경에서도 페이지 경계가 보이도록)"""
    out = QPixmap(pm.width() + 2, pm.height() + 2)
    out.fill(QColor(color or theme.C['border_strong']))
    p = QPainter(out)
    p.drawPixmap(1, 1, pm)
    p.end()
    return out


def plain_icon(pm):
    """선택 시 파란 덧칠 없이 그대로 보이는 아이콘"""
    ic = QIcon()
    ic.addPixmap(pm, QIcon.Normal)
    ic.addPixmap(pm, QIcon.Selected)
    return ic


# ── 버튼·레이아웃 헬퍼 ──
def icon_button(text, icon, slot=None, kind="Ghost", tip=None, size=16):
    b = QPushButton((" " + text) if text else "")
    if kind:
        b.setObjectName(kind)
    bind_icon(b, icon, 'on_accent' if kind == "Primary" else ('text2' if kind == "Ghost" else 'text'), size)
    b.setIconSize(QSize(size, size))
    b.setCursor(Qt.PointingHandCursor)
    if tip:
        b.setToolTip(tip)
    if slot:
        b.clicked.connect(slot)
    return b


def run_button(text, slot, icon="play"):
    b = icon_button(text, icon, slot, kind="Primary")
    b.setMinimumHeight(40)
    return b


def card(layout_cls=QVBoxLayout, margins=(16, 14, 16, 16), spacing=10):
    f = QFrame(objectName="Card")
    lay = layout_cls(f)
    lay.setContentsMargins(*margins)
    lay.setSpacing(spacing)
    return f, lay


def dir_row(parent, placeholder):
    h = QHBoxLayout()
    h.setSpacing(6)
    ed = QLineEdit()
    ed.setPlaceholderText(placeholder)

    def pick():
        d = QFileDialog.getExistingDirectory(parent, "폴더 선택", ed.text())
        if d:
            ed.setText(d)
    b = icon_button("", "open", pick, kind=None, tip="폴더 선택")
    b.setFixedWidth(36)
    h.addWidget(ed)
    h.addWidget(b)
    return h, ed


def list_bar(lst, add_slot, extra=True, add_folder=None):
    bar = QHBoxLayout()
    bar.setSpacing(2)
    items = [("추가", "plus", add_slot)]
    if add_folder:
        items.append(("폴더", "folder-add", add_folder))
    items.append(("삭제", "minus", lst.remove_selected))
    if extra:
        items += [("", "arrow-up", lambda: lst.move_selected(-1)), ("", "arrow-down", lambda: lst.move_selected(1)),
                  ("이름순", "sort", lst.sort_by_name)]
    items += [("비우기", "trash", lst.clear)]
    tips = {"arrow-up": "위로", "arrow-down": "아래로"}
    for t, ic, s in items:
        bar.addWidget(icon_button(t, ic, s, tip=tips.get(ic)))
    return bar


# ── 위젯 ──
class FileList(QListWidget):
    filesDropped = Signal(list)
    countChanged = Signal(int)

    def __init__(self, exts, icon=64, parent=None, thumbs=True, placeholder="파일을 여기로 끌어다 놓으세요"):
        super().__init__(parent)
        self.exts = exts
        self.thumbs = thumbs
        self.placeholder = placeholder
        self.setAcceptDrops(True)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setDragDropMode(QAbstractItemView.InternalMove)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setIconSize(QSize(icon, icon))
        self.icon = icon
        # 바운드 메서드로 연결해야 위젯 삭제 시 Qt가 자동으로 연결을 끊는다 (종료 시 오류 방지)
        self.model().rowsInserted.connect(self._emit_count)
        self.model().rowsRemoved.connect(self._emit_count)
        self.model().modelReset.connect(self._emit_count)

    def _emit_count(self, *_):
        self.countChanged.emit(self.count())

    def paintEvent(self, e):
        super().paintEvent(e)
        if self.count() == 0 and self.placeholder:
            p = QPainter(self.viewport())
            r = self.viewport().rect()
            pm = theme.svg_pixmap("upload", theme.C['text3'], 32)
            p.drawPixmap(r.center().x() - 16, r.center().y() - 34, pm)
            p.setPen(QColor(theme.C['text3']))
            p.drawText(QRect(r.left(), r.center().y() + 6, r.width(), 24), Qt.AlignCenter, self.placeholder)
            p.end()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
        else:
            super().dragEnterEvent(e)

    def dragMoveEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
        else:
            super().dragMoveEvent(e)

    def dropEvent(self, e):
        if e.mimeData().hasUrls():
            files = collect_files([u.toLocalFile() for u in e.mimeData().urls()], self.exts)
            if files:
                self.filesDropped.emit(files)
            e.acceptProposedAction()
        else:
            super().dropEvent(e)

    def add_files(self, files):
        exist = set(self.paths())
        for p in files:
            if p in exist:
                continue
            it = QListWidgetItem(os.path.basename(p))
            it.setData(Qt.UserRole, p)
            it.setToolTip(p)
            if not self.thumbs:
                try:
                    it.setText(f"{os.path.basename(p)}   ·  {human(os.path.getsize(p))}")
                except OSError:
                    pass
                self.addItem(it)
                continue
            try:
                im = open_image(p)
                if hasattr(im, 'draft'):
                    try:
                        im.draft('RGB', (self.icon * 2, self.icon * 2))
                    except Exception:
                        pass
                w, h = im.size
                it.setIcon(plain_icon(pil_thumb_pixmap(im, self.icon)))
                it.setText(f"{os.path.basename(p)}\n{w}×{h} · {human(os.path.getsize(p))}")
            except Exception:
                it.setText(f"{os.path.basename(p)}\n(미리보기 불가)")
            self.addItem(it)
            QApplication.processEvents()

    def paths(self):
        return [self.item(i).data(Qt.UserRole) for i in range(self.count())]

    def selected_paths(self):
        rows = sorted(self.row(i) for i in self.selectedItems())
        return [self.item(r).data(Qt.UserRole) for r in rows]

    def remove_selected(self):
        for it in self.selectedItems():
            self.takeItem(self.row(it))

    def move_selected(self, d):
        rows = sorted(self.row(i) for i in self.selectedItems())
        if not rows:
            return
        if d < 0 and rows[0] == 0:
            return
        if d > 0 and rows[-1] == self.count() - 1:
            return
        for r in (rows if d < 0 else reversed(rows)):
            it = self.takeItem(r)
            self.insertItem(r + d, it)
        self.clearSelection()
        for r in rows:
            self.item(r + d).setSelected(True)

    def sort_by_name(self):
        ps = sorted(self.paths(), key=lambda p: os.path.basename(p).lower())
        items = {self.item(i).data(Qt.UserRole): self.takeItem(0) for i in range(self.count())}
        for p in ps:
            self.addItem(items[p])


class _ThumbDelegate(QStyledItemDelegate):
    """썸네일 위, 페이지 번호 아래 (목록 모드 유지 → 드래그 순서변경 그대로)"""

    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        option.decorationPosition = QStyleOptionViewItem.Top
        option.displayAlignment = Qt.AlignHCenter | Qt.AlignTop


PAGES_MIME = "application/x-pdfimageeditor-pages"


class PageList(QListWidget):
    """페이지 썸네일. 여러 장 선택 후 끌어서 이동, 파일·다른 PDF 페이지를 원하는 위치에 놓기"""
    movedTo = Signal(list, int)          # (선택 행들, 놓은 위치 = 이 행 앞)
    filesDroppedAt = Signal(list, int)   # (파일 경로들, 위치)
    pagesDroppedAt = Signal(str, list, int)  # (원본 토큰, 원본 페이지들, 위치)

    def __init__(self):
        super().__init__()
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setDragDropMode(QAbstractItemView.DragDrop)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setDropIndicatorShown(True)
        self.setAcceptDrops(True)
        self.setIconSize(QSize(120, 160))
        self.setSpacing(4)
        self.setViewMode(QListView.ListMode)
        self.setItemDelegate(_ThumbDelegate(self))
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

    def drop_row(self, pos):
        """놓은 지점 → 끼워 넣을 위치(그 행 앞). 항목 아래쪽 절반이면 다음 행"""
        idx = self.indexAt(pos)
        if not idx.isValid():
            return self.count()
        r = self.visualRect(idx)
        return idx.row() + (1 if pos.y() > r.center().y() else 0)

    def _accept(self, e):
        md = e.mimeData()
        return e.source() is self or md.hasUrls() or md.hasFormat(PAGES_MIME)

    def dragEnterEvent(self, e):
        if self._accept(e):
            e.acceptProposedAction()
            super().dragEnterEvent(e)
        else:
            e.ignore()

    def dragMoveEvent(self, e):
        if self._accept(e):
            super().dragMoveEvent(e)
            e.acceptProposedAction()
        else:
            e.ignore()

    def dropEvent(self, e):
        pos = e.position().toPoint()
        row = self.drop_row(pos)
        md = e.mimeData()
        if e.source() is self:
            rows = sorted(self.row(i) for i in self.selectedItems())
            # 원본 목록을 Qt 가 지우지 않게 '복사'로 끝내고, 순서는 문서에서 직접 바꾼 뒤 다시 그린다
            e.setDropAction(Qt.CopyAction)
            e.accept()
            self.movedTo.emit(rows, row)
        elif md.hasFormat(PAGES_MIME):
            import json
            info = json.loads(bytes(md.data(PAGES_MIME)).decode("utf-8"))
            e.setDropAction(Qt.CopyAction)
            e.accept()
            self.pagesDroppedAt.emit(info["token"], info["pages"], row)
        elif md.hasUrls():
            from app.core.utils import PDF_EXT, IMG_EXT
            files = collect_files([u.toLocalFile() for u in md.urls()], PDF_EXT | IMG_EXT)
            e.acceptProposedAction()
            if files:
                self.filesDroppedAt.emit(files, row)
        else:
            e.ignore()


class SourcePageList(QListWidget):
    """다른 PDF 의 페이지 목록 (끌어서 PageList 로 놓기)"""

    def __init__(self, token):
        super().__init__()
        self.token = token
        self.setViewMode(QListView.IconMode)
        self.setResizeMode(QListView.Adjust)
        self.setMovement(QListView.Static)
        self.setIconSize(QSize(110, 150))
        self.setSpacing(6)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setDragDropMode(QAbstractItemView.DragOnly)
        self.setDefaultDropAction(Qt.CopyAction)

    def selected_pages(self):
        return sorted(self.row(i) for i in self.selectedItems())

    def mimeData(self, items):
        import json
        from PySide6.QtCore import QMimeData
        md = QMimeData()
        pages = sorted(self.row(i) for i in items)
        md.setData(PAGES_MIME, json.dumps({"token": self.token, "pages": pages}).encode("utf-8"))
        return md

    def mimeTypes(self):
        return [PAGES_MIME]

    def supportedDragActions(self):
        return Qt.CopyAction


@lru_cache(maxsize=1)
def _pdf_font():
    """PDF 에 들어갈 글꼴과 같은 화면 글꼴 (100px 로 그려서 배율 조정 → 배율과 무관하게 같은 폭)"""
    ff = korean_font()
    fams = QFontDatabase.applicationFontFamilies(QFontDatabase.addApplicationFont(ff)) if ff else []
    f = QFont(fams[0] if fams else "Arial")
    f.setPixelSize(100)
    f.setKerning(False)
    f.setHintingPreference(QFont.PreferNoHinting)
    return f


def paint_text(p, o, r):
    """추가한 텍스트: PDF 에 써질 모양 그대로. 사각형 높이에 맞춰 글자 크기가 정해진다"""
    lines = ov.text_lines(o['text'])
    asc, lh = ov.text_metrics()
    k = r.height() / (len(lines) * lh * 100)
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    p.translate(r.topLeft())
    p.scale(k, k)
    p.setFont(_pdf_font())
    p.setPen(QColor.fromRgbF(*o['color']))
    for i, ln in enumerate(lines):
        p.drawText(QPointF(0, (asc + i * lh) * 100), ln)
    p.restore()


def paint_shape(p, o, r, scale=1.0):
    """주석 도형 그리기 (화면·썸네일 공용). o: {'kind','color'(0~1 tuple),'flip','width'}"""
    from PySide6.QtGui import QPolygonF
    import math
    if o['kind'] == 'text':
        paint_text(p, o, r)
        return
    col = QColor.fromRgbF(*o['color'])
    k = o['kind']
    w = max(1.0, o.get('width', 2.0) * scale)
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    if k == 'highlight':
        c = QColor(col)
        c.setAlphaF(0.4)
        p.fillRect(r, c)
    elif k == 'underline':
        p.setPen(QPen(col, w, Qt.SolidLine, Qt.FlatCap))
        p.drawLine(r.bottomLeft(), r.bottomRight())
    elif k == 'rect':
        p.setPen(QPen(col, w))
        p.setBrush(Qt.NoBrush)
        p.drawRect(r)
    elif k == 'arrow':
        fx, fy = o.get('flip', (False, False))
        s = QPointF(r.right() if fx else r.left(), r.bottom() if fy else r.top())
        e = QPointF(r.left() if fx else r.right(), r.top() if fy else r.bottom())
        ang = math.atan2(e.y() - s.y(), e.x() - s.x())
        hl = max(6.0, 5 * w)
        base = QPointF(e.x() - hl * math.cos(ang), e.y() - hl * math.sin(ang))
        p.setPen(QPen(col, w, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(s, base)
        left = QPointF(e.x() - hl * math.cos(ang - 0.45), e.y() - hl * math.sin(ang - 0.45))
        right = QPointF(e.x() - hl * math.cos(ang + 0.45), e.y() - hl * math.sin(ang + 0.45))
        p.setPen(Qt.NoPen)
        p.setBrush(col)
        p.drawPolygon(QPolygonF([e, left, right]))
    elif k == 'note':
        p.setPen(QPen(col.darker(150), max(1.0, scale)))
        p.setBrush(col)
        p.drawRoundedRect(r, 2 * scale, 2 * scale)
        p.setPen(QPen(col.darker(200), max(1.0, scale)))
        for i in (0.35, 0.55, 0.75):
            y = r.top() + r.height() * i
            p.drawLine(QPointF(r.left() + r.width() * 0.2, y), QPointF(r.right() - r.width() * 0.2, y))
    p.restore()


class PageView(QLabel):
    """페이지 미리보기. 모드: None / 'text'(클릭 위치에 추가) / 'white'(드래그 지우기) / 'edit'(기존 글자 수정)"""
    clicked = Signal(QPoint)
    dragged = Signal(QRect)
    editRequested = Signal(object)      # 클릭한 텍스트 단위 (edit 모드)
    emptyClicked = Signal()             # edit 모드에서 글자 없는 곳 클릭
    # 삽입 객체 (mode None 일 때 선택·이동·크기조절)
    objectSelected = Signal(object)     # id 또는 None
    objectChanged = Signal(int, QRectF)  # id, 새 사각형(화면 px)
    objectMenu = Signal(int, QPoint)    # 오른쪽 클릭 (id, 전역 좌표)
    placeRequested = Signal(QRectF)     # place 모드: 클릭(크기 0) 또는 드래그한 사각형
    annotDrawn = Signal(QPointF, QPointF)  # annot 모드: 시작점, 끝점 (화면 px)
    objectDoubleClicked = Signal(int)
    escapePressed = Signal()
    HANDLE = 9

    def __init__(self):
        super().__init__()
        self.setObjectName("PageView")
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.ClickFocus)
        self.mode = None
        self._start = None
        self._cur = None
        self.edit_items = []            # [(QRectF 화면 좌표, unit)]
        self._hover = None
        self.objects = []               # [{'id', 'rect': QRectF, 'pix': QPixmap, 'aspect'}]
        self.sel_id = None
        self._drag = None               # ('move'|'tl'|'tr'|'bl'|'br', id, 시작점, 원래 rect)
        self._ghost = None              # 끌고 있는 동안의 사각형
        self.place_aspect = 1.0
        self.annot_kind = 'highlight'
        self.annot_color = (1.0, 0.9, 0.0)

    def set_mode(self, m):
        self.mode = m
        self._hover = None
        self._drag = self._ghost = None
        self.setCursor(Qt.CrossCursor if m in ('text', 'white', 'place', 'annot') else Qt.ArrowCursor)
        if m in ('place', 'annot'):
            self.setFocus()
        self.update()

    def mouseDoubleClickEvent(self, e):
        if self.mode is None and e.button() == Qt.LeftButton:
            _k, oid = self._object_hit(e.position())
            if oid is not None:
                self.objectDoubleClicked.emit(oid)
                return
        super().mouseDoubleClickEvent(e)

    # ── 삽입 객체 ──
    def set_objects(self, objs, sel_id=None):
        self.objects = objs
        self.sel_id = sel_id if any(o['id'] == sel_id for o in objs) else None
        self._drag = self._ghost = None
        self.update()

    def _obj(self, oid):
        return next((o for o in self.objects if o['id'] == oid), None)

    def _handles(self, r):
        h = self.HANDLE
        return {k: QRectF(p.x() - h / 2, p.y() - h / 2, h, h) for k, p in
                (("tl", r.topLeft()), ("tr", r.topRight()), ("bl", r.bottomLeft()), ("br", r.bottomRight()))}

    def _object_hit(self, pos):
        """(동작, id): 선택된 객체의 모서리 → 크기조절, 객체 내부 → 이동"""
        sel = self._obj(self.sel_id)
        if sel and sel.get('resizable', True):
            for k, hr in self._handles(sel['rect']).items():
                if hr.adjusted(-3, -3, 3, 3).contains(pos):
                    return k, sel['id']
        for o in reversed(self.objects):
            pad = 0 if o.get('pix') is not None else 5      # 얇은 선(밑줄·화살표)도 잡히게
            if o['rect'].adjusted(-pad, -pad, pad, pad).contains(pos):
                return 'move', o['id']
        return None, None

    def _drag_rect(self, pos, free=False):
        kind, oid, p0, r0 = self._drag
        if kind == 'move':
            d = pos - p0
            return r0.translated(d.x(), d.y())
        o = self._obj(oid)
        ax = r0.right() if 'l' in kind else r0.left()
        ay = r0.bottom() if 't' in kind else r0.top()
        w = max(8.0, abs(pos.x() - ax))
        h = max(8.0, abs(pos.y() - ay))
        if o.get('aspect') and (not free or o.get('kind') == 'text'):   # 글자는 찌그러뜨리지 않음
            a = o['aspect']
            if w / h > a:
                w = h * a
            else:
                h = w / a
        x0 = ax - w if 'l' in kind else ax
        y0 = ay - h if 't' in kind else ay
        return QRectF(x0, y0, w, h)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.escapePressed.emit()
            return
        super().keyPressEvent(e)

    def contextMenuEvent(self, e):
        if self.mode is None:
            _k, oid = self._object_hit(QPointF(e.pos()))
            if oid is not None:
                self.sel_id = oid
                self.objectSelected.emit(oid)
                self.update()
                self.objectMenu.emit(oid, e.globalPos())
                return
        super().contextMenuEvent(e)

    def _press_object(self, e):
        pos = e.position()
        kind, oid = self._object_hit(pos)
        if oid is None:
            if self.sel_id is not None:
                self.sel_id = None
                self.objectSelected.emit(None)
                self.update()
            return
        if oid != self.sel_id:
            self.sel_id = oid
            self.objectSelected.emit(oid)
        self._drag = (kind, oid, pos, QRectF(self._obj(oid)['rect']))
        self._ghost = QRectF(self._drag[3])
        self.update()

    def _move_object(self, e):
        pos = e.position()
        if self._drag:
            self._ghost = self._drag_rect(pos, bool(e.modifiers() & Qt.ShiftModifier))
            self.update()
            return
        kind, _oid = self._object_hit(pos)
        o = self._obj(_oid)
        tip = (o.get('text') or "") if o and o.get('kind') == 'note' else ""
        if o and o.get('kind') == 'text':
            tip = "끌어서 이동 · 두 번 클릭하면 내용 수정"
        if self.toolTip() != tip:
            self.setToolTip(tip)
        cur = {None: Qt.ArrowCursor, 'move': Qt.SizeAllCursor, 'tl': Qt.SizeFDiagCursor,
               'br': Qt.SizeFDiagCursor, 'tr': Qt.SizeBDiagCursor, 'bl': Qt.SizeBDiagCursor}[kind]
        self.setCursor(cur)

    def _release_object(self, e):
        if not self._drag:
            return
        kind, oid, p0, r0 = self._drag
        # 놓는 위치로 최종 계산 (이동 이벤트가 덜 왔어도 정확하게)
        g = self._drag_rect(e.position(), bool(e.modifiers() & Qt.ShiftModifier))
        self._drag = self._ghost = None
        if g is not None and (abs(g.x() - r0.x()) > 0.5 or abs(g.y() - r0.y()) > 0.5
                              or abs(g.width() - r0.width()) > 0.5 or abs(g.height() - r0.height()) > 0.5):
            self.objectChanged.emit(oid, g)
        self.update()

    def set_edit_items(self, items):
        self.edit_items = items
        self._hover = None
        self.update()

    def item_at(self, pos):
        hits = [it for it in self.edit_items if it[0].adjusted(-2, -2, 2, 2).contains(pos)]
        return min(hits, key=lambda it: it[0].width() * it[0].height()) if hits else None

    def mousePressEvent(self, e):
        if self.mode is None and e.button() == Qt.LeftButton:
            self._press_object(e)          # 삽입 객체 선택·이동·크기조절
            return
        if self.mode == 'edit' and e.button() == Qt.LeftButton:
            it = self.item_at(e.position())
            if it:
                self.editRequested.emit(it[1])
            else:
                self.emptyClicked.emit()
            return
        if self.mode and e.button() == Qt.LeftButton:
            self._start = self._cur = e.position().toPoint()
            self.update()

    def mouseMoveEvent(self, e):
        if self.mode is None and self.objects:
            self._move_object(e)
            return
        if self.mode == 'edit':
            it = self.item_at(e.position())
            if it is not self._hover:
                self._hover = it
                self.setCursor(Qt.IBeamCursor if it else Qt.ArrowCursor)
                self.setToolTip("클릭해서 글자 수정" if it else "")
                self.update()
            return
        if self._start is not None:
            self._cur = e.position().toPoint()
            self.update()

    def leaveEvent(self, e):
        if self._hover is not None:
            self._hover = None
            self.update()
        super().leaveEvent(e)

    def mouseReleaseEvent(self, e):
        if self.mode is None:
            self._release_object(e)
            return
        if self._start is None:
            return
        s, c = self._start, e.position().toPoint()
        self._start = self._cur = None
        self.update()
        if self.mode == 'place':
            r = QRectF(QPointF(s), QPointF(c)).normalized()
            if r.width() < 8 or r.height() < 8:
                r = QRectF(QPointF(s), QPointF(s))          # 클릭 = 기본 크기로 그 자리에
            self.placeRequested.emit(r)
        elif self.mode == 'annot':
            self.annotDrawn.emit(QPointF(s), QPointF(c))
        elif self.mode == 'text':
            self.clicked.emit(s)
        elif self.mode == 'white':
            r = QRect(s, c).normalized()
            if r.width() > 3 and r.height() > 3:
                self.dragged.emit(r)

    def _paint_objects(self, p):
        if not self.objects:
            return
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        acc = QColor(theme.C['accent'])
        for o in self.objects:
            r = o['rect']
            def draw(rr):
                if o.get('pix') is not None:
                    p.drawPixmap(rr, o['pix'], QRectF(o['pix'].rect()))
                else:
                    paint_shape(p, o, rr, o.get('scale', 1.0))
            if self._ghost is not None and self._drag and self._drag[1] == o['id']:
                p.setOpacity(0.35)                     # 원래 자리는 흐리게
                draw(r)
                p.setOpacity(1.0)
                r = self._ghost
            draw(r)
            if o['id'] == self.sel_id and self.mode is None:
                p.setPen(QPen(acc, 1.5, Qt.DashLine))
                p.setBrush(Qt.NoBrush)
                p.drawRect(r.adjusted(-2, -2, 2, 2) if o.get('pix') is None else r)
                if o.get('resizable', True):
                    p.setPen(QPen(acc, 1.5))
                    p.setBrush(QColor("#FFFFFF"))
                    for hr in self._handles(r).values():
                        p.drawRect(hr)

    def paintEvent(self, e):
        super().paintEvent(e)
        if self.objects:
            p = QPainter(self)
            self._paint_objects(p)
            p.end()
        if self.mode == 'annot' and self._start is not None:
            p = QPainter(self)
            s, c = QPointF(self._start), QPointF(self._cur)
            r = QRectF(s, c).normalized()
            k = self.annot_kind
            if k == 'note':
                r = QRectF(c.x(), c.y(), 20, 20)
            elif k == 'underline':
                r = QRectF(r.left(), c.y() - 1, r.width(), 1)
            paint_shape(p, {'kind': k, 'color': self.annot_color, 'width': 2.0,
                            'flip': (s.x() > c.x(), s.y() > c.y())}, r)
            p.end()
        if self.mode == 'place' and self._start is not None:
            p = QPainter(self)
            acc = QColor(theme.C['accent'])
            fill = QColor(acc)
            fill.setAlpha(30)
            p.setPen(QPen(acc, 1.5, Qt.DashLine))
            p.setBrush(fill)
            p.drawRect(QRect(self._start, self._cur).normalized())
            p.end()
        if self.mode == 'white' and self._start is not None:
            p = QPainter(self)
            p.setPen(QPen(QColor(theme.C['danger']), 1.5, Qt.DashLine))
            p.setBrush(QColor(255, 255, 255, 170))
            p.drawRect(QRect(self._start, self._cur).normalized())
            p.end()
        elif self.mode == 'edit' and self.edit_items:
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            acc = QColor(theme.C['accent'])
            faint = QColor(acc)
            faint.setAlpha(70)
            p.setPen(QPen(faint, 1, Qt.DotLine))
            p.setBrush(Qt.NoBrush)
            for r, _u in self.edit_items:          # 수정 가능한 영역 옅게 표시
                p.drawRect(r.adjusted(-1, -1, 1, 1))
            if self._hover:
                fill = QColor(acc)
                fill.setAlpha(28)
                p.setPen(QPen(acc, 1.5, Qt.DashLine))
                p.setBrush(fill)
                p.drawRoundedRect(self._hover[0].adjusted(-2, -2, 2, 2), 3, 3)
            p.end()


class InlineTextEditor(QFrame):
    """페이지 위 제자리 편집 상자. Ctrl+Enter 확인 / Esc 취소"""
    committed = Signal(str)
    cancelled = Signal()

    def __init__(self, parent, text, px_size, color, family, min_width):
        super().__init__(parent, objectName="InlineEditor")
        from PySide6.QtWidgets import QPlainTextEdit
        from PySide6.QtGui import QFont, QFontMetrics
        px = max(11, int(round(px_size)))
        # 전역 QSS 의 font-size 가 setFont 를 덮어쓰므로 스타일시트로 크기 지정 (원본 글자 크기와 맞춤)
        self.setStyleSheet(
            f"QFrame#InlineEditor{{background:{theme.C['surface']};border:1.5px solid {theme.C['accent']};"
            f"border-radius:6px;}}"
            f"QPlainTextEdit{{background:#FFFFFF;border:none;padding:0;color:{color};"
            f"font-family:'{family}';font-size:{px}px;"
            f"selection-background-color:{theme.C['accent']};}}")
        v = QVBoxLayout(self)
        v.setContentsMargins(3, 3, 3, 3)
        v.setSpacing(3)
        self.ed = QPlainTextEdit()
        f = QFont(family)
        f.setPixelSize(px)
        self.ed.setFont(f)
        self.ed.setPlainText(text)
        self.ed.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.ed.installEventFilter(self)
        v.addWidget(self.ed)
        bar = QHBoxLayout()
        bar.setSpacing(4)
        hint = QLabel("Ctrl+Enter 확인 · Esc 취소", objectName="Caption")
        bar.addWidget(hint)
        bar.addStretch()
        b_no = QPushButton("취소")
        b_no.clicked.connect(self.cancelled.emit)
        b_ok = QPushButton("확인", objectName="Primary")
        b_ok.setStyleSheet("padding:4px 12px;")
        b_ok.clicked.connect(self.commit)
        for b in (b_no, b_ok):
            b.setCursor(Qt.PointingHandCursor)
            bar.addWidget(b)
        v.addLayout(bar)
        self.ed.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.ed.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._fm = QFontMetrics(f)
        self._min_w = min_width
        self.ed.textChanged.connect(self._fit)
        self._fit()

    def _fit(self):
        """입력에 맞춰 상자 크기 자동 조절 (스크롤 없이 전체 내용 보이게)"""
        fm = self._fm
        lines = self.ed.toPlainText().split("\n") or [""]
        w = max(self._min_w, max(fm.horizontalAdvance(ln) for ln in lines) + 36, 260)
        par = self.parentWidget()
        if par is not None:
            w = min(w, max(260, par.width() - self.x() - 4))
        h = fm.lineSpacing() * len(lines) + 22 + 34
        self.resize(int(w), int(h))

    def commit(self):
        self.committed.emit(self.ed.toPlainText())

    def eventFilter(self, obj, e):
        from PySide6.QtCore import QEvent
        if obj is self.ed and e.type() == QEvent.KeyPress:
            if e.key() in (Qt.Key_Return, Qt.Key_Enter) and e.modifiers() & Qt.ControlModifier:
                self.commit()
                return True
            if e.key() == Qt.Key_Escape:
                self.cancelled.emit()
                return True
        return super().eventFilter(obj, e)

    def focus(self):
        self.show()
        self.raise_()
        self.ed.setFocus()
        self.ed.selectAll()


class DropZone(QFrame):
    """빈 화면용 큰 드롭존. 클릭하면 clicked, 파일 놓으면 filesDropped"""
    clicked = Signal()
    filesDropped = Signal(list)

    def __init__(self, exts, title, subtitle, buttons=()):
        super().__init__(objectName="DropZone")
        self.exts = exts
        self.setAcceptDrops(True)
        self.setCursor(Qt.PointingHandCursor)
        v = QVBoxLayout(self)
        v.setAlignment(Qt.AlignCenter)
        v.setSpacing(10)
        ic = QLabel()
        ic.setAlignment(Qt.AlignCenter)
        bind_icon(ic, "upload", 'accent', 56)
        v.addWidget(ic)
        t = QLabel(title, objectName="H1")
        t.setAlignment(Qt.AlignCenter)
        v.addWidget(t)
        s = QLabel(subtitle, objectName="Muted")
        s.setAlignment(Qt.AlignCenter)
        v.addWidget(s)
        if buttons:
            v.addSpacing(8)
            hb = QHBoxLayout()
            hb.setAlignment(Qt.AlignCenter)
            hb.setSpacing(8)
            for b in buttons:
                hb.addWidget(b)
            v.addLayout(hb)

    def _set_drag(self, on):
        self.setProperty("drag", on)
        self.style().unpolish(self)
        self.style().polish(self)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            self._set_drag(True)
            e.acceptProposedAction()

    def dragLeaveEvent(self, e):
        self._set_drag(False)

    def dropEvent(self, e):
        self._set_drag(False)
        files = collect_files([u.toLocalFile() for u in e.mimeData().urls()], self.exts)
        if files:
            self.filesDropped.emit(files)
        e.acceptProposedAction()


class ChoiceCard(QFrame):
    """선택형 카드 (아이콘 + 제목 + 설명)"""
    clicked = Signal()

    def __init__(self, icon, title, desc):
        super().__init__(objectName="Card")
        self.setProperty("clickable", True)
        self.setProperty("selected", False)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(132)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 16, 18, 16)
        v.setSpacing(4)
        ic = QLabel(objectName="CardIcon")
        ic.setFixedSize(44, 44)
        ic.setAlignment(Qt.AlignCenter)
        bind_icon(ic, icon, 'accent', 26)
        v.addWidget(ic)
        v.addSpacing(6)
        v.addWidget(QLabel(title, objectName="H2"))
        d = QLabel(desc, objectName="Muted")
        d.setWordWrap(True)
        v.addWidget(d)
        v.addStretch()

    def set_selected(self, on):
        self.setProperty("selected", on)
        for w in [self] + self.findChildren(QLabel):
            w.style().unpolish(w)
            w.style().polish(w)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicked.emit()


class FilePanel(QWidget):
    """[파일 목록 카드] [옵션 카드] 2단 구성. 하위 클래스가 self.form 에 옵션을 채운다"""

    def __init__(self, exts, icon=32, thumbs=False, extra=True, run_text="실행", run_icon="play",
                 file_filter="", dialog_title="파일 추가", folder=False, placeholder=None):
        super().__init__()
        self.file_filter = file_filter
        self.dialog_title = dialog_title
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(14)

        left, lv = card(margins=(14, 10, 14, 14), spacing=8)
        self.lst = FileList(exts, icon, thumbs=thumbs,
                            placeholder=placeholder or "파일을 여기로 끌어다 놓거나 ‘추가’를 누르세요")
        self.lst.filesDropped.connect(self.lst.add_files)
        hh = QHBoxLayout()
        self.lb_count = QLabel("파일 0개", objectName="H2")
        hh.addWidget(self.lb_count)
        hh.addStretch()
        hh.addLayout(list_bar(self.lst, self.add, extra, self.add_folder if folder else None))
        lv.addLayout(hh)
        lv.addWidget(self.lst, 1)
        self.lst.countChanged.connect(lambda n: self.lb_count.setText(f"파일 {n}개"))
        h.addWidget(left, 3)

        right, rv = card(margins=(16, 12, 16, 16), spacing=10)
        right.setMinimumWidth(320)
        right.setMaximumWidth(440)
        rv.addWidget(QLabel("옵션", objectName="H2"))
        self.form = QFormLayout()
        self.form.setSpacing(10)
        self.form.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        rv.addLayout(self.form)
        self.extra_box = QVBoxLayout()
        rv.addLayout(self.extra_box)
        rv.addStretch()
        rv.addWidget(run_button(run_text, self.run, run_icon))
        h.addWidget(right, 2)

    def add(self):
        fs, _ = QFileDialog.getOpenFileNames(self, self.dialog_title, "", self.file_filter)
        if fs:
            self.lst.add_files(fs)

    def add_folder(self):
        d = QFileDialog.getExistingDirectory(self, "폴더 추가")
        if d:
            self.lst.add_files(collect_files([d], self.lst.exts))

    def run(self):  # pragma: no cover - 하위 클래스에서 구현
        raise NotImplementedError
