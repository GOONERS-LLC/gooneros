#include "ui/Icons.h"

#include <QColor>
#include <QPainter>
#include <QPixmap>

namespace {

const QColor kIdleColor(0x6c, 0x70, 0x86);
const QColor kActiveColor(0xf3, 0x8b, 0xa8);
const QColor kBorderColor(0xcd, 0xd6, 0xf4);

// Small microphone glyph painted on a transparent canvas.
void paintMic(QPainter &p, const QRectF &r, const QColor &color)
{
    p.setRenderHint(QPainter::Antialiasing);

    const qreal w = r.width();
    const qreal h = r.height();
    const QPen pen(color, qMax(1.5, w * 0.14), Qt::SolidLine, Qt::RoundCap);

    // Capsule body (the mic head + handle).
    const QRectF body(r.left() + w * 0.34, r.top() + h * 0.18,
                      w * 0.32, h * 0.42);
    p.setPen(pen);
    p.setBrush(color);
    p.drawRoundedRect(body, w * 0.14, w * 0.14);

    // Arc arms (mic stand).
    QRectF arc(r.left() + w * 0.16, r.top() + h * 0.30,
               w * 0.68, h * 0.60);
    p.setBrush(Qt::NoBrush);
    p.drawArc(arc, 200 * 16, 140 * 16);
}

QPixmap render(int size, bool recording)
{
    QPixmap pm(size, size);
    pm.fill(Qt::transparent);
    QPainter p(&pm);
    paintMic(p, QRectF(0, 0, size, size),
             recording ? kActiveColor : kIdleColor);

    // A status dot in the corner for the tray variant.
    const qreal dot = size * 0.28;
    p.setPen(Qt::NoPen);
    p.setBrush(recording ? kActiveColor : kBorderColor);
    p.drawEllipse(QRectF(size - dot - size * 0.05, size - dot - size * 0.05,
                         dot, dot));
    p.end();
    return pm;
}

} // namespace

namespace Icons {

QIcon appIcon()
{
    QIcon icon(QStringLiteral(":/app/whisperpad.ico"));
    if (icon.isNull()) {
        icon.addPixmap(render(16, false));
        icon.addPixmap(render(32, false));
        icon.addPixmap(render(64, false));
    }
    return icon;
}

QIcon trayIcon(bool recording)
{
    QIcon icon;
    icon.addPixmap(render(16, recording));
    icon.addPixmap(render(32, recording));
    return icon;
}

QIcon recordButtonIcon(bool recording)
{
    QIcon icon;
    icon.addPixmap(render(24, recording));
    return icon;
}

} // namespace Icons
