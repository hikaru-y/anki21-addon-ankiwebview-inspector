from __future__ import annotations

from collections.abc import Callable
from typing import ClassVar

from aqt import gui_hooks, mw, qt, theme, webview

from .logger import log_widget_destroyed, logger
from .utils import get_icon
from .widgets import InspectorDock, InspectorSplitter


def _anki_dark_mode() -> bool | None:
    # Anki's effective theme (its own setting, falling back to the OS).
    # Guarded because the theme API may differ across Anki versions;
    # None means "unknown, do not intervene".
    try:
        night_mode = theme.theme_manager.night_mode
    except Exception:
        logger.debug("failed to determine Anki dark mode", exc_info=True)
        return None
    return night_mode if isinstance(night_mode, bool) else None


class BaseInspector(qt.QWidget):
    _inspector_profile: ClassVar[qt.QWebEngineProfile | None] = None
    inspected_page: webview.AnkiWebPage
    label: qt.QLabel
    _theme_fix_reloaded: bool

    def __init__(self, parent: qt.QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(qt.Qt.WidgetAttribute.WA_DeleteOnClose)
        self._theme_fix_reloaded = False
        log_widget_destroyed(self)
        self.webview = qt.QWebEngineView(self)
        self.webview.setPage(
            qt.QWebEnginePage(BaseInspector._get_inspector_profile(), self.webview)
        )
        log_widget_destroyed(self.webview)
        self.setup_layout()

    @classmethod
    def _get_inspector_profile(cls) -> qt.QWebEngineProfile:
        # A disk-based profile's storage name must be unique for the app's
        # lifetime: creating a second profile with the same name/path
        # locks Chromium storage and the second DevTools frontend never
        # loads. Share a single profile between all inspectors instead.
        # Parenting it to mw ensures it is destroyed (and flushed to
        # disk) before app exit.
        if BaseInspector._inspector_profile is None:
            BaseInspector._inspector_profile = qt.QWebEngineProfile("inspector", mw)
        return BaseInspector._inspector_profile

    def setup_layout(self) -> None:
        vbox = qt.QVBoxLayout()
        vbox.setContentsMargins(0, 0, 0, 0)
        vbox.setSpacing(0)
        topbar = self.create_topbar()
        vbox.addLayout(topbar)
        vbox.addWidget(self.webview)
        self.setLayout(vbox)

    def set_page(self, inspected_page: webview.AnkiWebPage) -> None:
        self.inspected_page = inspected_page
        self._theme_fix_reloaded = False
        # web channel
        channel = self.inspected_page.webChannel()
        self.webview.loadFinished.connect(self.on_load_finished)
        if page := self.webview.page():
            page.setWebChannel(channel)
            page.setInspectedPage(self.inspected_page)
        if devtools_page := self.inspected_page.devToolsPage():
            try:
                devtools_page.loadFinished.disconnect(self._on_devtools_load_finished)
            except (RuntimeError, TypeError):
                pass
            devtools_page.loadFinished.connect(self._on_devtools_load_finished)

    @qt.pyqtSlot(bool)
    def on_load_finished(self, ok: bool) -> None:
        logger.debug("on_load_finished")
        self._on_load_finished()
        self.webview.loadFinished.disconnect(self.on_load_finished)

    def _on_load_finished(self) -> None:
        pass

    def _single_shot(self, msec: int, slot: Callable[[], None]) -> None:
        # PyQt6 has no QTimer.singleShot() overload taking a receiver
        # (unlike C++ Qt), so use a child timer that is destroyed
        # together with this widget instead.
        timer = qt.QTimer(self)
        timer.setSingleShot(True)
        timer.timeout.connect(slot)
        timer.start(msec)

    @qt.pyqtSlot(bool)
    def _on_devtools_load_finished(self, ok: bool) -> None:
        if devtools_page := self.inspected_page.devToolsPage():
            devtools_page.loadFinished.disconnect(self._on_devtools_load_finished)
        if ok:
            # Delay so the frontend has finished starting up.
            self._single_shot(1200, self._fix_theme)

    def _fix_theme(self) -> None:
        # Workaround for Qt's bundled DevTools frontend not applying the
        # stored ui-theme preference on startup: applying it waits for
        # devtools://theme/colors.css, which Qt's embedder never serves,
        # unless "Match Chrome color scheme" is off. That setting is
        # meaningless here (no Chrome theme to match), so turn it off
        # once and reload; later startups then apply the theme directly.
        # When ui-theme is "systemPreferred" (or unset), the frontend
        # instead follows the OS color scheme, which may differ from
        # Anki's own theme, so follow Anki's night mode in that case.
        # ThemeSupport is JS in the Chromium process, so there is no
        # PyQt seam to patch it from here.
        if not (page := self.inspected_page.devToolsPage()):
            return
        want_dark = _anki_dark_mode()
        want_dark_js = "null" if want_dark is None else str(want_dark).lower()
        try:
            page.runJavaScript(
                "(function(){try{"
                f"var wantDark = {want_dark_js};"
                "InspectorFrontendHost.getPreference("
                "'chrome-theme-colors', function(v) {"
                "if (v !== 'false') {"
                "InspectorFrontendHost.setPreference("
                "'chrome-theme-colors', 'false');"
                "setTimeout(function() { location.reload(); }, 400);"
                "return;"
                "}"
                "InspectorFrontendHost.getPreference('ui-theme', function(t) {"
                "var dark = t === '\"dark\"' ? true :"
                " t === '\"default\"' ? false : wantDark;"
                "if (dark !== null && dark !== undefined) {"
                "document.documentElement.classList.toggle("
                "'theme-with-dark-background', dark);"
                "}});"
                "});}catch(e){}})()"
            )
        except RuntimeError:
            logger.debug("devtools page gone while fixing theme")
            return
        if not self._theme_fix_reloaded:
            # The JS above may reload the frontend; re-run this once
            # after the reload so the system-preference case is handled.
            self._theme_fix_reloaded = True
            try:
                page.loadFinished.connect(self._on_devtools_load_finished)
            except RuntimeError:
                pass

    @qt.pyqtSlot()
    def on_close_button_clicked(self) -> None:
        raise NotImplementedError

    @qt.pyqtSlot()
    def on_position_button_clicked(self) -> None:
        raise NotImplementedError

    @qt.pyqtSlot(int)
    def on_zoom_spinbox_value_changed(self, value: int) -> None:
        self.webview.setZoomFactor(value / 100)
        # https://stackoverflow.com/questions/12892129/how-to-prevent-qspinbox-from-automatically-highlighting-contents
        if line_edit := self.zoom_spinbox.lineEdit():
            line_edit.deselect()

    def create_topbar(self) -> qt.QHBoxLayout:
        hbox = qt.QHBoxLayout()
        hbox.setSpacing(4)
        self.label = qt.QLabel(self)
        hbox.addWidget(self.label)
        hbox.addStretch()

        # Zoom
        self.zoom_spinbox = qt.QSpinBox(self)
        self.zoom_spinbox.setFocusPolicy(qt.Qt.FocusPolicy.NoFocus)
        self.zoom_spinbox.setRange(50, 150)
        self.zoom_spinbox.setValue(100)
        self.zoom_spinbox.setSingleStep(10)
        self.zoom_spinbox.setToolTip("Zoom level")
        self.zoom_spinbox.setSuffix(" %")
        self.zoom_spinbox.valueChanged.connect(
            self.on_zoom_spinbox_value_changed,
            type=qt.Qt.ConnectionType.QueuedConnection,  # type: ignore[call-arg]
        )
        hbox.addWidget(self.zoom_spinbox)

        # Buttons
        default_button_height = qt.QPushButton().sizeHint().height()
        button_size = qt.QSize(default_button_height, default_button_height)

        position_button = qt.QPushButton(self)
        position_button.setFocusPolicy(qt.Qt.FocusPolicy.NoFocus)
        position_button.setMaximumSize(button_size)
        position_button.setIcon(get_icon("icon/position.svg"))
        position_button.setToolTip("Toggle position (right/bottom)")
        position_button.clicked.connect(self.on_position_button_clicked)
        hbox.addWidget(position_button)

        close_button = qt.QPushButton(self)
        close_button.setFocusPolicy(qt.Qt.FocusPolicy.NoFocus)
        close_button.setMaximumSize(button_size)
        close_button.setIcon(get_icon("icon/close.svg"))
        close_button.setToolTip("Close Inspector")
        close_button.clicked.connect(self.on_close_button_clicked)
        hbox.addWidget(close_button)

        return hbox

    def inspect_element(self) -> None:
        self.inspected_page.triggerAction(qt.QWebEnginePage.WebAction.InspectElement)

    def set_label(self, text: str) -> None:
        self.label.setText(text)
        self.label.setToolTip(text)


class MainWindowInspector(BaseInspector):
    def __init__(self) -> None:
        self.dock = InspectorDock(mw)
        super().__init__(parent=self.dock)

        # https://doc.qt.io/qt-6/qdockwidget.html#appearance
        # > Custom size hints, minimum and maximum sizes and size policies
        # > should be implemented in the child widget.
        self.webview.setMinimumSize(200, 200)

        self.webview.urlChanged.connect(self.set_dock_title)
        self.dock.setWidget(self)
        self.inspected_page_changed = False

        gui_hooks.profile_did_open.append(self.on_profile_did_open)
        self.destroyed.connect(
            lambda *_: gui_hooks.profile_did_open.remove(self.on_profile_did_open)
        )

    def on_profile_did_open(self) -> None:
        # switching profiles with inspector open may hide dock widget
        self.dock.show()

    def _on_load_finished(self) -> None:
        self.inspect_element()
        if self.inspected_page_changed:
            self.set_dock_title()
        else:
            self.add_dock_to_mw()

    def add_dock_to_mw(self) -> None:
        # It seems that this process needs to be done at the very end
        # in order to accurately highlight the right-clicked element.
        mw.addDockWidget(qt.Qt.DockWidgetArea.RightDockWidgetArea, self.dock)

    def set_dock_title(self) -> None:
        self.dock.setWindowTitle(self.inspected_page.title())

    @qt.pyqtSlot()
    def on_close_button_clicked(self) -> None:
        self.dock.close()

    @qt.pyqtSlot()
    def on_position_button_clicked(self) -> None:
        self.dock.toggle_area()


class SubWindowInspector(BaseInspector):
    def __init__(
        self,
        window_widget: qt.QWidget,
        target_widget: qt.QWidget,
        original_pos: int,
    ) -> None:
        super().__init__(parent=window_widget)
        self.window_widget = window_widget
        self.target_widget = target_widget

        # splitter
        self.splitter = InspectorSplitter(self.window_widget)
        self.splitter.addWidget(target_widget)

        self.original_pos = original_pos

    @qt.pyqtSlot()
    def on_position_button_clicked(self) -> None:
        self.splitter.toggle_orientation()

    def _on_load_finished(self) -> None:
        self.set_label(f"Inspector({self.inspected_page.title()})")
        self.inspect_element()
        self.splitter.addWidget(self)
        self.splitter.equalize_sizes()

    @qt.pyqtSlot()
    def on_close_button_clicked(self) -> None:
        self.close()
        layout = self.window_widget.layout()
        assert isinstance(layout, qt.QBoxLayout)
        layout.insertWidget(self.original_pos, self.target_widget)
        self.splitter.close()
