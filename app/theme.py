"""主题与控件大小：生成并应用全局样式表（QSS）。

设计要点：
- 两套主题（浅色 / 深色）与无级控件缩放（70%~160%），全部由 token 驱动；
- 界面代码不直接写颜色和字号，统一在这里维护。
"""

from __future__ import annotations

from pathlib import Path
from string import Template

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

FONT_FAMILY = (
    '"Noto Sans CJK SC", "Source Han Sans SC", "Microsoft YaHei UI", '
    '"Microsoft YaHei", "PingFang SC", "WenQuanYi Micro Hei", "Segoe UI", sans-serif'
)

THEMES: dict[str, dict[str, str]] = {
    "light": {
        "bg": "#F3F5FA",
        "surface": "#FFFFFF",
        "card": "#FFFFFF",
        "card_hover": "#F7FAFF",
        "border": "#E2E7F0",
        "border_strong": "#C6D0DE",
        "text": "#1E2532",
        "muted": "#6B7688",
        "accent": "#2F6FED",
        "accent_soft": "#EAF1FF",
        "accent_border": "#BFD2FA",
        "badge_bg": "#EEF4FF",
        "btn_bg": "#FFFFFF",
        "btn_hover": "#F1F5FF",
        "btn_pressed": "#E4EDFF",
        "btn_text": "#232B3A",
        "danger": "#D64545",
        "danger_bg": "#FDECEC",
        "danger_border": "#F6C9C9",
        "scroll": "#C7D0DE",
        "scroll_hover": "#AEBACB",
    },
    "dark": {
        "bg": "#14171D",
        "surface": "#1A1E26",
        "card": "#20252F",
        "card_hover": "#262D3A",
        "border": "#2B3240",
        "border_strong": "#3B4454",
        "text": "#E8EBF2",
        "muted": "#98A2B5",
        "accent": "#6E9BFF",
        "accent_soft": "#22304C",
        "accent_border": "#3A5583",
        "badge_bg": "#1D2942",
        "btn_bg": "#222834",
        "btn_hover": "#2B3341",
        "btn_pressed": "#333C4C",
        "btn_text": "#E8EBF2",
        "danger": "#FF7D7D",
        "danger_bg": "#3A2327",
        "danger_border": "#5B3036",
        "scroll": "#3A4352",
        "scroll_hover": "#4B5668",
    },
}

# 100% 时使用的基准字号与内边距；其他比例由它等比缩放得到。
BASE_TOKENS: dict[str, int] = {
    "fs": 14, "fs_sm": 12, "fs_sub": 13, "fs_lg": 16,
    "fs_title": 19, "fs_h1": 24, "fs_xl": 24,
    "pad_v": 6, "pad_h": 16, "card_pad": 20,
}
SCALE_MIN = 70
SCALE_MAX = 160
SCALE_DEFAULT = 100
_FONT_KEYS = ("fs", "fs_sm", "fs_sub", "fs_lg", "fs_title", "fs_h1", "fs_xl")

_QSS = Template(
    """
QWidget {
    color: $text;
    font-family: $font_family;
    font-size: ${fs}px;
}
QMainWindow {
    background-color: $bg;
    border: 1px solid $border;
}
QDialog {
    background-color: $bg;
}
#chooserRoot {
    background-color: $bg;
    border: 1px solid $border;
}
#centralwidget {
    background-color: $bg;
}
#mainPage, #settingsContent, #appearancePage, #guideContainer, #directoryPage,
#converterInfoPage, #converterInfoHost,
#settingsStack, #settingsStackHost, #convertPage, #infoScroll, #infoScrollBody {
    background-color: transparent;
}
QScrollArea {
    background: transparent;
    border: none;
}
QScrollArea > QWidget > QWidget {
    background: transparent;
}
#topBar {
    background-color: $surface;
    border-bottom: 1px solid $border;
}
#bottomBar {
    background-color: $surface;
    border-top: 1px solid $border;
}
#searchInput {
    background-color: $btn_bg;
    color: $text;
    border: 1px solid $border;
    border-radius: 10px;
    padding: ${pad_v}px 12px;
    selection-background-color: $accent_soft;
    selection-color: $accent;
}
#searchInput:hover {
    border-color: $accent_border;
}
#searchInput:focus {
    border-color: $accent;
    background-color: $surface;
}
#pageTitle, #settingsHeader, #convertTitle {
    font-size: ${fs_h1}px;
    font-weight: 700;
}
#pageSubtitle, #convertSubtitle, #appearanceHint, #sizeHintLabel,
#hintLabel, #descriptionLabel, #copyrightLabel {
    color: $muted;
}
#pageSubtitle, #convertSubtitle, #appearanceHint, #sizeHintLabel, #hintLabel {
    font-size: ${fs_sub}px;
}
#descriptionLabel, #copyrightLabel {
    font-size: ${fs_sm}px;
}

QPushButton {
    background-color: $btn_bg;
    color: $btn_text;
    border: 1px solid $border;
    border-radius: 9px;
    padding: ${pad_v}px 16px;
}
QPushButton:hover {
    background-color: $btn_hover;
    border-color: $accent_border;
}
QPushButton:pressed {
    background-color: $btn_pressed;
}

#versionButton {
    background-color: $badge_bg;
    color: $accent;
    border: 1px solid $accent_border;
    border-radius: 14px;
    padding: ${pad_v}px ${pad_h}px;
    font-weight: 600;
}
#versionButton:hover {
    background-color: $accent_soft;
}
#settingsButton {
    background-color: transparent;
}
#settingsButton:hover {
    color: $accent;
}
#titleLabel {
    color: $text;
    font-size: ${fs_lg}px;
    font-weight: 600;
    padding: 0px 8px;
}
#minimizeButton, #maximizeButton, #closeButton {
    background-color: transparent;
    color: $muted;
    border: none;
    border-radius: 7px;
    padding: 0px;
    font-size: ${fs_lg}px;
    font-weight: 700;
}
#minimizeButton:hover, #maximizeButton:hover {
    background-color: $btn_hover;
    color: $text;
}
#closeButton:hover {
    background-color: $danger_bg;
    color: $danger;
}
#emptyState {
    color: $muted;
    font-size: ${fs_sub}px;
    padding: 28px;
}
#exitButton {
    background-color: transparent;
    color: $danger;
    border: 1px solid transparent;
}
#exitButton:hover {
    background-color: $danger_bg;
    border-color: $danger_border;
}

#converterCard {
    background-color: $card;
    border: 1px solid $border;
    border-radius: 12px;
}
#converterCard:hover {
    background-color: $card_hover;
    border-color: $accent;
}
#cardName {
    font-size: ${fs_lg}px;
    font-weight: 600;
    color: $text;
}
#cardMeta {
    color: $accent;
    background-color: $accent_soft;
    border: 1px solid $accent_border;
    border-radius: 8px;
    padding: 1px 8px;
    font-size: ${fs_sm}px;
    font-weight: 600;
}
#cardDesc {
    color: $muted;
    font-size: ${fs_sm}px;
}
#cardArrow {
    color: $muted;
    font-size: ${fs_xl}px;
    font-weight: 700;
}
#cardStatus {
    font-size: ${fs_sm}px;
    padding: 1px 8px;
    border-radius: 8px;
}
#cardStatus[state="ready"] {
    color: $accent;
    background-color: $accent_soft;
    border: 1px solid $accent_border;
}
#cardStatus[state="pending"] {
    color: $muted;
    background-color: transparent;
    border: 1px solid $border;
}

#settingsSidebar {
    background-color: $surface;
    border-right: 1px solid $border;
}
#sidebarTitle {
    font-size: ${fs_lg}px;
    font-weight: 700;
    padding: 4px 8px;
}
QListWidget {
    background-color: transparent;
    border: none;
    outline: 0;
}
QListWidget::item {
    color: $text;
    padding: ${pad_v}px 10px;
    border-radius: 8px;
    margin: 2px 0px;
}
QListWidget::item:hover {
    background-color: $btn_hover;
}
QListWidget::item:selected {
    background-color: $accent_soft;
    color: $accent;
}

QGroupBox {
    background-color: $card;
    border: 1px solid $border;
    border-radius: 11px;
    margin-top: ${fs}px;
    padding: ${card_pad}px;
    font-weight: 600;
}
QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 14px;
    padding: 0px 6px;
    color: $text;
}

QRadioButton {
    spacing: 8px;
}
QRadioButton::indicator {
    width: 16px;
    height: 16px;
    border-radius: 9px;
    border: 1px solid $border_strong;
    background-color: $card;
}
QRadioButton::indicator:checked {
    border: 5px solid $accent;
    background-color: $card;
}

QComboBox {
    background-color: $btn_bg;
    color: $text;
    border: 1px solid $border;
    border-radius: 8px;
    padding: ${pad_v}px 12px;
    min-height: 20px;
}
QComboBox:hover {
    border-color: $accent_border;
}
QComboBox:focus {
    border-color: $accent;
}
QComboBox::drop-down {
    border: none;
    width: 22px;
}
QComboBox::down-arrow {
    image: url("$chevron_path");
    width: 12px;
    height: 12px;
}
QComboBox QAbstractItemView {
    background-color: $surface;
    color: $text;
    border: 1px solid $border;
    selection-background-color: $accent_soft;
    selection-color: $accent;
    outline: 0;
}

QSlider {
    min-height: 28px;
}
QSlider::groove:horizontal {
    height: 6px;
    background: $border;
    border-radius: 3px;
}
QSlider::sub-page:horizontal {
    background: $accent;
    border-radius: 3px;
}
QSlider::add-page:horizontal {
    background: $border;
    border-radius: 3px;
}
QSlider::handle:horizontal {
    width: 16px;
    height: 16px;
    margin: -6px 0px;
    border-radius: 9px;
    border: 2px solid $accent;
    background: $surface;
}
QSlider::handle:horizontal:hover {
    background: $accent_soft;
}
QSlider:focus {
    outline: 0;
}
#sizeMinLabel, #sizeMaxLabel {
    color: $muted;
    font-size: ${fs_sm}px;
}
#sizeValueLabel {
    color: $accent;
    font-size: ${fs_sm}px;
    font-weight: 600;
}
#levelLabel {
    color: $muted;
    font-size: ${fs_sm}px;
}
#levelValueLabel {
    color: $accent;
    font-size: ${fs_sm}px;
    font-weight: 600;
}
#settingTitle {
    color: $text;
    font-size: ${fs_sub}px;
    font-weight: 600;
}
#settingValue {
    color: $accent;
    font-size: ${fs_sm}px;
    font-weight: 600;
}
#settingHint {
    color: $muted;
    font-size: ${fs_sm}px;
}
#settingGroupHeader {
    color: $muted;
    font-size: ${fs_sm}px;
}
#qssPathLabel {
    color: $muted;
    font-size: ${fs_sm}px;
}

QScrollBar:vertical {
    background: transparent;
    width: 10px;
    margin: 2px 0px;
}
QScrollBar::handle:vertical {
    background: $scroll;
    border-radius: 5px;
    min-height: 36px;
}
QScrollBar::handle:vertical:hover {
    background: $scroll_hover;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: transparent;
}

QToolTip {
    background-color: $surface;
    color: $text;
    border: 1px solid $border;
    padding: 6px 8px;
    border-radius: 6px;
}

#logoLabel {
    font-size: 30px;
    font-weight: 800;
    color: $accent;
    background-color: $accent_soft;
    border: 1px solid $accent_border;
    border-radius: 24px;
}
#appNameLabel {
    font-size: ${fs_h1}px;
    font-weight: 700;
}
#versionBadge {
    background-color: $badge_bg;
    color: $accent;
    border: 1px solid $accent_border;
    border-radius: 12px;
    padding: 3px 12px;
    font-size: ${fs_sm}px;
    font-weight: 600;
}
QFrame#separator {
    border: none;
    border-top: 1px solid $border;
}
#infoKeyDev, #infoKeyEmail, #infoKeyTech {
    color: $muted;
    font-size: ${fs_sm}px;
}
#infoValue {
    color: $text;
    font-size: ${fs_sub}px;
    font-weight: 600;
}
#formLabelSource, #formLabelOutput {
    color: $muted;
    font-size: ${fs_sm}px;
}
#logView {
    background-color: $surface;
    color: $text;
    border: 1px solid $border;
    border-radius: 8px;
    padding: 6px;
    font-family: "JetBrains Mono", "Consolas", "Noto Sans Mono", monospace;
    font-size: ${fs_sm}px;
}
#infoGroup, #depGroup {
    margin-top: 10px;
}
#infoKeyName, #infoKeyVersion, #infoKeyArch, #infoKeySize,
#infoKeyAuthor, #infoKeyEmail, #infoKeyHomepage, #infoKeyLicense {
    color: $muted;
    font-size: ${fs_sm}px;
}
#infoValueName, #infoValueVersion, #infoValueArch, #infoValueSize,
#infoValueAuthor, #infoValueEmail, #infoValueHomepage, #infoValueLicense {
    color: $text;
    font-size: ${fs_sub}px;
    font-weight: 600;
}
#inspectHint {
    color: $muted;
    font-size: ${fs_sm}px;
}
QTableWidget {
    background-color: $surface;
    alternate-background-color: $card_hover;
    color: $text;
    border: 1px solid $border;
    border-radius: 8px;
    gridline-color: $border;
    font-size: ${fs_sm}px;
}
QTableWidget::item {
    padding: 4px 6px;
}
QTableWidget::item:selected {
    background-color: $accent_soft;
    color: $accent;
}
QHeaderView::section {
    background-color: $btn_bg;
    color: $muted;
    border: none;
    border-bottom: 1px solid $border;
    padding: 5px 6px;
    font-size: ${fs_sm}px;
    font-weight: 600;
}
QProgressBar {
    background-color: $btn_bg;
    color: $text;
    border: 1px solid $border;
    border-radius: 7px;
    text-align: center;
    min-height: 16px;
}
QProgressBar::chunk {
    background-color: $accent;
    border-radius: 6px;
}
#startButton {
    background-color: $accent;
    color: #FFFFFF;
    border: 1px solid $accent;
    font-weight: 600;
}
#startButton:hover {
    border-color: $accent_border;
}
#startButton:disabled {
    background-color: $btn_bg;
    color: $muted;
    border-color: $border;
}
QMessageBox {
    background-color: $surface;
}
"""
)


def normalize_theme(theme: str | None) -> str:
    return theme if theme in THEMES else "light"


def normalize_scale(scale: float | int | str | None) -> int:
    """把任意输入归一化为 70~160 之间的整数百分比。"""
    try:
        value = int(round(float(scale)))
    except (TypeError, ValueError):
        return SCALE_DEFAULT
    return max(SCALE_MIN, min(SCALE_MAX, value))


def _scaled_tokens(percent: int) -> dict[str, int]:
    factor = percent / 100.0
    tokens = {key: max(8, round(BASE_TOKENS[key] * factor)) for key in _FONT_KEYS}
    tokens["pad_v"] = max(3, round(BASE_TOKENS["pad_v"] * factor))
    tokens["pad_h"] = max(10, round(BASE_TOKENS["pad_h"] * factor))
    tokens["card_pad"] = max(12, round(BASE_TOKENS["card_pad"] * factor))
    return tokens


def build_stylesheet(
    theme: str = "light", scale: int = SCALE_DEFAULT, extra_qss: str = ""
) -> str:
    """生成内置主题 QSS；extra_qss 会追加在末尾，因此可以覆盖内置样式。"""
    tokens: dict[str, object] = dict(THEMES[normalize_theme(theme)])
    tokens.update(_scaled_tokens(normalize_scale(scale)))
    tokens["font_family"] = FONT_FAMILY
    tokens["chevron_path"] = (
        Path(__file__).resolve().parent.parent / "assets" / "chevron-down.svg"
    ).as_posix()
    sheet = _QSS.substitute(tokens)
    if extra_qss and extra_qss.strip():
        sheet += (
            "\n\n/* ================= 自定义 QSS（覆盖上方内置样式） ================= */\n"
            + extra_qss.strip()
            + "\n"
        )
    return sheet


def build_palette(theme: str = "light") -> QPalette:
    """按主题生成 QPalette。

    QSS 覆盖不到的原生部件（例如下拉框弹出层、菜单）会使用调色板，
    没有配套调色板时它们在深色主题下会出现白色边框/底色。
    """
    tokens = THEMES[normalize_theme(theme)]
    palette = QPalette()
    roles = {
        QPalette.ColorRole.Window: tokens["bg"],
        QPalette.ColorRole.WindowText: tokens["text"],
        QPalette.ColorRole.Base: tokens["surface"],
        QPalette.ColorRole.AlternateBase: tokens["card_hover"],
        QPalette.ColorRole.Text: tokens["text"],
        QPalette.ColorRole.Button: tokens["btn_bg"],
        QPalette.ColorRole.ButtonText: tokens["btn_text"],
        QPalette.ColorRole.Highlight: tokens["accent"],
        QPalette.ColorRole.HighlightedText: "#FFFFFF",
        QPalette.ColorRole.ToolTipBase: tokens["surface"],
        QPalette.ColorRole.ToolTipText: tokens["text"],
        QPalette.ColorRole.Light: tokens["border"],
        QPalette.ColorRole.Mid: tokens["border_strong"],
        QPalette.ColorRole.Dark: tokens["border_strong"],
        QPalette.ColorRole.PlaceholderText: tokens["muted"],
    }
    for role, color in roles.items():
        palette.setColor(role, QColor(color))
    return palette


def apply_appearance(
    app: QApplication,
    theme: str = "light",
    scale: int = SCALE_DEFAULT,
    extra_qss: str = "",
) -> None:
    app.setPalette(build_palette(theme))
    app.setStyleSheet(build_stylesheet(theme, scale, extra_qss))
