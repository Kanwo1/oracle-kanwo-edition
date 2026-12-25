"""Monochrome teacher console. Only the background uses per-pixel alpha."""
from dataclasses import replace as _token_copy
from PySide6.QtCore import QRectF, QPointF, QPoint, QSettings, QEvent, QSize
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QIcon
from PySide6.QtWidgets import QScrollArea, QSlider, QToolButton, QSizePolicy

_theme.DARK_TOKENS=_token_copy(_theme.DARK_TOKENS,
    bg_base='#090909',bg_alt='#151515',text='#f7f7f7',text_secondary='#d6d6d6',
    text_muted='#aaaaaa',accent='#e8e8e8',accent_hover='#ffffff',
    accent_soft='rgba(255,255,255,24)',accent_border='rgba(255,255,255,52)',
    input_bg='rgba(0,0,0,94)',input_focus_bg='#151515',menu_bg='#171717',
    success='#eeeeee',success_soft='rgba(255,255,255,16)',success_border='rgba(255,255,255,38)',
    console_bg='#101010',console_fg='#e7e7e7',preview_bg='#0a0a0a')

def _ink_gradient(rect,top,bottom,alpha=255):
    g=QLinearGradient(QPointF(rect.topLeft()),QPointF(rect.bottomRight()))
    g.setColorAt(0,QColor(top,top,top,alpha))
    g.setColorAt(1,QColor(bottom,bottom,bottom,alpha))
    return g

def _glass_backdrop(painter,rect,tokens):
    # The console owns one alpha layer. Avoid a second opaque fill in its central widget.
    device=painter.device()
    if getattr(device,"_ink_passthrough",False):
        return
    a,b=(28,4) if tokens.is_dark else (251,227)
    painter.fillRect(rect,_ink_gradient(rect,a,b))

def _glass_surface(self,event):
    dark=_theme.get_tokens().is_dark
    side=self._variant=="sidebar"
    selected=self.property("selected")=="true"
    locked=self.property("locked")=="true"
    hover=self._hovered and self._interactive
    p=QPainter(self)
    try:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r=QRectF(self.rect()).adjusted(1.25,1.25,-1.25,-1.25)
        radius=min(r.height()/2,max(9,self._radius*.76))
        shape=QPainterPath()
        shape.addRoundedRect(r,radius,radius)
        if dark:
            g=_ink_gradient(r,27 if side else 36,7 if side else 14,144 if side else 128)
        else:
            g=_ink_gradient(r,255,238,187)
        p.fillPath(shape,g)
        if hover:
            p.fillPath(shape,QColor(255,255,255,14 if dark else 60))
        edge=QLinearGradient(r.topLeft(),r.bottomRight())
        edge.setColorAt(0,QColor(255,255,255,46) if dark else QColor(0,0,0,24))
        edge.setColorAt(1,QColor(255,255,255,12) if dark else QColor(0,0,0,12))
        pen=QPen(edge,1.)
        if selected or locked:
            col=QColor("#fc8795" if locked else ("#f5f5f5" if dark else "#161616"))
            pen=QPen(col,1.8)
            col.setAlpha(17)
            p.fillPath(shape,col)
        p.setPen(pen)
        p.drawPath(shape)
    finally:
        p.end()

def _oracle_picker_style(closing):
    dark=_theme.get_tokens().is_dark
    fg,bg=("#141414","#f2f2f2") if dark else ("#f8f8f8","#191919")
    return """
    QPushButton#desk {font-family:"Segoe UI Symbol";text-align:left;padding:10px 14px;font-weight:600;}
    QPushButton#desk:checked {background:%s;color:%s;border:1px solid %s;}
    QPushButton#go:enabled {background:%s;color:%s;border:none;font-weight:600;}
    QPushButton#go:enabled:hover {background:%s;}
    """%("rgba(255,255,255,30)" if dark else "#ddd",bg,bg,bg,fg,"#bebebe" if dark else "#333333")

def _oracle_ink_frame(window,event):
    p=QPainter(window)
    try:
        r=window.rect()
        alpha=round(255*(100-window._ink_amount)/100)
        dark=_theme.get_tokens().is_dark
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        p.fillRect(r,_ink_gradient(r,15,0,alpha) if dark else _ink_gradient(r,249,222,alpha))
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        p.setPen(QColor(255,255,255,42) if dark else QColor(0,0,0,44))
        p.drawRect(r.adjusted(0,0,-1,-1))
    finally:
        p.end()

class _InkEdge(QWidget):
    def __init__(self,window,sides,cursor):
        super().__init__(window)
        self.sides=sides
        self.setCursor(cursor)
        self.setObjectName("ResizeEdge")
    def mousePressEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton:
            handle=self.window().windowHandle()
            if handle and handle.startSystemResize(self.sides):
                event.accept()
                return
        super().mousePressEvent(event)

class _InkCaption(QToolButton):
    def __init__(self,bar,role,label,action):
        super().__init__(bar)
        self.role=role
        self.setAccessibleName(label)
        self.setToolTip(label)
        self.setFixedSize(40,30)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(action)
    def paintEvent(self,event):
        p=QPainter(self)
        try:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            dark=_theme.get_tokens().is_dark
            is_close=self.role=="close"
            if self.underMouse() or self.isDown():
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor("#c63747") if is_close else QColor(255,255,255,34) if dark else QColor(0,0,0,28))
                p.drawRoundedRect(self.rect(),7,7)
            p.setPen(QPen(QColor("#f5f5f5" if dark or (is_close and self.underMouse()) else "#161616"),1.15))
            p.translate(self.width()/2,self.height()/2)
            if is_close:
                p.drawLine(-5,-5,5,5)
                p.drawLine(5,-5,-5,5)
            elif self.role=="max":
                if self.window().isMaximized():
                    p.drawRect(QRectF(-5,-3,8,8))
                    p.drawPolyline([QPoint(-3,-5),QPoint(5,-5),QPoint(5,3)])
                else:
                    p.drawRect(QRectF(-5,-5,10,10))
            else:
                p.drawLine(-5,0,5,0)
        finally:
            p.end()

class _InkTitle(QWidget):
    def __init__(self,w):
        super().__init__(w)
        self.setObjectName("InkTitle")
        self.setFixedHeight(52)
        row=QHBoxLayout(self)
        row.setContentsMargins(19,5,10,3)
        row.setSpacing(6)
        logo=w.brand_logo_lbl
        brand=w.findChild(QLabel,"BrandTitle")
        edition=next(label for label in w.findChildren(QLabel,"BrandSub") if label.text()=="KANWO EDITION")
        for label in (logo,brand,edition):
            row.addWidget(label)
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents,True)
        brand.setSizePolicy(QSizePolicy.Policy.Maximum,QSizePolicy.Policy.Preferred)
        edition.setSizePolicy(QSizePolicy.Policy.Maximum,QSizePolicy.Policy.Preferred)
        row.addSpacing(10)
        row.addWidget(w.online_pill)
        w.online_pill.setSizePolicy(QSizePolicy.Policy.Maximum,QSizePolicy.Policy.Preferred)
        w.online_pill.setMaximumHeight(24)
        row.addStretch(1)
        title=QLabel("Прозрачность")
        title.setObjectName("MutedLabel")
        title.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents,True)
        row.addWidget(title)
        self.slider=QSlider(Qt.Orientation.Horizontal)
        self.slider.setObjectName("OpacitySlider")
        self.slider.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.slider.setRange(0,70)
        self.slider.setFixedSize(112,26)
        self.slider.setAccessibleName("Прозрачность фона Oracle")
        self.slider.setToolTip("При 0% рабочий стол полностью скрыт")
        self.slider.setValue(w._ink_amount)
        row.addWidget(self.slider)
        self.percent=QLabel(f"{w._ink_amount}%")
        self.percent.setFixedWidth(37)
        self.percent.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(self.percent)
        row.addSpacing(15)
        self.slider.valueChanged.connect(self.change)
        self.mini=_InkCaption(self,"min","Свернуть",w.showMinimized)
        self.zoom=_InkCaption(self,"max","Развернуть",self.toggle)
        self.exit_button=_InkCaption(self,"close","Закрыть Oracle",w.close)
        for btn in (self.mini,self.zoom,self.exit_button):
            row.addWidget(btn)
    def change(self,value):
        w=self.window()
        w._ink_amount=value
        self.percent.setText(f"{value}%")
        w._ink_store.setValue("backgroundTransparency",value)
        w.update()
    def toggle(self):
        w=self.window()
        if w.isMaximized():w.showNormal()
        else:w.showMaximized()
    def mouseDoubleClickEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton:
            self.toggle()
            event.accept()
    def mousePressEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton and self.window().windowHandle():
            self.window().windowHandle().startSystemMove()
            event.accept()
            return
        super().mousePressEvent(event)

def _ink_place_edges(w):
    if not hasattr(w,"_ink_edges"):return
    width,height=w.width(),w.height()
    gap=6
    for handle,(x,y) in w._ink_edges:
        handle.setVisible(not (w.isMaximized() or w.isFullScreen()))
        handle.setGeometry(0 if x<0 else width-gap if x>0 else gap,
                           0 if y<0 else height-gap if y>0 else gap,
                           gap if x else max(1,width-2*gap),gap if y else max(1,height-2*gap))
        handle.raise_()
    w._ink_title.zoom.setToolTip("Восстановить" if w.isMaximized() else "Развернуть")
    w._ink_title.zoom.update()

_ink_resize_base=_console.TeacherMainWindow.resizeEvent
def _ink_resize(w,event):
    _ink_resize_base(w,event)
    _ink_place_edges(w)

def _ink_attach(w):
    w.setWindowFlag(Qt.WindowType.FramelessWindowHint,True)
    w.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground,True)
    w.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground,True)
    w.centralWidget()._ink_passthrough=True
    w._ink_store=QSettings(str(Path(w.config_path).with_name("oracle-appearance.ini")),QSettings.Format.IniFormat)
    try:
        w._ink_amount=min(70,max(0,int(w._ink_store.value("backgroundTransparency",33))))
    except (TypeError,ValueError):
        w._ink_amount=33
    w._ink_title=_InkTitle(w)
    w.setMenuWidget(w._ink_title)
    w.centralWidget().layout().setContentsMargins(12,2,12,8)
    E,C=Qt.Edge,Qt.CursorShape
    side=w.btn_files.parentWidget()
    block=w.net_info_lbl.parentWidget()
    i=side.layout().indexOf(block)
    if i>=0:
        details=QPushButton("Ключ и подключение   +",side)
        details.setObjectName("ConnectionDetails")
        details.setCheckable(True)
        details.setCursor(Qt.CursorShape.PointingHandCursor)
        details.setToolTip("Кабинет, сетевой адрес и ключ подключения")
        block.hide()
        def expand(opened):
            block.setVisible(opened)
            details.setText("Ключ и подключение   −" if opened else "Ключ и подключение   +")
            if hasattr(w,"_oracle_sidebar"):
                side.setMinimumHeight(783 if opened else 650)
                if opened:
                    QTimer.singleShot(0,lambda:w._oracle_sidebar.ensureWidgetVisible(block,0,20))
        details.toggled.connect(expand)
        side.layout().insertWidget(i,details)
        w._ink_details=details
    w._ink_edges=[]
    for x,y in [(-1,0),(1,0),(0,1),(0,-1),(-1,-1),(1,1),(-1,1),(1,-1)]:
        edge=(E.LeftEdge if x<0 else E.RightEdge) if x else (E.BottomEdge if y>0 else E.TopEdge)
        if x and y:edge|=(E.BottomEdge if y>0 else E.TopEdge)
        cursor=(C.SizeFDiagCursor if x==y else C.SizeBDiagCursor) if x and y else C.SizeHorCursor if x else C.SizeVerCursor
        w._ink_edges.append((_InkEdge(w,edge,cursor),(x,y)))
    _ink_place_edges(w)

_glass_original=_theme.get_stylesheet
def _oracle_glass_stylesheet(*args,**kwargs):
    css=_glass_original(*args,**kwargs)
    dark=_theme.get_tokens().is_dark
    fg="#f7f7f7" if dark else "#151515"
    hint="#bcbcbc" if dark else "#484848"
    low="#a2a2a2" if dark else "#555555"
    ink="255,255,255" if dark else "0,0,0"
    bg="0,0,0" if dark else "255,255,255"
    pane=f"rgba({ink},12)"
    stroke=f"rgba({ink},25)"
    inset=f"rgba({bg},98)"
    fill=f"rgba({ink},31)"
    strong=f"rgba({ink},53)"
    focus=f"rgba({ink},136)"
    # Keep overlay, warning and error semantics while removing the blue theme.
    if dark:
        for old,new in (("#0A84FF","#dedede"),("#3399FF","#ffffff"),("#30D158","#dddddd"),
                        ("#080C16","#090909"),("#131B2E","#191919"),("#8B9BB4","#ababab"),
                        ("#CBD5E1","#d4d4d4"),("#F8FAFC","#fafafa"),
                        ("10, 132, 255","199, 199, 199"),("56, 166, 255","250, 250, 250"),
                        ("148, 163, 184","179, 179, 179")):
            css=css.replace(old,new)
    return css+f"""
    QMainWindow, QWidget#InkTitle, QWidget#ResizeEdge, QStatusBar, QWidget#LiquidRoot {{background:transparent;}}
    QLabel#PageTitle,QLabel#DialogTitle {{font-size:20px;font-weight:600;letter-spacing:-0.35px;}}
    QLabel#BrandTitle {{font-size:18px;font-weight:650;letter-spacing:-0.45px;}}
    QLabel#BrandSub {{font-size:10px;font-weight:500;letter-spacing:1.35px;color:{low};}}
    QLabel#MutedLabel,QLabel#PageSubtitle {{color:{hint};font-size:12px;}}
    QLabel#SectionLabel {{letter-spacing:1.2px;font-size:10px;color:{low};}}
    QLabel#OnlineBadge {{color:{fg};font-weight:500;background:{pane};border:0px;border-radius:8px;padding:3px 8px;}}
    QLabel#MonBadge,QLabel#AccentBadge {{color:{hint};background:transparent;border:none;}}
    QLabel#PreviewBox {{background:{inset};border:1px solid {stroke};color:{low};border-radius:9px;}}
    QPushButton,QPushButton[accent="ghost"],QPushButton#IconPill,QPushButton#MonitorSwitch {{
       color:{fg};background:{pane};border:1px solid {stroke};border-radius:9px;font-weight:500;
    }}
    QPushButton:hover,QPushButton[accent="ghost"]:hover,QPushButton#IconPill:hover,QPushButton#MonitorSwitch:hover {{
       background:{fill};border:1px solid {strong};color:{fg};
    }}
    QPushButton#NavButton {{background:transparent;color:{hint};border:none;text-align:left;border-radius:10px;font-size:13px;font-weight:500;}}
    QPushButton#NavButton:hover {{background:{pane};color:{fg};}}
    QPushButton:checked,QPushButton#NavButton:checked,QPushButton#IconPill:checked {{
       background:{fill};color:{fg};border:1px solid {stroke};font-weight:600;
    }}
    QPushButton[accent="primary"]:enabled,QPushButton[accent="success"]:enabled {{
       background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 rgba({ink},49),stop:1 rgba({ink},21));
       border:1px solid {strong};border-radius:10px;color:{fg};font-weight:600;
    }}
    QPushButton[accent="primary"]:enabled:hover,QPushButton[accent="success"]:enabled:hover {{background:{strong};color:{fg};}}
    QPushButton#GarticStart:enabled {{background:{pane};border:1px solid {stroke};color:{fg};}}
    QPushButton#GarticStart:enabled:hover {{background:{fill};}}
    QPushButton#GarticClose {{font-size:21px;font-weight:400;border-radius:9px;padding:0;}}
    QPushButton#GarticClose:enabled:hover {{color:white;background:#ad3442;border-color:#e45968;}}
    QPushButton[accent="danger"]:enabled,QPushButton[accent="warning"]:enabled {{color:{hint};background:transparent;border:1px solid {stroke};font-weight:500;}}
    QPushButton[accent="danger"]:enabled:hover,QPushButton[accent="warning"]:enabled:hover {{color:#ffabb2;background:rgba(197,42,63,60);}}
    QPushButton:disabled,QPushButton[accent]:disabled,QPushButton#IconPill:disabled,QPushButton#GarticClose:disabled {{
       color:rgba({ink},102);background:rgba({ink},5);border:1px solid rgba({ink},13);
    }}
    QPushButton:pressed {{background:{inset};}}
    QLineEdit,QLineEdit#SearchPill,QComboBox,QSpinBox,QDoubleSpinBox,QPlainTextEdit,QTextEdit,QListWidget {{
        color:{fg};background:{inset};border:1px solid {stroke};border-radius:9px;
        selection-background-color:#646464;selection-color:white;
    }}
    QComboBox QAbstractItemView {{background:rgb({bg});selection-background-color:#555;selection-color:white;}}
    QLineEdit:focus,QLineEdit#SearchPill:focus,QComboBox:focus,QPushButton:focus {{border:1px solid {focus};background:{pane};}}
    QTableWidget#OracleResults {{background-color:{inset};alternate-background-color:{pane};gridline-color:{stroke};border:none; border-radius:10px;}}
    QTableWidget#OracleResults QHeaderView::section {{background-color:{pane};color:{hint};border:none;padding:8px;}}
    QHeaderView,QHeaderView::section,QTableCornerButton::section {{background-color:transparent;}}
    QStatusBar {{color:{hint};}}
    QSlider#OpacitySlider::groove:horizontal {{background:rgba({ink},53);height:3px;border-radius:1px;}}
    QSlider#OpacitySlider::sub-page:horizontal {{background:{fg};height:3px;border-radius:1px;}}
    QSlider#OpacitySlider::handle:horizontal {{width:12px;height:12px;background:{fg};margin:-5px 0;border-radius:6px;}}
    QSlider#OpacitySlider {{border:none;background:transparent;}}
    QPushButton#ConnectionDetails {{background:transparent;color:{hint};border:none;text-align:left;}}
    QPushButton#ConnectionDetails:hover {{background:{pane};color:{fg};}}
    """

_theme.paint_liquid_backdrop=_glass_backdrop
GlassFrame.paintEvent=_glass_surface
_theme.get_stylesheet=_console.get_stylesheet=_oracle_glass_stylesheet
_console.TeacherMainWindow.paintEvent=_oracle_ink_frame
_console.TeacherMainWindow.resizeEvent=_ink_resize


_ink_login_base=TeacherLoginDialog.__init__
@wraps(_ink_login_base)
def _ink_login(self,*args,**kwargs):
    _ink_login_base(self,*args,**kwargs)
    path=Path(sys.executable).with_name("Oracle Kanwo Edition.ico")
    if path.exists():
        icon=QIcon(str(path))
        if not icon.isNull():
            self.setWindowIcon(icon)
            for label in self.findChildren(QLabel):
                pix=label.pixmap()
                if pix and not pix.isNull() and pix.width()>=32:
                    label.setPixmap(icon.pixmap(48,48))
                    break

TeacherLoginDialog.__init__=_ink_login
_glass_main=_console.TeacherMainWindow.__init__
@wraps(_glass_main)
def _glass_console(window,*args,**kwargs):
    _glass_main(window,*args,**kwargs)
    side=window.btn_files.parentWidget()
    side.layout().setSpacing(6)
    side.layout().setContentsMargins(15,15,15,15)
    for label in side.findChildren(QLabel,"SectionLabel"):
        if label.text()=="РАЗДЕЛЫ":
            label.hide()
    window.room_sub_lbl.hide()
    side.setStyleSheet("""
        QPushButton {padding:5px 9px;}
        QPushButton#NavButton {padding:7px 12px;}
        QPushButton#GarticClose {padding:0px;min-width:32px;max-width:32px;min-height:32px;max-height:32px;border-radius:9px;}
        QComboBox {padding-top:4px;padding-bottom:4px;}
    """)
    window.oracle_controls.results.setShowGrid(False)
    window.oracle_controls.results.setAlternatingRowColors(True)
    window.net_info_lbl.setMinimumHeight(36)
    window.net_info_lbl.parentWidget().setMinimumHeight(98)
    window.net_info_lbl.parentWidget().setMaximumHeight(116)
    window.statusBar().setSizeGripEnabled(False)
    window.grid_layout.setSpacing(12)
    _ink_attach(window)
    window.card_size_slider.setStyleSheet(window.card_size_slider.styleSheet().replace("#0A84FF","#b7b7b7").replace("#0a84ff","#b7b7b7"))
    holder=side.parentWidget()
    if holder and holder.layout() and holder.layout().indexOf(side)>=0:
        scroll=QScrollArea(holder)
        scroll.setObjectName("OracleSidebar")
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea#OracleSidebar, QScrollArea#OracleSidebar > QWidget {background:transparent;border:0;}")
        scroll.setFixedWidth(side.width() if 285<=side.width()<=350 else 298)
        holder.layout().replaceWidget(side,scroll)
        side.setMinimumWidth(276)
        side.setMinimumHeight(650)
        scroll.setWidget(side)
        window._oracle_sidebar=scroll

_console.TeacherMainWindow.__init__=_glass_console
