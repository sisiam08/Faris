"""Design tokens and stylesheet for FARIS.

FARIS-owned palette, type scale and QSS. The visual identity is a permanent
deep navy HUD with cyan/sky-blue luminous borders, glass panels and holographic
accents. There is a single palette (DARK); every colour comes from it.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from string import Template


@dataclass(frozen=True)
class Palette:
    name: str
    bg: str
    sidebar: str
    surface: str
    surface_alt: str
    surface_hover: str
    border: str
    border_strong: str
    text: str
    text_muted: str
    text_faint: str
    accent: str
    accent_hover: str
    accent_pressed: str
    accent_soft: str
    accent_soft_2: str
    accent_glow: str
    accent_glow_strong: str
    on_accent: str
    success: str
    success_soft: str
    success_border: str
    warning: str
    warning_soft: str
    warning_border: str
    danger: str
    danger_soft: str
    danger_border: str
    user_bubble: str
    assistant_bubble: str
    input_bg: str
    scrollbar: str
    overlay: str
    accent_2: str
    panel_glass_1: str
    panel_glass_2: str
    sidebar_1: str
    sidebar_2: str
    topbar_bg: str
    panel_border: str
    panel_border_soft: str
    grid_rgba: str
    core_hi: str
    core_mid: str
    core_lo: str
    core_error_hi: str
    core_error: str
    core_offline: str


DARK = Palette(
    name="dark",
    bg="#040913", sidebar="#060C18", surface="#0A1525",
    surface_alt="#0D1C31", surface_hover="#112A46",
    border="#1B4468", border_strong="#2C6899",
    text="#E7F5FF", text_muted="#8FB0CC", text_faint="#5C7C99",
    accent="#38D9FF", accent_hover="#6BE6FF", accent_pressed="#1FB6E3",
    accent_soft="rgba(56, 217, 255, 0.14)",
    accent_soft_2="rgba(56, 217, 255, 0.05)",
    accent_glow="rgba(56, 217, 255, 0.36)",
    accent_glow_strong="rgba(56, 217, 255, 0.70)",
    on_accent="#03131F",
    success="#39F2B4", success_soft="rgba(57, 242, 180, 0.12)",
    success_border="rgba(57, 242, 180, 0.45)",
    warning="#FFC857", warning_soft="rgba(255, 200, 87, 0.12)",
    warning_border="rgba(255, 200, 87, 0.48)",
    danger="#FF6B6B", danger_soft="rgba(255, 107, 107, 0.14)",
    danger_border="rgba(255, 107, 107, 0.50)",
    user_bubble="#0B2A42", assistant_bubble="#08192B",
    input_bg="#071425", scrollbar="#205180", overlay="rgba(0, 0, 0, 0.50)",
    accent_2="#4C9DFF",
    panel_glass_1="rgba(17, 43, 74, 0.82)",
    panel_glass_2="rgba(7, 18, 34, 0.90)",
    sidebar_1="rgba(8, 20, 38, 0.96)",
    sidebar_2="rgba(4, 10, 20, 0.98)",
    topbar_bg="rgba(5, 12, 24, 0.78)",
    panel_border="rgba(56, 217, 255, 0.40)",
    panel_border_soft="rgba(56, 217, 255, 0.22)",
    grid_rgba="rgba(56, 200, 255, 0.055)",
    core_hi="#E6FCFF", core_mid="#38D9FF", core_lo="#0B3A78",
    core_error_hi="#FFD2B0", core_error="#FF6B4A", core_offline="#35536E",
)

PALETTES = {"dark": DARK}
DEFAULT_THEME = "dark"

FONT_STACK = '"Segoe UI Variable Text", "Segoe UI", "Inter", sans-serif'
DISPLAY_STACK = '"Bahnschrift", "Segoe UI Variable Display", "Segoe UI", sans-serif'
MONO_STACK = '"Cascadia Mono", "Consolas", monospace'


def palette(_theme: str = "dark") -> Palette:
    """FARIS is permanently dark; any legacy theme name resolves to DARK."""
    return DARK


_QSS = Template("""
* { outline: none; }
QWidget {
    background: transparent;
    color: $text;
    font-family: $font;
    font-size: 13px;
}
QMainWindow, QDialog { background: $bg; }
#Root { background: transparent; }
QToolTip {
    background: $surface_alt; color: $text; border: 1px solid $panel_border;
    padding: 6px 9px; border-radius: 8px; font-size: 12px;
}

/* ── Sidebar ─────────────────────────────────────────────── */
#Sidebar {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 $sidebar_1, stop:1 $sidebar_2);
    border-right: 1px solid $panel_border;
}
#BrandTitle {
    font-family: $display; font-size: 19px; font-weight: 700;
    letter-spacing: 4px; color: $text;
}
#BrandCaption {
    font-family: $mono; font-size: 9px; font-weight: 600;
    letter-spacing: 2px; color: $accent;
}
#SidebarFooter { font-family: $mono; font-size: 10px; color: $text_faint; }
#NavButton {
    background: transparent; border: 1px solid transparent; border-radius: 10px;
    text-align: left; padding: 0 12px; color: $text_muted;
    font-size: 13px; font-weight: 500;
}
#NavButton:hover {
    background: $accent_soft_2; color: $text; border-color: $panel_border_soft;
}
#NavButton:focus:!checked { border: 1px solid $border_strong; }
#NavButton:checked {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 $accent_soft, stop:1 $accent_soft_2);
    color: $accent; font-weight: 650; border: 1px solid $panel_border;
}
#NavButton:checked:focus { border: 1px solid $accent_glow_strong; }

/* ── Top bar ─────────────────────────────────────────────── */
#TopBar {
    background: $topbar_bg;
    border-bottom: 1px solid $panel_border;
}
#PageTitle {
    font-family: $display; font-size: 22px; font-weight: 700;
    letter-spacing: 1.5px; color: $text;
}
#PageSubtitle { font-family: $mono; font-size: 11px; color: $text_muted; }
#IconButton {
    background: $accent_soft_2; border: 1px solid $panel_border_soft;
    border-radius: 9px; padding: 6px;
}
#IconButton:hover { background: $accent_soft; border-color: $panel_border; }
#IconButton:focus { border-color: $accent; }
#IconButton:checked { background: $accent_soft; border-color: $accent; }

/* ── Status pills & badges ───────────────────────────────── */
#StatusPill {
    background: $panel_glass_2; border: 1px solid $panel_border;
    border-radius: 14px; padding: 4px 11px;
}
#StatusPill[state="ok"] { border-color: $accent_glow; }
#StatusPill[state="warn"] { border-color: $warning_border; }
#StatusPill[state="danger"] { border-color: $danger_border; }
#PillDot {
    border-radius: 4px; background: $text_faint;
    min-width: 8px; max-width: 8px; min-height: 8px; max-height: 8px;
}
#PillDot[state="ok"] { background: $accent; }
#PillDot[state="warn"] { background: $warning; }
#PillDot[state="danger"] { background: $danger; }
#PillDot[state="accent"] { background: $accent; }
#PillDot[state="muted"] { background: $text_faint; }
#PillText {
    font-family: $mono; font-size: 11px; font-weight: 500;
    color: $text_muted; background: transparent;
}
#Badge {
    border-radius: 7px; padding: 3px 9px; font-family: $mono;
    font-size: 10px; font-weight: 600; letter-spacing: 0.4px;
    background: $accent_soft_2; color: $text_muted;
    border: 1px solid $panel_border_soft;
}
#Badge[kind="local"] {
    background: $success_soft; color: $success; border-color: $success_border;
}
#Badge[kind="external"] {
    background: $accent_soft; color: $accent; border-color: $panel_border;
}
#Badge[kind="warn"] {
    background: $warning_soft; color: $warning; border-color: $warning_border;
}
#Badge[kind="danger"] {
    background: $danger_soft; color: $danger; border-color: $danger_border;
}

/* ── Cards & typography ──────────────────────────────────── */
#Card { background: transparent; border: none; }
#CardTitle {
    font-family: $display; font-size: 14px; font-weight: 650;
    letter-spacing: 0.8px; color: $text;
}
#CardHint { font-size: 12px; color: $text_muted; }
#SectionTitle {
    font-family: $mono; font-size: 10px; font-weight: 700;
    letter-spacing: 1.8px; color: $text_faint;
}
#Bullet { color: $accent; background: transparent; font-size: 11px; }
#StatValue {
    font-family: $display; font-size: 27px; font-weight: 700;
    color: $text; letter-spacing: 0.5px;
}
#StatLabel { font-size: 12px; font-weight: 500; color: $text_muted; }
#StatHint { font-family: $mono; font-size: 10px; color: $text_faint; }
#EmptyGlyph {
    background: $accent_soft_2; border: 1px solid $panel_border;
    border-radius: 34px;
}
#EmptyTitle {
    font-family: $display; font-size: 16px; font-weight: 650;
    letter-spacing: 0.6px; color: $text;
}
#EmptyText { font-size: 12px; color: $text_muted; }
#Muted { font-size: 12px; color: $text_muted; }
#Faint { font-family: $mono; font-size: 10px; color: $text_faint; }
#RowLabel { font-size: 13px; font-weight: 500; color: $text; }
#RowValue { font-size: 12px; color: $text_muted; }
#Mono { font-family: $mono; font-size: 11px; color: $text_muted; }
#ClockValue {
    font-family: $display; font-size: 30px; font-weight: 700;
    letter-spacing: 2px; color: $text;
}
#HeroHeading {
    font-family: $display; font-size: 30px; font-weight: 700;
    letter-spacing: 0.5px; color: $text;
}
#HeroSub { font-size: 13px; color: $text_muted; }
#CoreStateLabel {
    font-family: $mono; font-size: 11px; font-weight: 700;
    letter-spacing: 1.2px; color: $accent;
}
#CoreStateLabel[state="processing"] { color: $accent_hover; }
#CoreStateLabel[state="listening"] { color: $success; }
#CoreStateLabel[state="speaking"] { color: $accent_hover; }
#CoreStateLabel[state="error"] { color: $danger; }
#CoreStateLabel[state="offline"] { color: $text_faint; }
#MetricName { font-family: $mono; font-size: 10px; letter-spacing: 1px; color: $text_faint; }
#MetricValue { font-family: $mono; font-size: 11px; color: $text; }
#QuickLabel { color: $accent; font-family: $mono; font-size: 10px; }

/* ── Buttons ─────────────────────────────────────────────── */
QPushButton#PrimaryButton {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 $accent, stop:1 $accent_2);
    color: $on_accent; border: 1px solid $accent_glow_strong; border-radius: 10px;
    padding: 9px 17px; font-size: 13px; font-weight: 700;
}
QPushButton#PrimaryButton:hover { background: $accent_hover; }
QPushButton#PrimaryButton:pressed { background: $accent_pressed; }
QPushButton#PrimaryButton:focus { border: 1px solid $text; }
QPushButton#PrimaryButton:disabled {
    background: $surface_alt; color: $text_faint; border-color: $border;
}
QPushButton#GhostButton {
    background: $accent_soft_2; color: $text; border: 1px solid $panel_border_soft;
    border-radius: 10px; padding: 8px 14px; font-size: 12px; font-weight: 600;
}
QPushButton#GhostButton:hover {
    background: $accent_soft; border-color: $panel_border; color: $accent;
}
QPushButton#GhostButton:focus { border-color: $accent; }
QPushButton#GhostButton:checked {
    background: $accent_soft; border-color: $accent_glow_strong; color: $accent;
}
QPushButton#GhostButton:disabled { color: $text_faint; border-color: $border; }
QPushButton#DangerButton {
    background: $danger_soft; color: $danger; border: 1px solid $danger_border;
    border-radius: 10px; padding: 7px 12px; font-size: 12px; font-weight: 600;
}
QPushButton#DangerButton:hover { border-color: $danger; }
QPushButton#LinkButton {
    background: transparent; color: $accent; border: none; padding: 2px 4px;
    font-size: 12px; font-weight: 600;
}
QPushButton#LinkButton:hover { color: $accent_hover; }

/* ── Inputs ──────────────────────────────────────────────── */
QLineEdit, QPlainTextEdit, QComboBox {
    background: $input_bg; color: $text; border: 1px solid $border_strong;
    border-radius: 9px; padding: 9px 11px; selection-background-color: $accent;
    selection-color: $on_accent; font-size: 13px;
}
QLineEdit:hover, QPlainTextEdit:hover, QComboBox:hover {
    border: 1px solid $panel_border;
}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus {
    border: 1px solid $accent;
    background: $surface_alt;
}
QLineEdit:disabled, QComboBox:disabled {
    color: $text_faint; background: $surface_alt;
}
QComboBox::drop-down { border: none; width: 22px; }
QComboBox QAbstractItemView {
    background: $surface_alt; color: $text; border: 1px solid $panel_border;
    selection-background-color: $accent_soft; selection-color: $text; outline: none;
}
QCheckBox { spacing: 8px; color: $text; }
QCheckBox::indicator {
    width: 16px; height: 16px; border-radius: 4px;
    border: 1px solid $border_strong; background: $input_bg;
}
QCheckBox::indicator:checked {
    background: $accent; border-color: $accent_glow_strong;
}
QFormLayout QLabel { color: $text_muted; }

/* ── Assistant ───────────────────────────────────────────── */
#ChatListPanel {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 $panel_glass_1, stop:1 $panel_glass_2);
    border: 1px solid $panel_border; border-radius: 16px;
}
#ChatList {
    background: transparent; border: none; outline: none; font-size: 12px;
}
#ChatList::item {
    border-radius: 9px; padding: 9px 10px; color: $text_muted; margin: 2px 0;
    border: 1px solid transparent;
}
#ChatList::item:hover {
    background: $accent_soft_2; color: $text; border-color: $panel_border_soft;
}
#ChatList::item:selected {
    background: $accent_soft; color: $accent; border-color: $panel_border;
}
#Transcript { background: transparent; border: none; }
#TranscriptBody { background: transparent; }
QScrollArea { background: transparent; border: none; }
#UserBubble {
    background: $user_bubble;
    border: 1px solid $panel_border; border-radius: 14px;
}
#AssistantBubble {
    background: $panel_glass_2; border: 1px solid $panel_border_soft;
    border-left: 2px solid $accent; border-radius: 14px;
}
#ErrorBubble {
    background: $danger_soft; border: 1px solid $danger_border;
    border-left: 2px solid $danger; border-radius: 14px;
}
#BubbleRole {
    font-family: $mono; font-size: 9px; font-weight: 700;
    letter-spacing: 1.6px; color: $accent; background: transparent;
}
#UserBubble #BubbleRole { color: $text_muted; }
#ErrorBubble #BubbleRole { color: $danger; }
#BubbleText { font-size: 13px; color: $text; background: transparent; }
#ComposerWrap {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 $panel_glass_1, stop:1 $panel_glass_2);
    border: 1px solid $panel_border_soft; border-radius: 16px;
}
#ComposerWrap[active="true"] { border: 1px solid $accent_glow_strong; }
#Composer {
    background: transparent; border: none; padding: 4px 2px; font-size: 13px;
}
#NoticeCard {
    background: $accent_soft_2; border: 1px solid $panel_border;
    border-radius: 12px;
}
#NoticeText { font-size: 12px; color: $text; background: transparent; }

/* ── HUD sub-panels ──────────────────────────────────────── */
#PageBody, #PageScroll { background: transparent; }
#SubPanel {
    background: $accent_soft_2; border: 1px solid $panel_border_soft;
    border-radius: 12px;
}
#VoiceStageBody { background: transparent; }
#HudLine { background: $panel_border_soft; border: none; max-height: 1px; }

/* ── Activity table ──────────────────────────────────────── */
QTableWidget {
    background: $panel_glass_1; alternate-background-color: $panel_glass_2;
    border: 1px solid $panel_border; border-radius: 14px;
    gridline-color: transparent; color: $text; font-size: 12px;
    selection-background-color: $accent_soft; selection-color: $accent;
}
QTableWidget::item { padding: 7px 9px; border: none; }
QHeaderView::section {
    background: $surface_alt; color: $accent; border: none;
    border-bottom: 1px solid $panel_border; padding: 9px;
    font-family: $mono; font-size: 10px; font-weight: 700;
    letter-spacing: 1px;
}

/* ── Scrollbars ──────────────────────────────────────────── */
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical {
    background: $scrollbar; border-radius: 4px; min-height: 28px;
}
QScrollBar::handle:vertical:hover { background: $accent; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal {
    background: $scrollbar; border-radius: 4px; min-width: 28px;
}
QScrollBar::handle:horizontal:hover { background: $accent; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
""")


def build_qss(p: Palette) -> str:
    vals = asdict(p)
    vals["font"] = FONT_STACK
    vals["mono"] = MONO_STACK
    vals["display"] = DISPLAY_STACK
    return _QSS.substitute(vals)
