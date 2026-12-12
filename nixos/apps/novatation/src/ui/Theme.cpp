#include "ui/Theme.h"

#include <QApplication>
#include <QPalette>
#include <QStyleFactory>
#include <QStyleHints>

namespace Theme {

namespace {

Palette g_palette = {
    QColor(0x1e, 0x1e, 0x2e), // bg
    QColor(0x31, 0x32, 0x44), // surface
    QColor(0x45, 0x47, 0x5a), // surface2
    QColor(0xcd, 0xd6, 0xf4), // text
    QColor(0xa6, 0xad, 0xc8), // subtext
    QColor(0x6c, 0x70, 0x86), // overlay
    QColor(0xcb, 0xa6, 0xf7), // accent (mauve)
    QColor(0x58, 0x5b, 0x70), // rule
    QColor(0xf3, 0x8b, 0xa8), // red
    QColor(0xa6, 0xe3, 0xa1), // green
    QColor(0xf9, 0xe2, 0xaf), // yellow
    QColor(0xb4, 0xbe, 0xfe), // lavender
};

// Catppuccin Latte (light).
Palette lattePalette()
{
    return {
        QColor(0xef, 0xf1, 0xf5), // bg
        QColor(0xcc, 0xd0, 0xda), // surface
        QColor(0xbc, 0xc0, 0xcc), // surface2
        QColor(0x4c, 0x4f, 0x69), // text
        QColor(0x6c, 0x6f, 0x85), // subtext
        QColor(0x8c, 0x8f, 0xa1), // overlay
        QColor(0x88, 0x39, 0xef), // accent (mauve)
        QColor(0xac, 0xb0, 0xbe), // rule
        QColor(0xd2, 0x0f, 0x39), // red
        QColor(0x40, 0xa0, 0x2b), // green
        QColor(0xdf, 0x8e, 0x1d), // yellow
        QColor(0x1e, 0x66, 0xb5), // lavender
    };
}

// Pure black AMOLED theme.
Palette amoledPalette()
{
    return {
        QColor(0x00, 0x00, 0x00), // bg
        QColor(0x0a, 0x0a, 0x0c), // surface
        QColor(0x1a, 0x1a, 0x1e), // surface2
        QColor(0xdc, 0xdc, 0xe4), // text
        QColor(0x8a, 0x8a, 0x94), // subtext
        QColor(0x5a, 0x5a, 0x62), // overlay
        QColor(0xcb, 0xa6, 0xf7), // accent
        QColor(0x2a, 0x2a, 0x30), // rule
        QColor(0xf3, 0x8b, 0xa8), // red
        QColor(0xa6, 0xe3, 0xa1), // green
        QColor(0xf9, 0xe2, 0xaf), // yellow
        QColor(0xb4, 0xbe, 0xfe), // lavender
    };
}

Palette selectPalette(const QString &theme)
{
    if (theme == QLatin1String("light")) {
        return lattePalette();
    }
    if (theme == QLatin1String("amoled")) {
        return amoledPalette();
    }
    if (theme == QLatin1String("system")) {
#if QT_VERSION >= QT_VERSION_CHECK(6, 5, 0)
        const bool dark = QApplication::styleHints()->colorScheme()
            == Qt::ColorScheme::Dark;
#else
        const bool dark = false;
#endif
        return dark ? amoledPalette() : lattePalette();
    }
    return g_palette; // dark (mocha)
}

QString stylesheetFor(const Palette &p)
{
    const QString bg = p.bg.name();
    const QString surface = p.surface.name();
    const QString surface2 = p.surface2.name();
    const QString text = p.text.name();
    const QString subtext = p.subtext.name();
    const QString overlay = p.overlay.name();
    const QString accent = p.accent.name();
    const QString rule = p.rule.name();

    return QStringLiteral(R"(
QWidget {
    background-color: %1;
    color: %4;
    font-size: 13px;
}
QWidget:disabled {
    color: %6;
}
QLabel#mutedLabel {
    color: %6;
}
QLabel#statusLabel {
    font-weight: bold;
}
QPushButton, QToolButton {
    background-color: %2;
    border: 1px solid %3;
    border-radius: 4px;
    padding: 5px 12px;
}
QPushButton:hover, QToolButton:hover {
    background-color: %3;
}
QPushButton:pressed, QToolButton:pressed {
    background-color: %8;
}
QPushButton:default {
    background-color: %3;
    border: 1px solid %7;
}
QPushButton:disabled, QToolButton:disabled {
    background-color: %2;
    color: %6;
}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QKeySequenceEdit, QTextEdit, QPlainTextEdit {
    background-color: %1;
    border: 1px solid %3;
    border-radius: 4px;
    padding: 4px 6px;
    selection-background-color: %7;
    selection-color: %1;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus,
QKeySequenceEdit:focus, QTextEdit:focus, QPlainTextEdit:focus {
    border: 1px solid %7;
}
QComboBox QAbstractItemView {
    background-color: %2;
    border: 1px solid %3;
    selection-background-color: %3;
    selection-color: %4;
}
QListView, QListWidget, QTreeWidget, QTableView {
    background-color: %1;
    border: 1px solid %3;
    border-radius: 4px;
}
QListView::item, QListWidget::item, QTreeWidget::item, QTableView::item {
    padding: 4px;
}
QListView::item:selected, QListWidget::item:selected, QTreeWidget::item:selected, QTableView::item:selected {
    background-color: %3;
    color: %4;
}
QListView::item:hover, QListWidget::item:hover {
    background-color: %2;
}
QProgressBar {
    background-color: %2;
    border: 1px solid %3;
    border-radius: 4px;
    text-align: center;
    min-height: 10px;
}
QProgressBar::chunk {
    background-color: %7;
    border-radius: 3px;
}
QProgressBar#vuMeter {
    min-height: 14px;
}
QProgressBar#vuMeter::chunk {
    background-color: %9;
}
QTabWidget::pane {
    border: 1px solid %3;
    border-radius: 4px;
    top: -1px;
}
QTabBar::tab {
    background-color: %2;
    border: 1px solid %3;
    border-top-left-radius: 4px;
    border-top-right-radius: 4px;
    padding: 6px 14px;
    margin-right: 2px;
}
QTabBar::tab:selected {
    background-color: %1;
    border-bottom-color: %1;
    color: %7;
}
QTabBar::tab:hover:!selected {
    background-color: %3;
}
QMenu {
    background-color: %2;
    border: 1px solid %3;
    padding: 4px;
}
QMenu::item {
    padding: 6px 24px 6px 12px;
    border-radius: 4px;
}
QMenu::item:selected {
    background-color: %3;
}
QMenu::separator {
    height: 1px;
    background: %3;
    margin: 4px 8px;
}
QToolTip {
    background-color: %2;
    color: %4;
    border: 1px solid %3;
    padding: 4px;
}
QGroupBox {
    border: 1px solid %3;
    border-radius: 4px;
    margin-top: 12px;
    padding-top: 6px;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 8px;
    padding: 0 4px;
    color: %5;
}
QScrollBar:vertical {
    background: %1;
    width: 10px;
    margin: 0;
}
QScrollBar::handle:vertical {
    background: %3;
    border-radius: 5px;
    min-height: 24px;
}
QScrollBar::handle:vertical:hover {
    background: %8;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    height: 0;
    background: none;
}
QScrollBar:horizontal {
    background: %1;
    height: 10px;
    margin: 0;
}
QScrollBar::handle:horizontal {
    background: %3;
    border-radius: 5px;
    min-width: 24px;
}
QScrollBar::handle:horizontal:hover {
    background: %8;
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal,
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {
    width: 0;
    background: none;
}
QCheckBox::indicator, QRadioButton::indicator {
    width: 14px;
    height: 14px;
}
QCheckBox::indicator {
    border: 1px solid %6;
    border-radius: 3px;
    background: %1;
}
QCheckBox::indicator:checked {
    background: %7;
    border-color: %7;
}
QCheckBox::indicator:hover {
    border-color: %7;
}
QSlider::groove:horizontal {
    height: 4px;
    background: %3;
    border-radius: 2px;
}
QSlider::handle:horizontal {
    width: 14px;
    height: 14px;
    margin: -5px 0;
    background: %7;
    border-radius: 7px;
}
QHeaderView::section {
    background-color: %2;
    border: 1px solid %3;
    padding: 4px;
}
QTableWidget, QTableWidget::item {
    background-color: %1;
}
QTableWidget::item:selected {
    background-color: %3;
    color: %4;
}
)").arg(bg, surface, surface2, text, subtext, overlay, accent, rule,
        p.green.name());
}

} // namespace

const Palette &palette()
{
    return g_palette;
}

void apply(QApplication &app, const QString &theme, const QString &accent)
{
    app.setStyle(QStyleFactory::create(QStringLiteral("Fusion")));

    Palette pal = selectPalette(theme);
    if (accent.size() == 7 && accent.startsWith(QLatin1Char('#'))) {
        const QColor c(accent);
        if (c.isValid()) {
            pal.accent = c;
        }
    }
    g_palette = pal;

    QPalette qpal;
    qpal.setColor(QPalette::Window, pal.bg);
    qpal.setColor(QPalette::WindowText, pal.text);
    qpal.setColor(QPalette::Base, pal.bg);
    qpal.setColor(QPalette::AlternateBase, pal.surface);
    qpal.setColor(QPalette::ToolTipBase, pal.surface);
    qpal.setColor(QPalette::ToolTipText, pal.text);
    qpal.setColor(QPalette::Text, pal.text);
    qpal.setColor(QPalette::Button, pal.surface);
    qpal.setColor(QPalette::ButtonText, pal.text);
    qpal.setColor(QPalette::BrightText, pal.red);
    qpal.setColor(QPalette::Link, pal.accent);
    qpal.setColor(QPalette::Highlight, pal.accent);
    qpal.setColor(QPalette::HighlightedText, pal.bg);
    qpal.setColor(QPalette::PlaceholderText, pal.overlay);
    qpal.setColor(QPalette::Disabled, QPalette::Text, pal.overlay);
    qpal.setColor(QPalette::Disabled, QPalette::ButtonText, pal.overlay);
    qpal.setColor(QPalette::Disabled, QPalette::Highlight, pal.surface2);
    qpal.setColor(QPalette::Disabled, QPalette::HighlightedText, pal.overlay);
    app.setPalette(qpal);

    app.setStyleSheet(stylesheetFor(pal));
}

} // namespace Theme
